# Slackon

A full-stack, real-time **Slack clone** built with Python 3.12 (standard library + SQLite + Server-Sent Events) and vanilla HTML, CSS, and JavaScript — with **zero external dependencies**.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Database](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![Realtime](https://img.shields.io/badge/Realtime-SSE-2BAC76)
![Dependencies](https://img.shields.io/badge/Dependencies-Zero-4A154B)

---

## ✨ Features

- **Workspace, Channels & Direct Messages**
  - Pre-seeded **Slackon HQ** workspace with public channels (`#general`, `#engineering`, `#design`, `#announcements`, `#random`), a private channel (`#leadership`), and 1-on-1 DMs.
  - Create new public or private channels and start new DMs from the sidebar.
  - Unread message badges and back/forward navigation history.
- **Real-Time Sync (Server-Sent Events)**
  - Live updates across open browser tabs via `/api/events` for new messages, edits, deletions, reactions, pins, channel creation, presence updates, and typing indicators.
- **Threaded Conversations**
  - Slide-out right-hand thread drawer for nested replies with live reply counts.
- **Rich Messaging & Interactions**
  - Markdown-lite rendering: `**bold**`, `_italic_`, `` `inline code` ``, fenced ` ```code blocks``` `, `@mentions`, and `#channel` references.
  - Formatting toolbar and `@mention` autocomplete popup.
  - Emoji reactions with quick picker, message editing/deletion, channel pins drawer, and **Later** (saved/bookmarked messages).
- **Global Search & Themes**
  - Instant search modal (`Ctrl+K` / `Cmd+K`) across messages, channels, and teammates.
  - Classic Slack Aubergine Light theme and Dark theme toggle (persisted in `localStorage`).
- **Built-in Bot & Multi-User Testing**
  - Mention `@slackonbot` in any channel (or DM **SlackonBot** directly) for automated replies (`help`, `status`, `ping`, or general responses).
  - Switch active user personas from the top-right user pill or profile modal to test multi-user real-time chat locally.

---

## 🗂️ Project Structure

```text
.
├── db.py               # Thread-safe SQLite schema, queries, and initial seed data
├── server.py           # ThreadingHTTPServer, REST API, SSE EventBroker, and SlackonBot
├── test_slackon.py     # Automated HTTP & database integration tests
├── README.md
└── static/
    ├── index.html      # 4-region Slack-style layout & modals
    ├── styles.css      # Light/Dark themes, aubergine sidebar, message & thread styling
    └── app.js          # Client state, rich text renderer, SSE listener, and UI handlers
```

---

## 🚀 Quick Start

### Prerequisites
- **Python 3.12+** (no `pip install` or Node.js required)

### Run Locally
1. Clone the repository:
   ```bash
   git clone https://github.com/<your-username>/slackon.git
   cd slackon
   ```
2. Start the server:
   ```bash
   python server.py
   ```
3. Open your browser and visit:
   ```text
   http://127.0.0.1:8765
   ```

> **Tip:** Open `http://127.0.0.1:8765` in two browser tabs, switch persona in one of them (top-right user pill), and watch messages, reactions, and typing indicators sync in real time.

---

## 🧪 Running Tests

Run the automated integration test suite:

```bash
python -m unittest -v test_slackon.py
```

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Enter` | Send message / thread reply |
| `Shift + Enter` | Insert newline in composer |
| `Ctrl + K` / `Cmd + K` | Open global search |
| `Esc` | Close open modals or emoji picker |

---

## 🔌 REST & SSE API Overview

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/bootstrap` | Fetch workspace, users, channels, and saved item IDs |
| `GET` | `/api/events` | Server-Sent Events stream for real-time updates |
| `GET` | `/api/channels/<id>/messages` | Fetch messages for a channel or DM |
| `POST` | `/api/channels/<id>/messages` | Send a message (or thread reply with `parent_id`) |
| `PATCH` | `/api/messages/<id>` | Edit your own message |
| `DELETE` | `/api/messages/<id>` | Delete your own message |
| `POST` | `/api/messages/<id>/reactions` | Toggle an emoji reaction |
| `POST` | `/api/messages/<id>/pin` | Pin or unpin a message |
| `POST` | `/api/messages/<id>/save` | Save or unsave a message for Later |
| `GET` | `/api/messages/<id>/thread` | Fetch a parent message and its thread replies |
| `POST` | `/api/channels` | Create a public or private channel |
| `POST` | `/api/dms` | Open or create a direct message |
| `PUT` | `/api/users/me` | Update current user presence and status |
| `GET` | `/api/search?q=<query>` | Search messages, channels, and users |
| `GET` | `/api/threads` | List active threads |
| `GET` | `/api/saved` | List saved messages |

---

## 📄 License

This project is open source and available under the [MIT License](LICENSE).
