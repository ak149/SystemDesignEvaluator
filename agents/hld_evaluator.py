"""
HLD Evaluator — evaluates high-level system design diagrams against a structured rubric.

Sends diagram JSON + screenshot to Gemini 2.5 Flash with the HLD rubric,
and returns a scored report with per-dimension feedback.
"""

import json
import yaml
import base64
from pathlib import Path
from google import genai
from google.genai import types
from config import GEMINI_API_KEY, GEMINI_MODEL, RUBRICS_DIR


def _load_rubric() -> dict:
    with open(RUBRICS_DIR / "hld.yaml", "r") as f:
        return yaml.safe_load(f)


def _build_rubric_text(rubric: dict) -> str:
    """Format the rubric into a clear text block for the LLM prompt."""
    lines = ["## HLD Evaluation Rubric\n"]
    for dim in rubric["dimensions"]:
        lines.append(f"### {dim['name']} ({dim['key']})")
        lines.append(f"{dim['description']}\n")
        lines.append("Scoring guide:")
        for score, desc in sorted(dim["scoring"].items()):
            lines.append(f"  {score}/5: {desc}")
        lines.append("")
    return "\n".join(lines)


SYSTEM_PROMPT = """You are an expert system design interviewer at a top tech company (Google/Meta level).
You evaluate High-Level Design (HLD) diagrams with extreme rigor and specificity.

Your evaluation must be:
1. SPECIFIC — reference actual components, arrows, and labels visible in the diagram
2. ACTIONABLE — every improvement note must say exactly what to add or change
3. CALIBRATED — use the full 1-5 scale honestly; a 3 is average, not bad
4. ENCOURAGING — acknowledge what's done well before critiquing

You will receive:
- A screenshot of the Excalidraw diagram
- The raw JSON elements of the diagram
- The HLD rubric with scoring guides

Return your evaluation as a valid JSON object with this exact structure:
{
    "scores": {
        "<dimension_key>": <score 1-5>,
        ...
    },
    "feedback": {
        "<dimension_key>": {
            "score": <1-5>,
            "strengths": "<what's good>",
            "improvements": "<specific actionable improvements>",
            "example": "<concrete example of what a higher score would look like>"
        },
        ...
    },
    "overall_score": <weighted average as float>,
    "summary": "<2-3 sentence overall assessment>",
    "top_priority": "<the single most impactful thing to improve next>"
}

Return ONLY the JSON — no markdown fences, no explanation outside the JSON."""


def evaluate(diagram_data: dict, weakness_summary: str = "") -> dict:
    """
    Run HLD evaluation on the given diagram data.
    
    Args:
        diagram_data: dict with 'elements', 'screenshot_b64', 'raw_json'
        weakness_summary: optional string of recurring weaknesses to pay attention to
        
    Returns:
        dict with scores, feedback, overall_score, summary, top_priority
    """
    rubric = _load_rubric()
    rubric_text = _build_rubric_text(rubric)
    
    # Build the prompt parts
    prompt_parts = []
    
    # Add weakness context if available
    context = ""
    if weakness_summary:
        context = f"\n\n**Context from past sessions:**\n{weakness_summary}\nPay extra attention to these weak areas.\n"
    
    # Diagram JSON summary
    elements = diagram_data.get("elements", [])
    diagram_summary = _summarize_elements(elements)
    
    user_prompt = f"""Evaluate this High-Level Design diagram.

{rubric_text}
{context}

## Diagram Elements (JSON)
```json
{diagram_data.get('raw_json', '[]')[:15000]}
```

## Diagram Summary
{diagram_summary}

Evaluate against every rubric dimension. Return ONLY valid JSON."""

    # Build content parts for Gemini
    content_parts = []
    
    # Add screenshot if available
    screenshot_b64 = diagram_data.get("screenshot_b64", "")
    if screenshot_b64:
        content_parts.append(types.Part.from_bytes(
            data=base64.b64decode(screenshot_b64),
            mime_type="image/png"
        ))
    
    content_parts.append(types.Part.from_text(text=user_prompt))
    
    # Call Gemini
    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=content_parts,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.3,
        )
    )
    
    # Parse the response
    response_text = response.text.strip()
    # Strip markdown fences if present
    if response_text.startswith("```"):
        response_text = response_text.split("\n", 1)[1]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
        response_text = response_text.strip()
    
    try:
        result = json.loads(response_text)
    except json.JSONDecodeError:
        result = {
            "scores": {},
            "feedback": {},
            "overall_score": 0,
            "summary": f"Failed to parse LLM response. Raw output:\n{response_text[:500]}",
            "top_priority": "N/A — evaluation parsing failed"
        }
    
    return result


def _summarize_elements(elements: list) -> str:
    """Create a human-readable summary of diagram elements."""
    if not elements:
        return "No diagram elements found."
    
    type_counts = {}
    text_labels = []
    for el in elements:
        t = el.get("type", "unknown")
        type_counts[t] = type_counts.get(t, 0) + 1
        if el.get("type") == "text" and el.get("text"):
            text_labels.append(el["text"].strip())
    
    lines = [f"Total elements: {len(elements)}"]
    for t, c in sorted(type_counts.items()):
        lines.append(f"  {t}: {c}")
    if text_labels:
        lines.append(f"Labels: {', '.join(text_labels[:60])}")
    return "\n".join(lines)
