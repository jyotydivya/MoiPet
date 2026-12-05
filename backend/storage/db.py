"""SQLite persistence: chat history, approved memories, focus sessions, small key/value state."""
from __future__ import annotations
import json, sqlite3, threading, time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, content TEXT NOT NULL, character_id TEXT, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL UNIQUE, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS focus_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, planned_s INTEGER NOT NULL, started_ts REAL NOT NULL, ended_ts REAL, completed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._c = sqlite3.connect(self.path, check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        with self._lock:
            self._c.executescript(SCHEMA)
            self._c.commit()

    def close(self) -> None:
        with self._lock:
            self._c.close()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._c.execute(sql, args)
            self._c.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._c.execute(sql, args).fetchall()]

    # chat
    def add_message(self, role: str, content: str, character_id: str | None = None) -> int:
        return self._exec("INSERT INTO messages(role,content,character_id,ts) VALUES(?,?,?,?)",
                          (role, content, character_id, time.time())).lastrowid

    def recent_messages(self, limit: int = 50) -> list[dict]:
        rows = self._all("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,))
        return rows[::-1]

    def clear_messages(self) -> None:
        self._exec("DELETE FROM messages")

    # memories (only ever added after the user approves)
    def add_memory(self, text: str) -> None:
        self._exec("INSERT OR IGNORE INTO memories(text,ts) VALUES(?,?)", (text.strip()[:300], time.time()))

    def memories(self) -> list[dict]:
        return self._all("SELECT * FROM memories ORDER BY id")

    def delete_memory(self, mid: int) -> None:
        self._exec("DELETE FROM memories WHERE id=?", (mid,))

    # focus sessions
    def start_session(self, kind: str, planned_s: int) -> int:
        return self._exec("INSERT INTO focus_sessions(kind,planned_s,started_ts) VALUES(?,?,?)",
                          (kind, planned_s, time.time())).lastrowid

    def end_session(self, sid: int, completed: bool) -> None:
        self._exec("UPDATE focus_sessions SET ended_ts=?, completed=? WHERE id=?", (time.time(), int(completed), sid))

    def focus_history(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT * FROM focus_sessions ORDER BY id DESC LIMIT ?", (limit,))

    def focus_stats(self) -> dict[str, Any]:
        today = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        rows = self._all("SELECT planned_s, started_ts, ended_ts, completed FROM focus_sessions WHERE kind='focus'")
        done = [r for r in rows if r["completed"]]
        def minutes(rs): return round(sum(r["planned_s"] for r in rs) / 60)
        return {"completed_total": len(done), "minutes_total": minutes(done),
                "completed_today": len([r for r in done if r["started_ts"] >= today]),
                "minutes_today": minutes([r for r in done if r["started_ts"] >= today]),
                "abandoned_total": len(rows) - len(done) - len([r for r in rows if r["ended_ts"] is None])}

    # kv
    def kv_set(self, key: str, value: Any) -> None:
        self._exec("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    def kv_get(self, key: str, default: Any = None) -> Any:
        rows = self._all("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def kv_delete(self, key: str) -> None:
        self._exec("DELETE FROM kv WHERE key=?", (key,))
