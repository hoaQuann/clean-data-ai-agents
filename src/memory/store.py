"""Persistent SQLite Chat History + Long-Term Memory Store."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import settings


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class MemoryManager:
    """Manages both session-scoped chat history and cross-session long-term memory."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (settings.memory_path / "agent_memory.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    active_dataset TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_calls_json TEXT DEFAULT '[]',
                    charts_json TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS long_term_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    dataset_scope TEXT DEFAULT 'global',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_ltm_scope ON long_term_memory(dataset_scope, category);
                """
            )

    # ------------------------------------------------------------------
    # Session & Chat History Methods
    # ------------------------------------------------------------------
    def create_session(self, title: str = "New Analysis Session", active_dataset: str = "") -> str:
        session_id = f"sess_{uuid.uuid4().hex[:10]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, title, active_dataset, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, title, active_dataset, now, now),
            )
        return session_id

    def ensure_session(self, session_id: str, title: str = "Chat Session", active_dataset: str = "") -> str:
        now = _utc_now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT session_id FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, title, active_dataset, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (session_id, title, active_dataset, now, now),
                )
        return session_id

    def update_session(
        self,
        session_id: str,
        title: Optional[str] = None,
        active_dataset: Optional[str] = None,
    ) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            if title is not None and active_dataset is not None:
                conn.execute(
                    "UPDATE sessions SET title = ?, active_dataset = ?, updated_at = ? WHERE session_id = ?",
                    (title, active_dataset, now, session_id),
                )
            elif title is not None:
                conn.execute(
                    "UPDATE sessions SET title = ?, updated_at = ? WHERE session_id = ?",
                    (title, now, session_id),
                )
            elif active_dataset is not None:
                conn.execute(
                    "UPDATE sessions SET active_dataset = ?, updated_at = ? WHERE session_id = ?",
                    (active_dataset, now, session_id),
                )

    def list_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.*, COUNT(m.id) AS message_count
                FROM sessions s
                LEFT JOIN messages m ON s.session_id = m.session_id
                GROUP BY s.session_id
                ORDER BY s.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        charts: Optional[List[str]] = None,
    ) -> int:
        self.ensure_session(session_id)
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (session_id, role, content, tool_calls_json, charts_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    role,
                    content,
                    json.dumps(tool_calls or [], ensure_ascii=False),
                    json.dumps(charts or [], ensure_ascii=False),
                    now,
                ),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE session_id = ?",
                (now, session_id),
            )
            return int(cur.lastrowid)

    def get_messages(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, tool_calls_json, charts_json, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        result: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["tool_calls"] = json.loads(item.pop("tool_calls_json") or "[]")
            item["charts"] = json.loads(item.pop("charts_json") or "[]")
            result.append(item)
        return result

    # ------------------------------------------------------------------
    # Long-Term Memory Methods (Cross-Session User Rules & Insights)
    # ------------------------------------------------------------------
    def save_memory(
        self,
        content: str,
        category: str = "convention",
        dataset_scope: str = "global",
    ) -> int:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO long_term_memory (category, dataset_scope, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (category.strip(), dataset_scope.strip() or "global", content.strip(), now),
            )
            return int(cur.lastrowid)

    def recall_memories(
        self,
        query: str = "",
        dataset_scope: Optional[str] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if dataset_scope:
                rows = conn.execute(
                    """
                    SELECT * FROM long_term_memory
                    WHERE dataset_scope IN ('global', ?)
                    ORDER BY id DESC
                    """,
                    (dataset_scope,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM long_term_memory ORDER BY id DESC"
                ).fetchall()

        records = [dict(r) for r in rows]
        if not query.strip():
            return records[:limit]

        terms = [t.lower() for t in query.split() if len(t) >= 2]
        scored = []
        for rec in records:
            haystack = f"{rec['category']} {rec['dataset_scope']} {rec['content']}".lower()
            score = sum(1 for t in terms if t in haystack)
            scored.append((score, rec["id"], rec))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        filtered = [rec for score, _, rec in scored if score > 0]
        return (filtered or records)[:limit]

    def list_all_memories(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self.recall_memories(query="", limit=limit)

    def delete_memory(self, memory_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM long_term_memory WHERE id = ?", (memory_id,))


_memory_singleton: MemoryManager | None = None


def get_memory_manager() -> MemoryManager:
    global _memory_singleton
    if _memory_singleton is None:
        _memory_singleton = MemoryManager()
    return _memory_singleton


def get_langgraph_checkpoint_db_path() -> Path:
    path = settings.memory_path / "langgraph_checkpoints.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
