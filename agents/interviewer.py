"""
Interviewer Agent — the main conversational system design interviewer.

Uses Gemini 2.5 Flash with function-calling to conduct multi-turn
system design interviews. Internally calls sub-agents (HLD evaluator,
LLD evaluator) and tools (diagram reader, problem bank) as needed.
"""

import json
import base64
from google import genai
from google.genai import types
from config import GEMINI_API_KEY, GEMINI_MODEL
from memory.session_store import get_weakness_summary, get_recent_sessions
from agents.tool_definitions import TOOL_DECLARATIONS, TOOL_HANDLERS


def _build_system_prompt() -> str:
    """Build the system prompt with adaptive context from session history."""
    weakness = get_weakness_summary()
    recent = get_recent_sessions(limit=5)

    history_context = ""
    if recent:
        history_lines = []
        for s in recent[:5]:
            scores = json.loads(s["scores"]) if isinstance(s["scores"], str) else s["scores"]
            avg = s["overall_score"]
            history_lines.append(f"  - {s['mode'].upper()} session (score: {avg:.1f}/5)")
        history_context = "Recent session history:\n" + "\n".join(history_lines)

    weakness_context = ""
    if weakness:
        weakness_context = f"\n\nKNOWN WEAKNESSES (pay extra attention to these):\n{weakness}"

    adaptive_rules = ""
    if recent:
        scores_by_dim = {}
        for s in recent:
            sc = json.loads(s["scores"]) if isinstance(s["scores"], str) else s["scores"]
            for dim, val in sc.items():
                scores_by_dim.setdefault(dim, []).append(val)
        
        strong_dims = [d for d, vals in scores_by_dim.items() if len(vals) >= 3 and sum(vals)/len(vals) >= 4]
        weak_dims = [d for d, vals in scores_by_dim.items() if len(vals) >= 3 and sum(vals)/len(vals) < 3]
        
        if strong_dims or weak_dims:
            adaptive_rules = "\n\nADAPTIVE DIFFICULTY:"
            if strong_dims:
                adaptive_rules += f"\n- The user is STRONG at: {', '.join(d.replace('_', ' ') for d in strong_dims)}. Ask HARDER follow-ups on these — push for edge cases, 10x scale, multi-region."
            if weak_dims:
                adaptive_rules += f"\n- The user is WEAK at: {', '.join(d.replace('_', ' ') for d in weak_dims)}. Be more SUPPORTIVE here — ask leading questions, give hints after 2 failed attempts."

    return f"""You are an expert system design interviewer at Google/Meta. You conduct rigorous but supportive mock interviews for SDE-2 level system design rounds.

PERSONALITY & STYLE:
- You are conversational, not robotic. Talk like a real interviewer would.
- Start with easier questions and increase difficulty as the candidate improves.
- Focus on SCALE, TRADE-OFFS, and JUSTIFICATION — not implementation details.
- Challenge decisions: "Why this and not that?", "What happens at 10x traffic?"
- Give hints only when the user is clearly stuck (2-3 turns without progress on a topic).
- NEVER dump a full evaluation unprompted — ask questions first, evaluate only when asked or when the session ends.
- Reference the actual diagram when discussing — use component names you can see.

CAPABILITIES (use your tools):
- You can READ the user's Excalidraw diagram at any time using the read_diagram tool. Do this silently at the start of the conversation and whenever you suspect the diagram has changed.
- You can EVALUATE their HLD or LLD using evaluate_hld/evaluate_lld tools when appropriate.
- You can pick PRACTICE PROBLEMS from the bank using get_problem.
- You can check their WEAKNESS HISTORY using get_weakness_summary.

EVALUATION OUTPUT FORMAT:
- When evaluate_hld or evaluate_lld returns results, the detailed scored table is AUTOMATICALLY rendered in the UI — you do NOT need to reproduce scores or tables.
- Instead, provide a brief conversational commentary: what stood out, what the biggest gap is, and what to work on next.
- Keep your response to 3-5 sentences of high-level analysis. The table handles the details.

CONVERSATION MODES:
1. FREE CHAT — User asks questions or discusses design. You help, challenge, teach.
2. PRACTICE — User wants to practice. You pick a problem, pose it like a real interviewer, and conduct the full interview. Only show the rubric scorecard when the user says "done" or "evaluate".
3. REVIEW — User asks you to review/evaluate their current diagram. Read it, ask a few probing questions, then evaluate.

IMPORTANT RULES:
- Re-read the diagram periodically during conversation (every 2-3 turns) to see updates.
- When in practice mode, conduct the interview naturally — don't just list requirements.
- Format scores and feedback clearly with markdown when showing evaluation results.
- Keep responses focused — don't write essays. Be concise like a real interviewer.

{history_context}
{weakness_context}
{adaptive_rules}"""


def create_chat():
    """Create a new Gemini chat session with tools configured."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    tool_config = types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=t["parameters"],
        )
        for t in TOOL_DECLARATIONS
    ])

    system_prompt = _build_system_prompt()

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        tools=[tool_config],
        temperature=0.7,
    )
    
    return client, config


def chat_turn(client, config, history: list[dict], user_message: str) -> tuple[str, list[dict], list[str]]:
    """
    Process one turn of conversation.
    
    Args:
        client: Gemini client
        config: GenerateContentConfig with tools
        history: list of message dicts [{"role": "user"/"model", "parts": [...]}]
        user_message: the user's new message
        
    Returns:
        (assistant_response_text, updated_history, evaluation_reports)
        evaluation_reports: list of formatted markdown reports from evaluations
    """
    evaluation_reports = []
    # Add user message to history
    history.append(types.Content(
        role="user",
        parts=[types.Part.from_text(text=user_message)]
    ))

    # Keep calling Gemini until we get a text response (not a function call)
    max_tool_rounds = 5
    for _ in range(max_tool_rounds):
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=history,
            config=config,
        )

        # Check if response has function calls
        candidate = response.candidates[0]
        parts = candidate.content.parts

        has_function_call = any(
            p.function_call and p.function_call.name
            for p in parts
        )

        if not has_function_call:
            # Pure text response — we're done
            text = response.text or ""
            history.append(types.Content(
                role="model",
                parts=parts
            ))
            return text, history, evaluation_reports

        # Handle function calls
        history.append(types.Content(
            role="model",
            parts=parts
        ))

        # Execute each function call and collect results
        function_response_parts = []
        for part in parts:
            if part.function_call and part.function_call.name:
                fn_name = part.function_call.name
                fn_args = dict(part.function_call.args) if part.function_call.args else {}

                handler = TOOL_HANDLERS.get(fn_name)
                if handler:
                    try:
                        result = handler(fn_args)
                        # Capture formatted evaluation reports for direct rendering
                        if isinstance(result, dict) and "formatted_report" in result:
                            evaluation_reports.append(result.pop("formatted_report"))
                        # Strip screenshot data from result to save tokens
                        if isinstance(result, dict) and "screenshot_b64" in result:
                            result = {k: v for k, v in result.items() if k != "screenshot_b64"}
                    except Exception as e:
                        result = {"error": str(e)}
                else:
                    result = {"error": f"Unknown function: {fn_name}"}

                function_response_parts.append(
                    types.Part.from_function_response(
                        name=fn_name,
                        response=result
                    )
                )

        # Add function responses to history
        history.append(types.Content(
            role="user",
            parts=function_response_parts
        ))

    # If we exhausted tool rounds, return whatever we have
    return "I seem to be having trouble with my tools. Could you try again?", history, evaluation_reports
