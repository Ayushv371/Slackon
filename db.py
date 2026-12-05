"""SQLite database layer and seed data for Slackon."""

from __future__ import annotations

from contextlib import contextmanager
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(__file__).resolve().parent / "slackon.db"

_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    avatar_color TEXT NOT NULL DEFAULT '#4A154B',
    status_emoji TEXT NOT NULL DEFAULT '',
    status_text TEXT NOT NULL DEFAULT '',
    presence TEXT NOT NULL DEFAULT 'online',
    is_bot INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT '',
    is_private INTEGER NOT NULL DEFAULT 0,
    is_dm INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_members (
    channel_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    last_read_at REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (channel_id, user_id),
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    parent_id TEXT DEFAULT NULL,
    content TEXT NOT NULL,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    is_edited INTEGER NOT NULL DEFAULT 0,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_id) REFERENCES messages(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reactions (
    message_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    emoji TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (message_id, user_id, emoji),
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS saved_items (
    user_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, message_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_channel_time
    ON messages(channel_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_parent
    ON messages(parent_id, created_at);
"""


class Database:
    """Thread-safe SQLite wrapper for Slackon."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(_SCHEMA)
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count == 0:
                self._seed(conn)

    def _seed(self, conn: sqlite3.Connection) -> None:
        now = time.time()
        users = [
            ("u_you", "alex", "Alex Rivera", "Staff Product Engineer", "#1164A3", "🚀", "Shipping Slackon", "online", 0, now - 86400 * 30),
            ("u_maya", "maya", "Maya Lin", "Design Systems Lead", "#E01E5A", "🎨", "Polishing tokens", "online", 0, now - 86400 * 28),
            ("u_jordan", "jordan", "Jordan Vance", "Backend Architect", "#2BAC76", "⚡", "Optimizing queries", "online", 0, now - 86400 * 25),
            ("u_samira", "samira", "Samira Patel", "Product Manager", "#ECB22E", "📅", "In sprint planning", "away", 0, now - 86400 * 20),
            ("u_liam", "liam", "Liam O'Connor", "DevOps Engineer", "#611F69", "🛠️", "Deploying v2.4", "dnd", 0, now - 86400 * 18),
            ("u_bot", "slackonbot", "SlackonBot", "Workspace Assistant", "#36C5F0", "🤖", "Always here to help", "online", 1, now - 86400 * 30),
        ]
        conn.executemany(
            """
            INSERT INTO users (id, username, display_name, title, avatar_color, status_emoji, status_text, presence, is_bot, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            users,
        )

        channels = [
            ("c_general", "general", "Company-wide announcements and work-based matters", "Welcome to Slackon HQ! 🎉", 0, 0, "u_you", now - 86400 * 30),
            ("c_engineering", "engineering", "Architecture, PRs, incidents, and technical deep-dives", "Zero-downtime deploys & clean diffs", 0, 0, "u_jordan", now - 86400 * 29),
            ("c_design", "design", "UI/UX critiques, Figma specs, and design system updates", "Pixel-perfect craft ✨", 0, 0, "u_maya", now - 86400 * 27),
            ("c_announcements", "announcements", "Official Slackon releases and milestone updates", "Read-only feel, high signal", 0, 0, "u_samira", now - 86400 * 26),
            ("c_random", "random", "Non-work banter, coffee recs, and weekend plans", "Watercooler chat ☕", 0, 0, "u_you", now - 86400 * 25),
            ("c_leadership", "leadership", "Private sync for leads and roadmap planning", "Q4 Roadmap & Hiring", 1, 0, "u_samira", now - 86400 * 20),
            ("dm_you_maya", "dm-alex-maya", "Direct message", "", 1, 1, "u_you", now - 86400 * 10),
            ("dm_you_jordan", "dm-alex-jordan", "Direct message", "", 1, 1, "u_you", now - 86400 * 9),
            ("dm_you_bot", "dm-alex-slackonbot", "Direct message", "", 1, 1, "u_you", now - 86400 * 8),
        ]
        conn.executemany(
            """
            INSERT INTO channels (id, name, description, topic, is_private, is_dm, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            channels,
        )

        public_ids = ["c_general", "c_engineering", "c_design", "c_announcements", "c_random"]
        all_user_ids = [u[0] for u in users]
        memberships: list[tuple[str, str, float]] = []
        for cid in public_ids:
            for uid in all_user_ids:
                memberships.append((cid, uid, now - 3600))
        for uid in ["u_you", "u_maya", "u_jordan", "u_samira"]:
            memberships.append(("c_leadership", uid, now - 7200))
        memberships.extend([
            ("dm_you_maya", "u_you", now - 3600),
            ("dm_you_maya", "u_maya", now - 3600),
            ("dm_you_jordan", "u_you", now - 3600),
            ("dm_you_jordan", "u_jordan", now - 3600),
            ("dm_you_bot", "u_you", now - 3600),
            ("dm_you_bot", "u_bot", now - 3600),
        ])
        conn.executemany(
            "INSERT INTO channel_members (channel_id, user_id, last_read_at) VALUES (?, ?, ?)",
            memberships,
        )

        seed_messages = [
            ("m_1", "c_general", "u_samira", None, "Hey team! Welcome to **Slackon** — our new workspace hub. Feel free to explore channels, start threads, and react with emojis.", 1, 0, 0, now - 7200, now - 7200),
            ("m_2", "c_general", "u_maya", None, "Loving the crisp typography and aubergine sidebar! Just pushed the updated icon set to `#design`.", 0, 0, 0, now - 6900, now - 6900),
            ("m_3", "c_general", "u_jordan", None, "Real-time SSE sync is live too — open two tabs side by side to see messages and reactions update instantaneously ⚡", 0, 0, 0, now - 6600, now - 6600),
            ("m_4", "c_general", "u_jordan", "m_3", "Also added SQLite WAL-friendly locking so concurrent writes stay rock solid.", 0, 0, 0, now - 6400, now - 6400),
            ("m_5", "c_general", "u_you", "m_3", "Nice! That makes testing multi-user flows super smooth.", 0, 0, 0, now - 6200, now - 6200),
            ("m_6", "c_general", "u_bot", None, "Tip: Mention `@slackonbot` in any channel if you want a quick status check, summary, or test reply!", 0, 0, 0, now - 3000, now - 3000),
            ("m_7", "c_engineering", "u_jordan", None, "Deployed the new query index on `messages(channel_id, created_at)`:\n```sql\nCREATE INDEX idx_messages_channel_time ON messages(channel_id, created_at);\n```\nLatency dropped under 2ms.", 1, 0, 0, now - 5400, now - 5400),
            ("m_8", "c_engineering", "u_liam", None, "Awesome numbers. Monitoring looks green across all nodes.", 0, 0, 0, now - 5000, now - 5000),
            ("m_9", "c_design", "u_maya", None, "Here is our spacing scale: `4px`, `8px`, `12px`, `16px`, `24px`. Try toggling **Dark Mode** from the top bar!", 0, 0, 0, now - 4800, now - 4800),
            ("m_10", "c_announcements", "u_samira", None, "🎉 **Slackon v1.0** is officially live! Key highlights:\n- Real-time channels & DMs\n- Threaded conversations\n- Emoji reactions, pins, & saved items\n- Instant `Ctrl+K` / `Cmd+K` search", 1, 0, 0, now - 4000, now - 4000),
            ("m_11", "c_random", "u_liam", None, "Anyone else trying a new pour-over roast this week? ☕", 0, 0, 0, now - 3500, now - 3500),
            ("m_12", "c_leadership", "u_samira", None, "Let's finalize Q4 priorities in this private channel before Friday.", 0, 0, 0, now - 3200, now - 3200),
            ("m_13", "dm_you_maya", "u_maya", None, "Hey Alex! Can you take a quick look at the thread drawer contrast when you have a minute?", 0, 0, 0, now - 1800, now - 1800),
            ("m_14", "dm_you_jordan", "u_jordan", None, "Ping me when you're ready to benchmark the SSE broadcast loop.", 0, 0, 0, now - 1200, now - 1200),
            ("m_15", "dm_you_bot", "u_bot", None, "Hi Alex! 👋 I'm **SlackonBot**. Ask me anything or try typing `help`.", 0, 0, 0, now - 900, now - 900),
        ]
        conn.executemany(
            """
            INSERT INTO messages (id, channel_id, user_id, parent_id, content, is_pinned, is_edited, is_deleted, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_messages,
        )

        reactions = [
            ("m_1", "u_you", "🎉", now - 7100),
            ("m_1", "u_maya", "🎉", now - 7050),
            ("m_1", "u_jordan", "🚀", now - 7000),
            ("m_3", "u_you", "⚡", now - 6500),
            ("m_7", "u_you", "🔥", now - 5300),
            ("m_10", "u_maya", "👏", now - 3900),
            ("m_10", "u_jordan", "🚀", now - 3850),
        ]
        conn.executemany(
            "INSERT INTO reactions (message_id, user_id, emoji, created_at) VALUES (?, ?, ?, ?)",
            reactions,
        )

    def _row_to_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def get_bootstrap(self, current_user_id: str = "u_you") -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY is_bot ASC, display_name ASC")]
            current_user = next((u for u in users if u["id"] == current_user_id), users[0])

            channels_rows = conn.execute(
                """
                SELECT c.*, cm.last_read_at
                FROM channels c
                JOIN channel_members cm ON cm.channel_id = c.id AND cm.user_id = ?
                ORDER BY c.is_dm ASC, c.is_private ASC, c.name ASC
                """,
                (current_user["id"],),
            ).fetchall()

            channels: list[dict[str, Any]] = []
            for row in channels_rows:
                ch = dict(row)
                unread = conn.execute(
                    """
                    SELECT COUNT(*) FROM messages
                    WHERE channel_id = ? AND parent_id IS NULL AND is_deleted = 0
                      AND created_at > ? AND user_id != ?
                    """,
                    (ch["id"], ch["last_read_at"], current_user["id"]),
                ).fetchone()[0]
                ch["unread_count"] = unread

                members = [
                    r["user_id"]
                    for r in conn.execute(
                        "SELECT user_id FROM channel_members WHERE channel_id = ?",
                        (ch["id"],),
                    )
                ]
                ch["member_ids"] = members
                if ch["is_dm"]:
                    other_ids = [uid for uid in members if uid != current_user["id"]]
                    ch["dm_user_id"] = other_ids[0] if other_ids else current_user["id"]
                channels.append(ch)

            saved_ids = [
                r["message_id"]
                for r in conn.execute(
                    "SELECT message_id FROM saved_items WHERE user_id = ? ORDER BY created_at DESC",
                    (current_user["id"],),
                )
            ]

            return {
                "workspace": {"name": "Slackon HQ", "domain": "slackon.local"},
                "current_user": current_user,
                "users": users,
                "channels": channels,
                "saved_message_ids": saved_ids,
            }

    def _hydrate_messages(self, conn: sqlite3.Connection, rows: list[sqlite3.Row], current_user_id: str) -> list[dict[str, Any]]:
        if not rows:
            return []
        msg_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" for _ in msg_ids)

        react_rows = conn.execute(
            f"SELECT message_id, user_id, emoji FROM reactions WHERE message_id IN ({placeholders}) ORDER BY created_at ASC",
            msg_ids,
        ).fetchall()

        react_map: dict[str, dict[str, list[str]]] = {}
        for rr in react_rows:
            by_emoji = react_map.setdefault(rr["message_id"], {})
            by_emoji.setdefault(rr["emoji"], []).append(rr["user_id"])

        reply_rows = conn.execute(
            f"""
            SELECT parent_id, COUNT(*) AS cnt, MAX(created_at) AS last_reply_at
            FROM messages
            WHERE parent_id IN ({placeholders}) AND is_deleted = 0
            GROUP BY parent_id
            """,
            msg_ids,
        ).fetchall()
        reply_map = {r["parent_id"]: {"count": r["cnt"], "last_reply_at": r["last_reply_at"]} for r in reply_rows}

        saved_set = {
            r["message_id"]
            for r in conn.execute(
                f"SELECT message_id FROM saved_items WHERE user_id = ? AND message_id IN ({placeholders})",
                [current_user_id, *msg_ids],
            )
        }

        result: list[dict[str, Any]] = []
        for r in rows:
            m = dict(r)
            raw_reacts = react_map.get(m["id"], {})
            m["reactions"] = [
                {"emoji": emoji, "user_ids": uids, "count": len(uids)}
                for emoji, uids in raw_reacts.items()
            ]
            rep = reply_map.get(m["id"], {"count": 0, "last_reply_at": None})
            m["reply_count"] = rep["count"]
            m["last_reply_at"] = rep["last_reply_at"]
            m["is_saved"] = m["id"] in saved_set
            result.append(m)
        return result

    def get_channel_messages(self, channel_id: str, current_user_id: str = "u_you", limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE channel_id = ? AND parent_id IS NULL AND is_deleted = 0
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (channel_id, limit),
            ).fetchall()
            return self._hydrate_messages(conn, rows, current_user_id)

    def get_thread(self, parent_id: str, current_user_id: str = "u_you") -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            parent = conn.execute(
                "SELECT * FROM messages WHERE id = ? AND is_deleted = 0",
                (parent_id,),
            ).fetchone()
            if not parent:
                return None
            replies = conn.execute(
                """
                SELECT * FROM messages
                WHERE parent_id = ? AND is_deleted = 0
                ORDER BY created_at ASC
                """,
                (parent_id,),
            ).fetchall()
            hydrated = self._hydrate_messages(conn, [parent, *replies], current_user_id)
            return {"parent": hydrated[0], "replies": hydrated[1:]}

    def create_message(self, channel_id: str, user_id: str, content: str, parent_id: str | None = None) -> dict[str, Any]:
        now = time.time()
        msg_id = f"m_{uuid.uuid4().hex[:10]}"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (id, channel_id, user_id, parent_id, content, is_pinned, is_edited, is_deleted, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?, ?)
                """,
                (msg_id, channel_id, user_id, parent_id, content, now, now),
            )
            conn.execute(
                "UPDATE channel_members SET last_read_at = ? WHERE channel_id = ? AND user_id = ?",
                (now, channel_id, user_id),
            )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()
            return self._hydrate_messages(conn, [row], user_id)[0]

    def update_message(self, message_id: str, user_id: str, content: str) -> dict[str, Any] | None:
        now = time.time()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM messages WHERE id = ? AND is_deleted = 0", (message_id,)).fetchone()
            if not existing or existing["user_id"] != user_id:
                return None
            conn.execute(
                "UPDATE messages SET content = ?, is_edited = 1, updated_at = ? WHERE id = ?",
                (content, now, message_id),
            )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            return self._hydrate_messages(conn, [row], user_id)[0]

    def delete_message(self, message_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM messages WHERE id = ? AND is_deleted = 0", (message_id,)).fetchone()
            if not existing or existing["user_id"] != user_id:
                return None
            conn.execute("UPDATE messages SET is_deleted = 1, updated_at = ? WHERE id = ?", (time.time(), message_id))
            return {"id": message_id, "channel_id": existing["channel_id"], "parent_id": existing["parent_id"]}

    def toggle_reaction(self, message_id: str, user_id: str, emoji: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            msg = conn.execute("SELECT * FROM messages WHERE id = ? AND is_deleted = 0", (message_id,)).fetchone()
            if not msg:
                return None
            existing = conn.execute(
                "SELECT 1 FROM reactions WHERE message_id = ? AND user_id = ? AND emoji = ?",
                (message_id, user_id, emoji),
            ).fetchone()
            if existing:
                conn.execute(
                    "DELETE FROM reactions WHERE message_id = ? AND user_id = ? AND emoji = ?",
                    (message_id, user_id, emoji),
                )
            else:
                conn.execute(
                    "INSERT INTO reactions (message_id, user_id, emoji, created_at) VALUES (?, ?, ?, ?)",
                    (message_id, user_id, emoji, time.time()),
                )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            return self._hydrate_messages(conn, [row], user_id)[0]

    def toggle_pin(self, message_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            msg = conn.execute("SELECT * FROM messages WHERE id = ? AND is_deleted = 0", (message_id,)).fetchone()
            if not msg:
                return None
            new_val = 0 if msg["is_pinned"] else 1
            conn.execute("UPDATE messages SET is_pinned = ? WHERE id = ?", (new_val, message_id))
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            return self._hydrate_messages(conn, [row], user_id)[0]

    def toggle_save(self, message_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            msg = conn.execute("SELECT * FROM messages WHERE id = ? AND is_deleted = 0", (message_id,)).fetchone()
            if not msg:
                return None
            existing = conn.execute(
                "SELECT 1 FROM saved_items WHERE user_id = ? AND message_id = ?",
                (user_id, message_id),
            ).fetchone()
            if existing:
                conn.execute("DELETE FROM saved_items WHERE user_id = ? AND message_id = ?", (user_id, message_id))
            else:
                conn.execute(
                    "INSERT INTO saved_items (user_id, message_id, created_at) VALUES (?, ?, ?)",
                    (user_id, message_id, time.time()),
                )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            return self._hydrate_messages(conn, [row], user_id)[0]

    def mark_channel_read(self, channel_id: str, user_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE channel_members SET last_read_at = ? WHERE channel_id = ? AND user_id = ?",
                (time.time(), channel_id, user_id),
            )

    def create_channel(self, name: str, description: str, is_private: bool, created_by: str) -> dict[str, Any]:
        clean = "-".join(name.strip().lower().lstrip("#").split())
        if not clean:
            raise ValueError("Channel name cannot be empty")
        now = time.time()
        cid = f"c_{uuid.uuid4().hex[:8]}"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channels (id, name, description, topic, is_private, is_dm, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (cid, clean, description.strip(), description.strip(), 1 if is_private else 0, created_by, now),
            )
            if is_private:
                member_ids = [created_by]
            else:
                member_ids = [r["id"] for r in conn.execute("SELECT id FROM users")]
            conn.executemany(
                "INSERT INTO channel_members (channel_id, user_id, last_read_at) VALUES (?, ?, ?)",
                [(cid, uid, now) for uid in member_ids],
            )
            ch = dict(conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone())
            ch["unread_count"] = 0
            ch["member_ids"] = member_ids
            ch["last_read_at"] = now
            return ch

    def open_dm(self, current_user_id: str, target_user_id: str) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                """
                SELECT c.*
                FROM channels c
                JOIN channel_members m1 ON m1.channel_id = c.id AND m1.user_id = ?
                JOIN channel_members m2 ON m2.channel_id = c.id AND m2.user_id = ?
                WHERE c.is_dm = 1
                LIMIT 1
                """,
                (current_user_id, target_user_id),
            ).fetchone()
            if existing:
                ch = dict(existing)
                ch["unread_count"] = 0
                ch["member_ids"] = [current_user_id, target_user_id]
                ch["dm_user_id"] = target_user_id
                return ch

            now = time.time()
            cid = f"dm_{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO channels (id, name, description, topic, is_private, is_dm, created_by, created_at)
                VALUES (?, ?, 'Direct message', '', 1, 1, ?, ?)
                """,
                (cid, f"dm-{current_user_id}-{target_user_id}", current_user_id, now),
            )
            members = list({current_user_id, target_user_id})
            conn.executemany(
                "INSERT INTO channel_members (channel_id, user_id, last_read_at) VALUES (?, ?, ?)",
                [(cid, uid, now) for uid in members],
            )
            ch = dict(conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone())
            ch["unread_count"] = 0
            ch["member_ids"] = members
            ch["dm_user_id"] = target_user_id
            ch["last_read_at"] = now
            return ch

    def update_user_profile(
        self,
        user_id: str,
        presence: str | None = None,
        status_emoji: str | None = None,
        status_text: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not user:
                return None
            new_presence = presence if presence in {"online", "away", "dnd", "offline"} else user["presence"]
            new_emoji = status_emoji if status_emoji is not None else user["status_emoji"]
            new_text = status_text if status_text is not None else user["status_text"]
            conn.execute(
                "UPDATE users SET presence = ?, status_emoji = ?, status_text = ? WHERE id = ?",
                (new_presence, new_emoji, new_text, user_id),
            )
            return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())

    def get_saved_messages(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.* FROM messages m
                JOIN saved_items s ON s.message_id = m.id
                WHERE s.user_id = ? AND m.is_deleted = 0
                ORDER BY s.created_at DESC
                """,
                (user_id,),
            ).fetchall()
            return self._hydrate_messages(conn, rows, user_id)

    def get_all_threads(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT p.*
                FROM messages p
                JOIN messages r ON r.parent_id = p.id AND r.is_deleted = 0
                JOIN channel_members cm ON cm.channel_id = p.channel_id AND cm.user_id = ?
                WHERE p.is_deleted = 0
                ORDER BY p.updated_at DESC
                """,
                (user_id,),
            ).fetchall()
            return self._hydrate_messages(conn, rows, user_id)

    def search(self, query: str, user_id: str) -> dict[str, Any]:
        q = query.strip()
        if not q:
            return {"messages": [], "channels": [], "users": []}
        like = f"%{q}%"
        with self._lock, self._connect() as conn:
            msg_rows = conn.execute(
                """
                SELECT m.* FROM messages m
                JOIN channel_members cm ON cm.channel_id = m.channel_id AND cm.user_id = ?
                WHERE m.is_deleted = 0 AND m.content LIKE ?
                ORDER BY m.created_at DESC
                LIMIT 25
                """,
                (user_id, like),
            ).fetchall()
            messages = self._hydrate_messages(conn, msg_rows, user_id)

            channels = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT c.* FROM channels c
                    JOIN channel_members cm ON cm.channel_id = c.id AND cm.user_id = ?
                    WHERE c.is_dm = 0 AND (c.name LIKE ? OR c.description LIKE ?)
                    ORDER BY c.name ASC
                    """,
                    (user_id, like, like),
                )
            ]
            users = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM users
                    WHERE display_name LIKE ? OR username LIKE ? OR title LIKE ?
                    ORDER BY display_name ASC
                    """,
                    (like, like, like),
                )
            ]
            return {"messages": messages, "channels": channels, "users": users}
