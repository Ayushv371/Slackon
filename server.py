"""Slackon HTTP + Server-Sent Events (SSE) backend."""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import Database

STATIC_DIR = Path(__file__).resolve().parent / "static"


class EventBroker:
    """In-memory pub/sub broker for Server-Sent Events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=100)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        frame = f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"
        with self._lock:
            stale: list[queue.Queue[str]] = []
            for q in self._clients:
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    stale.append(q)
            for q in stale:
                self._clients.remove(q)


def _bot_reply_text(prompt: str) -> str:
    lower = prompt.lower()
    if "help" in lower:
        return (
            "Here's what I can do in **Slackon**:\n"
            "- Reply when you mention `@slackonbot` or DM me\n"
            "- Summarize workspace status with `@slackonbot status`\n"
            "- Echo quick test threads when you mention `thread`"
        )
    if "status" in lower:
        return "All **Slackon** systems are operational ✅ — SQLite persistence, SSE real-time sync, and search are running smoothly."
    if "ping" in lower:
        return "Pong! 🏓 Real-time SSE latency is looking crisp."
    return f"Got it! I saw your message: _{prompt.strip()[:120]}_. Let me know if you need anything else!"


class SlackonHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Slackon API and static assets."""

    protocol_version = "HTTP/1.1"
    db: Database
    broker: EventBroker

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output concise
        pass

    def _current_user_id(self, query: dict[str, list[str]]) -> str:
        header_uid = self.headers.get("X-User-Id")
        if header_uid:
            return header_uid.strip()
        if "user_id" in query and query["user_id"]:
            return query["user_id"][0]
        return "u_you"

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        mime, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def _maybe_trigger_bot(self, channel_id: str, msg: dict[str, Any]) -> None:
        if msg["user_id"] == "u_bot":
            return
        content = msg["content"]
        is_bot_dm = channel_id == "dm_you_bot" or channel_id.startswith("dm_") and "u_bot" in channel_id
        # Check if channel is a DM with u_bot
        if not is_bot_dm:
            boot = self.db.get_bootstrap(msg["user_id"])
            ch = next((c for c in boot["channels"] if c["id"] == channel_id), None)
            if ch and ch.get("is_dm") and ch.get("dm_user_id") == "u_bot":
                is_bot_dm = True

        if "@slackonbot" in content.lower() or is_bot_dm:
            parent_id = msg.get("parent_id") or (msg["id"] if "@slackonbot" in content.lower() and not is_bot_dm else None)

            def _respond() -> None:
                time.sleep(0.55)
                reply = self.db.create_message(channel_id, "u_bot", _bot_reply_text(content), parent_id=parent_id)
                self.broker.publish("message_created", {"message": reply})

            threading.Thread(target=_respond, daemon=True).start()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        uid = self._current_user_id(query)

        if path == "/api/events":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = self.broker.subscribe()
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        frame = q.get(timeout=20)
                        self.wfile.write(frame.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                self.broker.unsubscribe(q)
            return

        if path == "/api/bootstrap":
            self._send_json(HTTPStatus.OK, self.db.get_bootstrap(uid))
            return

        if path == "/api/saved":
            self._send_json(HTTPStatus.OK, {"messages": self.db.get_saved_messages(uid)})
            return

        if path == "/api/threads":
            self._send_json(HTTPStatus.OK, {"threads": self.db.get_all_threads(uid)})
            return

        if path == "/api/search":
            q_str = query.get("q", [""])[0]
            self._send_json(HTTPStatus.OK, self.db.search(q_str, uid))
            return

        if path.startswith("/api/channels/") and path.endswith("/messages"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                channel_id = parts[2]
                self.db.mark_channel_read(channel_id, uid)
                msgs = self.db.get_channel_messages(channel_id, uid)
                self._send_json(HTTPStatus.OK, {"messages": msgs})
                return

        if path.startswith("/api/messages/") and path.endswith("/thread"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                msg_id = parts[2]
                thread = self.db.get_thread(msg_id, uid)
                if not thread:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Thread not found"})
                    return
                self._send_json(HTTPStatus.OK, thread)
                return

        if path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})
            return

        self._serve_static("index.html" if path == "/" else path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        uid = self._current_user_id(query)

        try:
            body = self._read_json()
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        if path.startswith("/api/channels/") and path.endswith("/messages"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                channel_id = parts[2]
                content = str(body.get("content", "")).strip()
                if not content:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Message content is required"})
                    return
                parent_id = body.get("parent_id")
                msg = self.db.create_message(channel_id, uid, content, parent_id=parent_id)
                self.broker.publish("message_created", {"message": msg})
                self._maybe_trigger_bot(channel_id, msg)
                self._send_json(HTTPStatus.CREATED, {"message": msg})
                return

        if path.startswith("/api/channels/") and path.endswith("/read"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                self.db.mark_channel_read(parts[2], uid)
                self._send_json(HTTPStatus.OK, {"ok": True})
                return

        if path == "/api/channels":
            try:
                ch = self.db.create_channel(
                    name=str(body.get("name", "")),
                    description=str(body.get("description", "")),
                    is_private=bool(body.get("is_private", False)),
                    created_by=uid,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self.broker.publish("channel_created", {"channel": ch})
            self._send_json(HTTPStatus.CREATED, {"channel": ch})
            return

        if path == "/api/dms":
            target_uid = str(body.get("user_id", "")).strip()
            if not target_uid:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "user_id is required"})
                return
            ch = self.db.open_dm(uid, target_uid)
            self.broker.publish("channel_created", {"channel": ch})
            self._send_json(HTTPStatus.OK, {"channel": ch})
            return

        if path.startswith("/api/messages/") and path.endswith("/reactions"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                emoji = str(body.get("emoji", "")).strip()
                if not emoji:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "emoji is required"})
                    return
                msg = self.db.toggle_reaction(parts[2], uid, emoji)
                if not msg:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Message not found"})
                    return
                self.broker.publish("message_updated", {"message": msg})
                self._send_json(HTTPStatus.OK, {"message": msg})
                return

        if path.startswith("/api/messages/") and path.endswith("/pin"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                msg = self.db.toggle_pin(parts[2], uid)
                if not msg:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Message not found"})
                    return
                self.broker.publish("message_updated", {"message": msg})
                self._send_json(HTTPStatus.OK, {"message": msg})
                return

        if path.startswith("/api/messages/") and path.endswith("/save"):
            parts = path.strip("/").split("/")
            if len(parts) == 4:
                msg = self.db.toggle_save(parts[2], uid)
                if not msg:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Message not found"})
                    return
                self._send_json(HTTPStatus.OK, {"message": msg})
                return

        if path == "/api/typing":
            channel_id = str(body.get("channel_id", ""))
            if channel_id:
                self.broker.publish("typing", {"channel_id": channel_id, "user_id": uid})
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        uid = self._current_user_id(query)

        try:
            body = self._read_json()
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        if path.startswith("/api/messages/"):
            parts = path.strip("/").split("/")
            if len(parts) == 3:
                content = str(body.get("content", "")).strip()
                if not content:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Content cannot be empty"})
                    return
                msg = self.db.update_message(parts[2], uid, content)
                if not msg:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cannot edit this message"})
                    return
                self.broker.publish("message_updated", {"message": msg})
                self._send_json(HTTPStatus.OK, {"message": msg})
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        uid = self._current_user_id(query)

        try:
            body = self._read_json()
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        if path == "/api/users/me":
            user = self.db.update_user_profile(
                uid,
                presence=body.get("presence"),
                status_emoji=body.get("status_emoji"),
                status_text=body.get("status_text"),
            )
            if not user:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "User not found"})
                return
            self.broker.publish("user_updated", {"user": user})
            self._send_json(HTTPStatus.OK, {"user": user})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        uid = self._current_user_id(query)

        if path.startswith("/api/messages/"):
            parts = path.strip("/").split("/")
            if len(parts) == 3:
                deleted = self.db.delete_message(parts[2], uid)
                if not deleted:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cannot delete this message"})
                    return
                self.broker.publish("message_deleted", deleted)
                self._send_json(HTTPStatus.OK, deleted)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})


def create_server(host: str = "127.0.0.1", port: int = 8765, db_path: Path | str | None = None) -> ThreadingHTTPServer:
    db = Database(db_path) if db_path else Database()
    broker = EventBroker()

    class BoundHandler(SlackonHandler):
        pass

    BoundHandler.db = db
    BoundHandler.broker = broker
    return ThreadingHTTPServer((host, port), BoundHandler)


def main() -> None:
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    server = create_server(host, port)
    print(f"Slackon server running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Slackon...")
        server.shutdown()


if __name__ == "__main__":
    main()
