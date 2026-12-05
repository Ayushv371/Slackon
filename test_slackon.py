"""Automated integration tests for Slackon backend and database."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from server import create_server


class SlackonIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_slackon.db"
        self.server = create_server("127.0.0.1", 0, db_path=db_path)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._tmpdir.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None, user_id: str = "u_you") -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            method=method,
            headers={
                "Content-Type": "application/json",
                "X-User-Id": user_id,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_bootstrap_and_static(self) -> None:
        with urllib.request.urlopen(f"{self.base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("Slackon", html)

        status, boot = self._req("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(boot["workspace"]["name"], "Slackon HQ")
        self.assertEqual(boot["current_user"]["id"], "u_you")
        self.assertGreaterEqual(len(boot["channels"]), 6)

    def test_message_lifecycle_threads_reactions_pins(self) -> None:
        # Send message
        status, created = self._req("POST", "/api/channels/c_general/messages", {"content": "Hello Slackon!"})
        self.assertEqual(status, 201)
        msg_id = created["message"]["id"]

        # Edit message
        status, edited = self._req("PATCH", f"/api/messages/{msg_id}", {"content": "Hello Slackon! (updated)"})
        self.assertEqual(status, 200)
        self.assertEqual(edited["message"]["is_edited"], 1)

        # Toggle reaction
        status, reacted = self._req("POST", f"/api/messages/{msg_id}/reactions", {"emoji": "🚀"})
        self.assertEqual(status, 200)
        self.assertEqual(reacted["message"]["reactions"][0]["emoji"], "🚀")

        # Toggle pin and save
        status, pinned = self._req("POST", f"/api/messages/{msg_id}/pin", {})
        self.assertEqual(status, 200)
        self.assertEqual(pinned["message"]["is_pinned"], 1)

        status, saved = self._req("POST", f"/api/messages/{msg_id}/save", {})
        self.assertEqual(status, 200)
        self.assertTrue(saved["message"]["is_saved"])

        # Reply in thread
        status, reply = self._req(
            "POST",
            "/api/channels/c_general/messages",
            {"content": "Thread reply", "parent_id": msg_id},
            user_id="u_maya",
        )
        self.assertEqual(status, 201)

        status, thread = self._req("GET", f"/api/messages/{msg_id}/thread")
        self.assertEqual(status, 200)
        self.assertEqual(len(thread["replies"]), 1)

        # Search
        status, search = self._req("GET", "/api/search?q=updated")
        self.assertEqual(status, 200)
        self.assertTrue(any(m["id"] == msg_id for m in search["messages"]))

        # Other user cannot delete your message
        status, _ = self._req("DELETE", f"/api/messages/{msg_id}", user_id="u_maya")
        self.assertEqual(status, 403)

        # Owner can delete
        status, _ = self._req("DELETE", f"/api/messages/{msg_id}", user_id="u_you")
        self.assertEqual(status, 200)

    def test_create_channel_and_dm(self) -> None:
        status, ch_res = self._req(
            "POST",
            "/api/channels",
            {"name": "Product Launch", "description": "Launch sync", "is_private": False},
        )
        self.assertEqual(status, 201)
        self.assertEqual(ch_res["channel"]["name"], "product-launch")

        status, dm_res = self._req("POST", "/api/dms", {"user_id": "u_liam"})
        self.assertEqual(status, 200)
        self.assertEqual(dm_res["channel"]["is_dm"], 1)
        self.assertEqual(dm_res["channel"]["dm_user_id"], "u_liam")


if __name__ == "__main__":
    unittest.main()
