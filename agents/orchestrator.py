"""
Orchestrator — routes user commands to the correct evaluator.

Parses user input from the Streamlit chat and dispatches to
HLD or LLD evaluator. Handles diagram fetching and session storage.
"""

from tools.devtools_mcp import read_diagram
from agents import hld_evaluator, lld_evaluator
from memory.session_store import save_session, get_weakness_summary, get_session_stats


def handle_command(user_input: str) -> dict:
    """
    Process a user command and return the evaluation result.
    
    Args:
        user_input: raw text from the Streamlit chat
        
    Returns:
        dict with keys: mode, result, error (if any)
    """
    command = user_input.strip().lower()
    
    if command in ("hld", "lld"):
        return _run_evaluation(command)
    elif command == "stats":
        return _get_stats()
    elif command == "help":
        return _get_help()
    else:
        return {
            "mode": "help",
            "result": None,
            "message": _get_help()["message"],
            "error": None
        }


def _run_evaluation(mode: str) -> dict:
    """Fetch diagram, run evaluation, save session."""
    # Read live diagram from Chrome
    try:
        diagram_data = read_diagram()
    except (ConnectionError, RuntimeError) as e:
        return {
            "mode": mode,
            "result": None,
            "error": str(e)
        }
    
    # Get weakness context from past sessions
    weakness_summary = get_weakness_summary()
    
    # Run the appropriate evaluator
    evaluator = hld_evaluator if mode == "hld" else lld_evaluator
    
    try:
        result = evaluator.evaluate(diagram_data, weakness_summary)
    except Exception as e:
        return {
            "mode": mode,
            "result": None,
            "error": f"Evaluation failed: {str(e)}"
        }
    
    # Save session to SQLite
    scores = result.get("scores", {})
    overall = result.get("overall_score", 0)
    feedback_text = result.get("summary", "")
    
    session_id = save_session(
        mode=mode,
        scores=scores,
        overall_score=overall,
        diagram_json=diagram_data.get("raw_json", ""),
        feedback=feedback_text
    )
    
    result["session_id"] = session_id
    result["weakness_summary"] = weakness_summary
    
    return {
        "mode": mode,
        "result": result,
        "error": None
    }


def _get_stats() -> dict:
    """Return session statistics."""
    stats = get_session_stats()
    weakness = get_weakness_summary()
    
    return {
        "mode": "stats",
        "result": stats,
        "message": weakness or "No recurring weaknesses detected yet.",
        "error": None
    }


def _get_help() -> dict:
    return {
        "mode": "help",
        "result": None,
        "message": (
            "**System Design Evaluator — Commands:**\n\n"
            "| Command | Action |\n"
            "|---------|--------|\n"
            "| `hld` | Evaluate your High-Level Design diagram |\n"
            "| `lld` | Evaluate your Low-Level Design diagram |\n"
            "| `stats` | View session history and weakness trends |\n"
            "| `help` | Show this help message |\n\n"
            "**Prerequisites:**\n"
            "1. Chrome running with `--remote-debugging-port=9222`\n"
            "2. excalidraw.com open with your diagram\n"
            "3. Gemini API key set in `.env`"
        ),
        "error": None
    }
