"""
SQLite session store for evaluation history and weakness tracking.

Stores every evaluation with per-dimension scores and surfaces
recurring weaknesses across sessions.
"""

import sqlite3
import json
from datetime import datetime
from config import DB_PATH, MAX_HISTORY_SESSIONS, WEAKNESS_THRESHOLD


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = _get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            mode TEXT NOT NULL,
            scores TEXT NOT NULL,
            overall_score REAL NOT NULL,
            diagram_json TEXT,
            feedback TEXT,
            problem_name TEXT
        );

        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            title TEXT DEFAULT 'Untitled'
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id)
        );
    """)
    conn.commit()
    conn.close()


def save_session(mode: str, scores: dict, overall_score: float,
                 diagram_json: str = "", feedback: str = "",
                 problem_name: str = "") -> int:
    """Save an evaluation session and return its ID."""
    conn = _get_connection()
    cursor = conn.execute(
        """INSERT INTO sessions (timestamp, mode, scores, overall_score,
           diagram_json, feedback, problem_name)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            datetime.now().isoformat(),
            mode,
            json.dumps(scores),
            overall_score,
            diagram_json,
            feedback,
            problem_name
        )
    )
    session_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return session_id


def get_recent_sessions(mode: str = None, limit: int = None) -> list[dict]:
    """Retrieve recent evaluation sessions."""
    limit = limit or MAX_HISTORY_SESSIONS
    conn = _get_connection()
    
    if mode:
        rows = conn.execute(
            "SELECT * FROM sessions WHERE mode = ? ORDER BY timestamp DESC LIMIT ?",
            (mode, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY timestamp DESC LIMIT ?",
            (limit,)
        ).fetchall()
    
    conn.close()
    return [dict(r) for r in rows]


def get_weakness_summary() -> str:
    """
    Analyze last N sessions and return a weakness summary.
    
    Identifies dimensions that consistently score below the threshold
    across recent sessions for both HLD and LLD.
    """
    conn = _get_connection()
    rows = conn.execute(
        "SELECT mode, scores FROM sessions ORDER BY timestamp DESC LIMIT ?",
        (MAX_HISTORY_SESSIONS,)
    ).fetchall()
    conn.close()
    
    if not rows:
        return ""
    
    # Aggregate scores per dimension per mode
    dimension_scores: dict[str, dict[str, list[int]]] = {}
    for row in rows:
        mode = row["mode"]
        scores = json.loads(row["scores"])
        if mode not in dimension_scores:
            dimension_scores[mode] = {}
        for dim_key, score in scores.items():
            if dim_key not in dimension_scores[mode]:
                dimension_scores[mode][dim_key] = []
            dimension_scores[mode][dim_key].append(score)
    
    weaknesses = []
    for mode, dims in dimension_scores.items():
        for dim_key, scores_list in dims.items():
            if len(scores_list) >= 3:
                below_threshold = sum(1 for s in scores_list if s < WEAKNESS_THRESHOLD)
                if below_threshold >= len(scores_list) * 0.6:
                    avg = sum(scores_list) / len(scores_list)
                    dim_name = dim_key.replace("_", " ").title()
                    weaknesses.append(
                        f"⚠️ {mode.upper()}: You scored below {WEAKNESS_THRESHOLD} on "
                        f"'{dim_name}' in {below_threshold} of your last "
                        f"{len(scores_list)} sessions (avg: {avg:.1f}/5)"
                    )
    
    if weaknesses:
        return "📊 **Recurring Weaknesses:**\n" + "\n".join(weaknesses)
    return ""


def get_session_stats() -> dict:
    """Get aggregate statistics across all sessions."""
    conn = _get_connection()
    
    total = conn.execute("SELECT COUNT(*) as c FROM sessions").fetchone()["c"]
    
    stats = {"total_sessions": total, "by_mode": {}}
    
    for mode in ["hld", "lld"]:
        rows = conn.execute(
            "SELECT scores, overall_score FROM sessions WHERE mode = ?",
            (mode,)
        ).fetchall()
        
        if rows:
            avg_overall = sum(r["overall_score"] for r in rows) / len(rows)
            stats["by_mode"][mode] = {
                "count": len(rows),
                "avg_score": round(avg_overall, 2)
            }
    
    conn.close()
    return stats


# ── Conversation Persistence ──

def create_conversation(title: str = "Untitled") -> int:
    """Create a new conversation and return its ID."""
    conn = _get_connection()
    now = datetime.now().isoformat()
    cursor = conn.execute(
        "INSERT INTO conversations (created_at, updated_at, title) VALUES (?, ?, ?)",
        (now, now, title)
    )
    conv_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return conv_id


def save_message(conversation_id: int, role: str, content: str):
    """Save a message to a conversation."""
    conn = _get_connection()
    now = datetime.now().isoformat()
    conn.execute(
        "INSERT INTO messages (conversation_id, role, content, timestamp) VALUES (?, ?, ?, ?)",
        (conversation_id, role, content, now)
    )
    conn.execute(
        "UPDATE conversations SET updated_at = ? WHERE id = ?",
        (now, conversation_id)
    )
    conn.commit()
    conn.close()


def get_conversation_messages(conversation_id: int) -> list[dict]:
    """Get all messages for a conversation."""
    conn = _get_connection()
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
        (conversation_id,)
    ).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


def get_recent_conversations(limit: int = 10) -> list[dict]:
    """Get recent conversations for the sidebar."""
    conn = _get_connection()
    rows = conn.execute(
        "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
        (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_conversation_title(conversation_id: int, title: str):
    """Update a conversation's title."""
    conn = _get_connection()
    conn.execute(
        "UPDATE conversations SET title = ? WHERE id = ?",
        (title, conversation_id)
    )
    conn.commit()
    conn.close()


# Initialize DB on import
init_db()
