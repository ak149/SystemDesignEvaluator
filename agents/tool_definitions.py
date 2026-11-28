"""
Tool definitions for the interviewer agent.

These are the functions the Gemini agent can call during conversation.
Each tool maps to an internal sub-agent or utility.
"""

import json
import random
from pathlib import Path
from config import PROBLEMS_DIR
from tools.devtools_mcp import read_diagram, get_diagram_summary
from memory.session_store import (
    save_session, get_recent_sessions, get_weakness_summary, get_session_stats
)
from agents import hld_evaluator, lld_evaluator


# ── Tool Implementations ──

def tool_read_diagram() -> dict:
    """Read the current Excalidraw diagram from Chrome."""
    try:
        data = read_diagram()
        summary = get_diagram_summary(data.get("elements", []))
        return {
            "success": True,
            "summary": summary,
            "element_count": len(data.get("elements", [])),
            "raw_json": data.get("raw_json", "[]"),
            "screenshot_b64": data.get("screenshot_b64", ""),
        }
    except (ConnectionError, RuntimeError) as e:
        return {"success": False, "error": str(e)}


def tool_evaluate_hld(raw_json: str = "", screenshot_b64: str = "") -> dict:
    """Run HLD evaluation on the current diagram."""
    if not raw_json:
        diagram = tool_read_diagram()
        if not diagram["success"]:
            return diagram
        raw_json = diagram["raw_json"]
        screenshot_b64 = diagram.get("screenshot_b64", "")

    elements = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    diagram_data = {
        "elements": elements,
        "raw_json": raw_json if isinstance(raw_json, str) else json.dumps(raw_json),
        "screenshot_b64": screenshot_b64,
    }
    weakness = get_weakness_summary()
    result = hld_evaluator.evaluate(diagram_data, weakness)

    # Save to session history
    scores = result.get("scores", {})
    overall = result.get("overall_score", 0)
    session_id = save_session(
        mode="hld", scores=scores, overall_score=overall,
        diagram_json=diagram_data["raw_json"],
        feedback=result.get("summary", "")
    )
    result["session_id"] = session_id
    result["formatted_report"] = _format_report("HLD", result)
    return result


def tool_evaluate_lld(raw_json: str = "", screenshot_b64: str = "") -> dict:
    """Run LLD evaluation on the current diagram."""
    if not raw_json:
        diagram = tool_read_diagram()
        if not diagram["success"]:
            return diagram
        raw_json = diagram["raw_json"]
        screenshot_b64 = diagram.get("screenshot_b64", "")

    elements = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    diagram_data = {
        "elements": elements,
        "raw_json": raw_json if isinstance(raw_json, str) else json.dumps(raw_json),
        "screenshot_b64": screenshot_b64,
    }
    weakness = get_weakness_summary()
    result = lld_evaluator.evaluate(diagram_data, weakness)

    scores = result.get("scores", {})
    overall = result.get("overall_score", 0)
    session_id = save_session(
        mode="lld", scores=scores, overall_score=overall,
        diagram_json=diagram_data["raw_json"],
        feedback=result.get("summary", "")
    )
    result["session_id"] = session_id
    result["formatted_report"] = _format_report("LLD", result)
    return result


def _format_report(mode: str, result: dict) -> str:
    """Format evaluation result into a structured markdown report."""
    lines = [f"## {mode} Evaluation Report\n"]

    overall = result.get("overall_score", 0)
    emoji = "🟢" if overall >= 4 else "🟡" if overall >= 3 else "🔴"
    lines.append(f"### {emoji} Overall Score: {overall:.1f} / 5.0\n")
    lines.append(f"**Summary:** {result.get('summary', 'N/A')}\n")
    lines.append(f"🎯 **Top Priority:** {result.get('top_priority', 'N/A')}\n")

    scores = result.get("scores", {})
    feedback = result.get("feedback", {})

    if scores:
        lines.append("---")
        lines.append("| Dimension | Score | Strengths | Improvements |")
        lines.append("|-----------|:-----:|-----------|--------------|")
        for dim_key, score in scores.items():
            dim_emoji = "🟢" if score >= 4 else "🟡" if score >= 3 else "🔴"
            dim_name = dim_key.replace("_", " ").title()
            fb = feedback.get(dim_key, {})
            strengths = fb.get("strengths", "-")
            improvements = fb.get("improvements", "-")
            lines.append(f"| {dim_emoji} {dim_name} | **{score}/5** | {strengths} | {improvements} |")

        lines.append("")
        # Detailed examples section
        examples = [(k, v.get("example", "")) for k, v in feedback.items() if v.get("example")]
        if examples:
            lines.append("### 💡 How to score higher\n")
            for dim_key, example in examples:
                dim_name = dim_key.replace("_", " ").title()
                lines.append(f"- **{dim_name}:** {example}")
            lines.append("")

    lines.append(f"\n*Session #{result.get('session_id', '?')} saved.*")
    return "\n".join(lines)


def tool_get_problem(topic: str = "") -> dict:
    """Pick a problem from the problem bank. If topic given, find matching; else random."""
    problems = list(PROBLEMS_DIR.glob("*.json"))
    if not problems:
        return {"success": False, "error": "No problems in the bank."}

    if topic:
        topic_lower = topic.lower().replace(" ", "_").replace("-", "_")
        for p in problems:
            if topic_lower in p.stem.lower():
                with open(p) as f:
                    return {"success": True, "problem": json.load(f)}
        # Fuzzy match on title
        for p in problems:
            with open(p) as f:
                data = json.load(f)
            if topic.lower() in data.get("title", "").lower():
                return {"success": True, "problem": data}
        return {
            "success": False,
            "error": f"No problem matching '{topic}'. Available: {[p.stem for p in problems]}"
        }

    # Random pick
    with open(random.choice(problems)) as f:
        return {"success": True, "problem": json.load(f)}


def tool_get_weakness_summary() -> dict:
    """Get recurring weakness summary from session history."""
    summary = get_weakness_summary()
    stats = get_session_stats()
    return {
        "weakness_summary": summary or "No recurring weaknesses detected yet.",
        "stats": stats,
    }


def tool_list_problems() -> dict:
    """List all available problems in the bank."""
    problems = []
    for p in sorted(PROBLEMS_DIR.glob("*.json")):
        with open(p) as f:
            data = json.load(f)
        problems.append({
            "id": data.get("id", p.stem),
            "title": data.get("title", p.stem),
            "difficulty": data.get("difficulty", "unknown"),
        })
    return {"problems": problems}


# ── Gemini Function Declarations ──
# These are the schemas Gemini uses for function-calling

TOOL_DECLARATIONS = [
    {
        "name": "read_diagram",
        "description": "Read the current Excalidraw diagram from the user's browser. Call this to see what the user has drawn. Returns a summary of elements and labels.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "evaluate_hld",
        "description": "Run a full High-Level Design (HLD) evaluation on the current diagram. Scores across 8 dimensions: functional requirements, NFRs, component justification, data flow, SPOFs, CAP theorem, bottlenecks, back-of-envelope estimates. Call this when the user wants their HLD evaluated or when you want to provide a scored rubric.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "evaluate_lld",
        "description": "Run a full Low-Level Design (LLD) evaluation on the current diagram. Scores across 6 dimensions: SOLID principles, cohesion/coupling, API contracts, DB schema, error handling, design patterns. Call this when the user wants their LLD evaluated or when you want to provide a scored rubric.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_problem",
        "description": "Get a system design problem from the problem bank for practice. Optionally specify a topic like 'rate limiter' or 'url shortener'. If no topic is given, picks a random problem.",
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Optional topic to search for (e.g. 'rate limiter', 'cache', 'notification')",
                },
            },
        },
    },
    {
        "name": "get_weakness_summary",
        "description": "Get the user's recurring weaknesses and session statistics from past evaluations. Use this to understand what areas the user struggles with.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "list_problems",
        "description": "List all available system design problems in the problem bank with their titles and difficulty levels.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
]

# Map function names to implementations
TOOL_HANDLERS = {
    "read_diagram": lambda args: tool_read_diagram(),
    "evaluate_hld": lambda args: tool_evaluate_hld(),
    "evaluate_lld": lambda args: tool_evaluate_lld(),
    "get_problem": lambda args: tool_get_problem(args.get("topic", "")),
    "get_weakness_summary": lambda args: tool_get_weakness_summary(),
    "list_problems": lambda args: tool_list_problems(),
}
