(() => {
  "use strict";

  const QUICK_EMOJIS = [
    "👍", "❤️", "🎉", "🚀", "👀", "🔥",
    "😂", "✅", "🙌", "👏", "🤔", "⚡",
    "💡", "☕", "🐛", "✨", "💯", "📌"
  ];

  const state = {
    userId: localStorage.getItem("slackon_user_id") || "u_you",
    theme: localStorage.getItem("slackon_theme") || "light",
    workspace: null,
    currentUser: null,
    usersById: {},
    users: [],
    channels: [],
    savedIds: new Set(),
    activeView: "channel", // "channel" | "threads" | "saved"
    activeChannelId: "c_general",
    messages: [],
    activeThreadId: null,
    threadData: null,
    editingMessageId: null,
    history: [],
    historyIndex: -1,
    channelsCollapsed: false,
    dmsCollapsed: false,
    typingUsers: {},
    eventSource: null,
  };

  // ---------- Helpers ----------
  const $ = (id) => document.getElementById(id);

  function initials(name) {
    return (name || "?")
      .split(/\s+/)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() || "")
      .join("");
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatTime(ts) {
    const d = new Date(ts * 1000);
    return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  function formatDateLabel(ts) {
    const d = new Date(ts * 1000);
    const today = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    if (d.toDateString() === today.toDateString()) return "Today";
    if (d.toDateString() === yesterday.toDateString()) return "Yesterday";
    return d.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
  }

  function renderRichText(raw) {
    // Extract fenced code blocks first
    const blocks = [];
    let text = String(raw).replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_, _lang, code) => {
      const idx = blocks.length;
      blocks.push(`<pre><code>${escapeHtml(code.trimEnd())}</code></pre>`);
      return `@@CODEBLOCK_${idx}@@`;
    });

    text = escapeHtml(text);
    // Inline code
    text = text.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    // Bold **text**
    text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    // Italic _text_ or *text*
    text = text.replace(/(^|[\s(])_([^_]+)_/g, "$1<em>$2</em>");
    text = text.replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    // Mentions @username
    text = text.replace(/@([a-zA-Z0-9_-]+)/g, '<span class="mention-chip">@$1</span>');
    // Channel refs #channel
    text = text.replace(/(^|\s)#([a-z0-9-]+)/g, '$1<span class="mention-chip">#$2</span>');
    // Newlines
    text = text.replace(/\n/g, "<br>");
    // Restore code blocks
    text = text.replace(/@@CODEBLOCK_(\d+)@@/g, (_, idx) => blocks[Number(idx)] || "");
    return text;
  }

  async function api(path, options = {}) {
    const headers = {
      "Content-Type": "application/json",
      "X-User-Id": state.userId,
      ...(options.headers || {}),
    };
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // ---------- Theme ----------
  function applyTheme(theme) {
    state.theme = theme;
    localStorage.setItem("slackon_theme", theme);
    document.body.classList.toggle("theme-dark", theme === "dark");
    document.body.classList.toggle("theme-light", theme !== "dark");
    $("theme-icon").textContent = theme === "dark" ? "☀️" : "🌙";
  }

  // ---------- Bootstrap & Navigation ----------
  async function loadBootstrap() {
    const data = await api("/api/bootstrap");
    state.workspace = data.workspace;
    state.currentUser = data.current_user;
    state.users = data.users;
    state.usersById = Object.fromEntries(data.users.map((u) => [u.id, u]));
    state.channels = data.channels;
    state.savedIds = new Set(data.saved_message_ids || []);
    renderChrome();
    renderSidebar();
  }

  function renderChrome() {
    const u = state.currentUser;
    if (!u) return;
    $("top-user-avatar").textContent = initials(u.display_name);
    $("top-user-avatar").style.background = u.avatar_color;
    $("top-user-name").textContent = u.display_name;
    $("rail-avatar").textContent = initials(u.display_name);
    $("rail-avatar").style.background = u.avatar_color;
    $("rail-presence").className = `presence-dot ${u.presence || "online"}`;
    const savedBadge = $("saved-count-badge");
    savedBadge.textContent = String(state.savedIds.size);
    savedBadge.classList.toggle("hidden", state.savedIds.size === 0);
  }

  function getChannelDisplay(ch) {
    if (!ch) return { label: "channel", icon: "#" };
    if (ch.is_dm) {
      const other = state.usersById[ch.dm_user_id] || state.currentUser;
      return { label: other ? other.display_name : "Direct Message", icon: "", dmUser: other };
    }
    return { label: ch.name, icon: ch.is_private ? "🔒" : "#" };
  }

  function renderSidebar() {
    const channelsEl = $("channels-list");
    const dmsEl = $("dms-list");
    channelsEl.classList.toggle("hidden", state.channelsCollapsed);
    dmsEl.classList.toggle("hidden", state.dmsCollapsed);

    const publicPrivate = state.channels.filter((c) => !c.is_dm);
    const dms = state.channels.filter((c) => c.is_dm);

    channelsEl.innerHTML = publicPrivate
      .map((ch) => {
        const active = state.activeView === "channel" && state.activeChannelId === ch.id;
        const unread = ch.unread_count > 0 && !active;
        const icon = ch.is_private ? "🔒" : "#";
        return `
          <button class="sidebar-item ${active ? "active" : ""} ${unread ? "unread" : ""}" data-channel-id="${ch.id}">
            <span class="item-icon">${icon}</span>
            <span class="item-label">${escapeHtml(ch.name)}</span>
            ${unread ? `<span class="badge">${ch.unread_count}</span>` : ""}
          </button>
        `;
      })
      .join("");

    dmsEl.innerHTML = dms
      .map((ch) => {
        const active = state.activeView === "channel" && state.activeChannelId === ch.id;
        const unread = ch.unread_count > 0 && !active;
        const other = state.usersById[ch.dm_user_id] || state.currentUser;
        const pres = other?.presence || "online";
        return `
          <button class="sidebar-item ${active ? "active" : ""} ${unread ? "unread" : ""}" data-channel-id="${ch.id}">
            <span class="dm-avatar-wrap">
              <span class="dm-mini-avatar" style="background:${other?.avatar_color || "#1164a3"}">${initials(other?.display_name)}</span>
              <span class="dm-presence-dot ${pres}"></span>
            </span>
            <span class="item-label">${escapeHtml(other?.display_name || ch.name)}</span>
            ${unread ? `<span class="badge">${ch.unread_count}</span>` : ""}
          </button>
        `;
      })
      .join("");

    document.querySelectorAll(".sidebar-item[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === state.activeView);
    });
  }

  async function selectChannel(channelId, pushHistory = true) {
    state.activeView = "channel";
    state.activeChannelId = channelId;
    if (pushHistory) {
      state.history = state.history.slice(0, state.historyIndex + 1);
      state.history.push({ view: "channel", channelId });
      state.historyIndex = state.history.length - 1;
    }

    const ch = state.channels.find((c) => c.id === channelId);
    if (ch) ch.unread_count = 0;

    renderSidebar();
    $("composer-wrapper").classList.remove("hidden");
    $("pinned-panel").classList.add("hidden");

    const data = await api(`/api/channels/${channelId}/messages`);
    state.messages = data.messages;
    renderChannelHeader();
    renderMessages();
    scrollToBottom();
    updateComposerPlaceholder();
  }

  async function selectSpecialView(view) {
    state.activeView = view;
    renderSidebar();
    $("composer-wrapper").classList.add("hidden");
    $("pinned-panel").classList.add("hidden");

    if (view === "saved") {
      $("channel-title").textContent = "🔖 Later (Saved items)";
      $("channel-topic").textContent = "Messages you bookmarked for follow-up";
      $("pinned-count").textContent = "0";
      $("member-count").textContent = "1";
      $("header-avatar-stack").innerHTML = "";
      const data = await api("/api/saved");
      state.messages = data.messages;
      renderMessages({ emptyText: "No saved items yet. Hover any message and click 🔖 to save it for later." });
    } else if (view === "threads") {
      $("channel-title").textContent = "💬 Threads";
      $("channel-topic").textContent = "Active conversations across your channels";
      $("pinned-count").textContent = "0";
      $("member-count").textContent = String(state.users.length);
      $("header-avatar-stack").innerHTML = "";
      const data = await api("/api/threads");
      state.messages = data.threads;
      renderMessages({ emptyText: "No active threads yet. Hover any message and click 💬 to start a thread." });
    }
  }

  function renderChannelHeader() {
    const ch = state.channels.find((c) => c.id === state.activeChannelId);
    if (!ch) return;
    const disp = getChannelDisplay(ch);
    if (ch.is_dm) {
      const other = disp.dmUser;
      const status = other?.status_text ? `${other.status_emoji || ""} ${other.status_text}`.trim() : other?.title || "Direct message";
      $("channel-title").textContent = disp.label;
      $("channel-topic").textContent = status;
    } else {
      $("channel-title").textContent = `${disp.icon} ${disp.label}`;
      $("channel-topic").textContent = ch.topic || ch.description || "";
    }

    const pinned = state.messages.filter((m) => m.is_pinned);
    $("pinned-count").textContent = String(pinned.length);
    const members = (ch.member_ids || []).map((id) => state.usersById[id]).filter(Boolean);
    $("member-count").textContent = String(members.length);
    $("header-avatar-stack").innerHTML = members
      .slice(0, 3)
      .map((m) => `<span class="stack-dot" style="background:${m.avatar_color}">${initials(m.display_name)}</span>`)
      .join("");
  }

  function updateComposerPlaceholder() {
    const ch = state.channels.find((c) => c.id === state.activeChannelId);
    if (!ch) return;
    const disp = getChannelDisplay(ch);
    $("main-composer-input").placeholder = ch.is_dm ? `Message ${disp.label}` : `Message ${disp.icon}${disp.label}`;
  }

  // ---------- Message Rendering ----------
  function buildMessageRow(msg, isCompact, inThread = false) {
    const author = state.usersById[msg.user_id] || { display_name: "Unknown", avatar_color: "#666", is_bot: 0 };
    const isMine = msg.user_id === state.userId;

    const reactionsHtml = (msg.reactions || []).length
      ? `<div class="msg-reactions">
          ${msg.reactions
            .map((r) => {
              const active = r.user_ids.includes(state.userId);
              return `<button class="reaction-pill ${active ? "active" : ""}" data-action="react" data-msg-id="${msg.id}" data-emoji="${escapeHtml(r.emoji)}">
                <span>${r.emoji}</span><span>${r.count}</span>
              </button>`;
            })
            .join("")}
        </div>`
      : "";

    const threadHtml =
      !inThread && msg.reply_count > 0
        ? `<button class="thread-reply-pill" data-action="thread" data-msg-id="${msg.id}">
            <span>💬 ${msg.reply_count} ${msg.reply_count === 1 ? "reply" : "replies"}</span>
            <span style="font-weight:400;color:var(--text-muted)">Last reply ${formatTime(msg.last_reply_at || msg.created_at)}</span>
          </button>`
        : "";

    const isEditing = state.editingMessageId === msg.id;
    const contentHtml = isEditing
      ? `<div class="inline-edit-wrap">
          <textarea class="inline-edit-input" id="edit-input-${msg.id}" rows="2">${escapeHtml(msg.content)}</textarea>
          <div class="inline-edit-actions">
            <button class="btn-secondary" data-action="cancel-edit">Cancel</button>
            <button class="btn-primary" data-action="save-edit" data-msg-id="${msg.id}">Save Changes</button>
          </div>
        </div>`
      : `<div class="msg-content">${renderRichText(msg.content)}</div>`;

    const avatarCol = isCompact
      ? `<div class="msg-avatar-col"><span class="compact-time">${formatTime(msg.created_at)}</span></div>`
      : `<div class="msg-avatar-col"><div class="msg-avatar" style="background:${author.avatar_color}">${initials(author.display_name)}</div></div>`;

    const headerHtml = isCompact
      ? ""
      : `<div class="msg-header">
          <span class="msg-author">${escapeHtml(author.display_name)}</span>
          ${author.is_bot ? '<span class="bot-tag">APP</span>' : ""}
          <span class="msg-time">${formatTime(msg.created_at)}</span>
          ${msg.is_edited ? '<span class="msg-edited">(edited)</span>' : ""}
          ${msg.is_pinned ? '<span class="msg-pin-badge">📌 Pinned</span>' : ""}
        </div>`;

    return `
      <div class="message-row ${isCompact ? "compact" : ""} ${msg.is_pinned ? "pinned-highlight" : ""}" data-msg-id="${msg.id}">
        ${avatarCol}
        <div class="msg-body-col">
          ${headerHtml}
          ${contentHtml}
          ${reactionsHtml}
          ${threadHtml}
        </div>
        <div class="msg-hover-actions">
          <button class="hover-action-btn" data-action="emoji-picker" data-msg-id="${msg.id}" title="Add reaction">😊</button>
          ${!inThread ? `<button class="hover-action-btn" data-action="thread" data-msg-id="${msg.id}" title="Reply in thread">💬</button>` : ""}
          <button class="hover-action-btn" data-action="save" data-msg-id="${msg.id}" title="${msg.is_saved ? "Remove from Later" : "Save for later"}">${msg.is_saved ? "🔖" : "📑"}</button>
          <button class="hover-action-btn" data-action="pin" data-msg-id="${msg.id}" title="${msg.is_pinned ? "Unpin" : "Pin to channel"}">📌</button>
          ${isMine ? `<button class="hover-action-btn" data-action="edit" data-msg-id="${msg.id}" title="Edit">✏️</button>` : ""}
          ${isMine ? `<button class="hover-action-btn" data-action="delete" data-msg-id="${msg.id}" title="Delete">🗑️</button>` : ""}
        </div>
      </div>
    `;
  }

  function renderMessages(opts = {}) {
    const container = $("messages-list");
    const ch = state.channels.find((c) => c.id === state.activeChannelId);

    let html = "";
    if (state.activeView === "channel" && ch) {
      const disp = getChannelDisplay(ch);
      html += `
        <div class="channel-welcome">
          <h2>${ch.is_dm ? disp.label : `${disp.icon} ${disp.label}`}</h2>
          <p>${escapeHtml(ch.description || (ch.is_dm ? "This is the very beginning of your direct message history." : "Welcome to the start of this channel."))}</p>
        </div>
      `;
    }

    if (state.messages.length === 0) {
      html += `<div class="search-empty-hint">${escapeHtml(opts.emptyText || "No messages yet. Say hello!")}</div>`;
      container.innerHTML = html;
      return;
    }

    let lastDate = "";
    let prevMsg = null;

    for (const msg of state.messages) {
      const dateLabel = formatDateLabel(msg.created_at);
      if (dateLabel !== lastDate) {
        html += `<div class="date-divider"><span>${dateLabel}</span></div>`;
        lastDate = dateLabel;
        prevMsg = null;
      }
      const isCompact =
        prevMsg &&
        prevMsg.user_id === msg.user_id &&
        msg.created_at - prevMsg.created_at < 300 &&
        !msg.is_pinned;

      html += buildMessageRow(msg, Boolean(isCompact), false);
      prevMsg = msg;
    }
    container.innerHTML = html;
  }

  function scrollToBottom() {
    const el = $("messages-container");
    el.scrollTop = el.scrollHeight;
  }

  // ---------- Thread Drawer ----------
  async function openThread(parentId) {
    state.activeThreadId = parentId;
    $("thread-drawer").classList.remove("hidden");
    const data = await api(`/api/messages/${parentId}/thread`);
    state.threadData = data;
    renderThread();
  }

  function closeThread() {
    state.activeThreadId = null;
    state.threadData = null;
    $("thread-drawer").classList.add("hidden");
  }

  function renderThread() {
    if (!state.threadData) return;
    const { parent, replies } = state.threadData;
    const ch = state.channels.find((c) => c.id === parent.channel_id);
    const disp = getChannelDisplay(ch);
    $("thread-channel-subtitle").textContent = ch ? (ch.is_dm ? disp.label : `#${disp.label}`) : "";

    let html = buildMessageRow(parent, false, true);
    html += `<div class="thread-divider"><span>${replies.length} ${replies.length === 1 ? "reply" : "replies"}</span></div>`;
    for (const rep of replies) {
      html += buildMessageRow(rep, false, true);
    }
    $("thread-messages").innerHTML = html;
  }

  // ---------- Pinned Drawer ----------
  function renderPinnedPanel() {
    const panel = $("pinned-panel");
    const pinned = state.messages.filter((m) => m.is_pinned);
    if (pinned.length === 0) {
      $("pinned-list").innerHTML = `<div style="color:var(--text-muted);font-size:13px">No pinned messages in this channel.</div>`;
    } else {
      $("pinned-list").innerHTML = pinned
        .map((m) => {
          const u = state.usersById[m.user_id];
          return `<div class="pinned-item"><strong>${escapeHtml(u?.display_name || "User")}</strong> <span style="color:var(--text-muted);font-size:12px">${formatTime(m.created_at)}</span><div>${renderRichText(m.content)}</div></div>`;
        })
        .join("");
    }
    panel.classList.toggle("hidden");
  }

  // ---------- Sending & Message Actions ----------
  async function sendMainMessage() {
    const input = $("main-composer-input");
    const content = input.value.trim();
    if (!content || state.activeView !== "channel") return;
    input.value = "";
    autoResize(input);
    $("btn-send-message").disabled = true;
    await api(`/api/channels/${state.activeChannelId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  }

  async function sendThreadReply() {
    const input = $("thread-composer-input");
    const content = input.value.trim();
    if (!content || !state.activeThreadId || !state.threadData) return;
    input.value = "";
    $("btn-send-thread").disabled = true;
    await api(`/api/channels/${state.threadData.parent.channel_id}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, parent_id: state.activeThreadId }),
    });
  }

  async function handleMessageAction(action, msgId, targetEl) {
    if (action === "react") {
      const emoji = targetEl.dataset.emoji;
      await api(`/api/messages/${msgId}/reactions`, { method: "POST", body: JSON.stringify({ emoji }) });
    } else if (action === "emoji-picker") {
      openEmojiPopover(targetEl, async (emoji) => {
        await api(`/api/messages/${msgId}/reactions`, { method: "POST", body: JSON.stringify({ emoji }) });
      });
    } else if (action === "thread") {
      await openThread(msgId);
    } else if (action === "pin") {
      await api(`/api/messages/${msgId}/pin`, { method: "POST", body: "{}" });
    } else if (action === "save") {
      const res = await api(`/api/messages/${msgId}/save`, { method: "POST", body: "{}" });
      if (res.message.is_saved) state.savedIds.add(msgId);
      else state.savedIds.delete(msgId);
      const idx = state.messages.findIndex((m) => m.id === msgId);
      if (idx !== -1) state.messages[idx] = res.message;
      renderChrome();
      if (state.activeView === "saved") await selectSpecialView("saved");
      else renderMessages();
    } else if (action === "edit") {
      state.editingMessageId = msgId;
      renderMessages();
      const inp = $(`edit-input-${msgId}`);
      if (inp) inp.focus();
    } else if (action === "cancel-edit") {
      state.editingMessageId = null;
      renderMessages();
    } else if (action === "save-edit") {
      const inp = $(`edit-input-${msgId}`);
      const content = inp?.value.trim();
      if (!content) return;
      state.editingMessageId = null;
      await api(`/api/messages/${msgId}`, { method: "PATCH", body: JSON.stringify({ content }) });
    } else if (action === "delete") {
      await api(`/api/messages/${msgId}`, { method: "DELETE" });
    }
  }

  // ---------- Emoji Popover ----------
  let emojiCallback = null;
  function openEmojiPopover(anchorEl, onSelect) {
    const pop = $("emoji-popover");
    emojiCallback = onSelect;
    pop.innerHTML = QUICK_EMOJIS.map((e) => `<button class="emoji-choice" data-emoji="${e}">${e}</button>`).join("");
    const rect = anchorEl.getBoundingClientRect();
    pop.style.left = `${Math.min(window.innerWidth - 230, Math.max(12, rect.left - 90))}px`;
    pop.style.top = `${Math.max(48, rect.top - 125)}px`;
    pop.classList.remove("hidden");
  }

  function closeEmojiPopover() {
    $("emoji-popover").classList.add("hidden");
    emojiCallback = null;
  }

  // ---------- Formatting & Mentions ----------
  function autoResize(el) {
    el.style.height = "auto";
    el.style.height = `${Math.min(180, el.scrollHeight)}px`;
  }

  function applyFormat(fmt) {
    const input = $("main-composer-input");
    const start = input.selectionStart;
    const end = input.selectionEnd;
    const sel = input.value.slice(start, end) || "text";
    let wrapped = sel;
    if (fmt === "bold") wrapped = `**${sel}**`;
    else if (fmt === "italic") wrapped = `_${sel}_`;
    else if (fmt === "code") wrapped = `\`${sel}\``;
    else if (fmt === "codeblock") wrapped = `\n\`\`\`\n${sel}\n\`\`\`\n`;
    else if (fmt === "list") wrapped = `\n- ${sel}`;

    input.setRangeText(wrapped, start, end, "end");
    input.focus();
    autoResize(input);
    $("btn-send-message").disabled = !input.value.trim();
  }

  function checkMentionPopup() {
    const input = $("main-composer-input");
    const pos = input.selectionStart;
    const before = input.value.slice(0, pos);
    const match = before.match(/@([a-zA-Z0-9_-]*)$/);
    const popup = $("mention-popup");
    if (!match) {
      popup.classList.add("hidden");
      return;
    }
    const q = match[1].toLowerCase();
    const matches = state.users.filter(
      (u) => u.username.toLowerCase().includes(q) || u.display_name.toLowerCase().includes(q)
    );
    if (!matches.length) {
      popup.classList.add("hidden");
      return;
    }
    popup.innerHTML = matches
      .map(
        (u) => `
      <button type="button" class="mention-option" data-username="${escapeHtml(u.username)}">
        <span class="mini-avatar" style="background:${u.avatar_color}">${initials(u.display_name)}</span>
        <span><strong>${escapeHtml(u.display_name)}</strong> <small style="opacity:.7">@${escapeHtml(u.username)}</small></span>
      </button>
    `
      )
      .join("");
    popup.classList.remove("hidden");
  }

  // ---------- Real-time SSE ----------
  function connectSSE() {
    if (state.eventSource) state.eventSource.close();
    const es = new EventSource("/api/events");
    state.eventSource = es;

    es.addEventListener("message_created", (ev) => {
      const { message } = JSON.parse(ev.data);
      if (message.parent_id) {
        // Thread reply
        const parentIdx = state.messages.findIndex((m) => m.id === message.parent_id);
        if (parentIdx !== -1) {
          state.messages[parentIdx].reply_count = (state.messages[parentIdx].reply_count || 0) + 1;
          state.messages[parentIdx].last_reply_at = message.created_at;
          renderMessages();
        }
        if (state.activeThreadId === message.parent_id && state.threadData) {
          state.threadData.replies.push(message);
          renderThread();
        }
        return;
      }

      if (state.activeView === "channel" && message.channel_id === state.activeChannelId) {
        if (!state.messages.some((m) => m.id === message.id)) {
          state.messages.push(message);
          renderMessages();
          scrollToBottom();
          api(`/api/channels/${state.activeChannelId}/read`, { method: "POST", body: "{}" }).catch(() => {});
        }
      } else {
        const ch = state.channels.find((c) => c.id === message.channel_id);
        if (ch && message.user_id !== state.userId) {
          ch.unread_count = (ch.unread_count || 0) + 1;
          renderSidebar();
        }
      }
    });

    es.addEventListener("message_updated", (ev) => {
      const { message } = JSON.parse(ev.data);
      const idx = state.messages.findIndex((m) => m.id === message.id);
      if (idx !== -1) {
        state.messages[idx] = message;
        renderMessages();
        renderChannelHeader();
      }
      if (state.activeThreadId && state.threadData) {
        if (state.threadData.parent.id === message.id) {
          state.threadData.parent = message;
          renderThread();
        } else {
          const rIdx = state.threadData.replies.findIndex((r) => r.id === message.id);
          if (rIdx !== -1) {
            state.threadData.replies[rIdx] = message;
            renderThread();
          }
        }
      }
    });

    es.addEventListener("message_deleted", (ev) => {
      const { id, parent_id } = JSON.parse(ev.data);
      state.messages = state.messages.filter((m) => m.id !== id);
      renderMessages();
      if (parent_id && state.activeThreadId === parent_id && state.threadData) {
        state.threadData.replies = state.threadData.replies.filter((r) => r.id !== id);
        renderThread();
      } else if (state.activeThreadId === id) {
        closeThread();
      }
    });

    es.addEventListener("channel_created", async () => {
      await loadBootstrap();
    });

    es.addEventListener("user_updated", ({ data }) => {
      const { user } = JSON.parse(data);
      state.usersById[user.id] = user;
      const idx = state.users.findIndex((u) => u.id === user.id);
      if (idx !== -1) state.users[idx] = user;
      if (user.id === state.userId) {
        state.currentUser = user;
        renderChrome();
      }
      renderSidebar();
      renderChannelHeader();
    });

    es.addEventListener("typing", ({ data }) => {
      const { channel_id, user_id } = JSON.parse(data);
      if (user_id === state.userId || channel_id !== state.activeChannelId) return;
      const u = state.usersById[user_id];
      if (!u) return;
      state.typingUsers[user_id] = u.display_name;
      renderTyping();
      setTimeout(() => {
        delete state.typingUsers[user_id];
        renderTyping();
      }, 2200);
    });
  }

  function renderTyping() {
    const names = Object.values(state.typingUsers);
    $("typing-indicator").textContent = names.length ? `${names.join(", ")} ${names.length === 1 ? "is" : "are"} typing...` : "";
  }

  // ---------- Modals ----------
  function openModal(id) {
    $(id).classList.remove("hidden");
  }

  function closeModal(id) {
    $(id).classList.add("hidden");
  }

  function openNewDmModal() {
    const list = $("dm-user-picker");
    list.innerHTML = state.users
      .filter((u) => u.id !== state.userId)
      .map(
        (u) => `
      <button class="user-picker-row" data-dm-user="${u.id}">
        <span class="msg-avatar" style="width:28px;height:28px;font-size:12px;background:${u.avatar_color}">${initials(u.display_name)}</span>
        <div>
          <div><strong>${escapeHtml(u.display_name)}</strong></div>
          <div style="font-size:12px;color:var(--text-muted)">${escapeHtml(u.title || "@" + u.username)}</div>
        </div>
      </button>
    `
      )
      .join("");
    openModal("modal-new-dm");
  }

  function openProfileModal() {
    const u = state.currentUser;
    if (u) {
      $("select-presence").value = u.presence || "online";
      $("input-status-emoji").value = u.status_emoji || "";
      $("input-status-text").value = u.status_text || "";
    }
    $("persona-switcher-list").innerHTML = state.users
      .filter((usr) => !usr.is_bot)
      .map(
        (usr) => `
      <button class="user-picker-row" data-switch-uid="${usr.id}">
        <span class="msg-avatar" style="width:28px;height:28px;font-size:12px;background:${usr.avatar_color}">${initials(usr.display_name)}</span>
        <div style="flex:1">
          <div><strong>${escapeHtml(usr.display_name)}</strong> ${usr.id === state.userId ? '<span class="bot-tag">YOU</span>' : ""}</div>
          <div style="font-size:12px;color:var(--text-muted)">${escapeHtml(usr.title)}</div>
        </div>
      </button>
    `
      )
      .join("");
    openModal("modal-profile");
  }

  let searchTimer = null;
  function handleSearchInput(q) {
    clearTimeout(searchTimer);
    const resultsEl = $("search-modal-results");
    if (!q.trim()) {
      resultsEl.innerHTML = '<div class="search-empty-hint">Type to search across all channels, DMs, and teammates.</div>';
      return;
    }
    searchTimer = setTimeout(async () => {
      const data = await api(`/api/search?q=${encodeURIComponent(q.trim())}`);
      let html = "";
      if (data.channels.length) {
        html += `<div class="search-group-title">Channels</div>`;
        html += data.channels
          .map(
            (c) => `<button class="search-result-item" data-jump-channel="${c.id}">
              <strong>${c.is_private ? "🔒" : "#"} ${escapeHtml(c.name)}</strong>
              <small style="color:var(--text-muted)">${escapeHtml(c.description || "")}</small>
            </button>`
          )
          .join("");
      }
      if (data.users.length) {
        html += `<div class="search-group-title">People</div>`;
        html += data.users
          .map(
            (u) => `<button class="search-result-item" data-jump-dm="${u.id}">
              <strong>${escapeHtml(u.display_name)}</strong>
              <small style="color:var(--text-muted)">@${escapeHtml(u.username)} · ${escapeHtml(u.title)}</small>
            </button>`
          )
          .join("");
      }
      if (data.messages.length) {
        html += `<div class="search-group-title">Messages</div>`;
        html += data.messages
          .map((m) => {
            const u = state.usersById[m.user_id];
            const ch = state.channels.find((c) => c.id === m.channel_id);
            const disp = getChannelDisplay(ch);
            return `<button class="search-result-item" data-jump-channel="${m.channel_id}">
              <div><strong>${escapeHtml(u?.display_name || "User")}</strong> <small style="color:var(--text-muted)">in ${ch?.is_dm ? disp.label : "#" + disp.label} · ${formatTime(m.created_at)}</small></div>
              <div style="font-size:13.5px">${escapeHtml(m.content.slice(0, 140))}</div>
            </button>`;
          })
          .join("");
      }
      if (!html) html = '<div class="search-empty-hint">No matching results found.</div>';
      resultsEl.innerHTML = html;
    }, 150);
  }

  // ---------- Event Wiring ----------
  function bindEvents() {
    $("btn-theme-toggle").addEventListener("click", () => {
      applyTheme(state.theme === "dark" ? "light" : "dark");
    });

    $("btn-history-back").addEventListener("click", () => {
      if (state.historyIndex > 0) {
        state.historyIndex -= 1;
        const item = state.history[state.historyIndex];
        selectChannel(item.channelId, false);
      }
    });

    $("btn-history-fwd").addEventListener("click", () => {
      if (state.historyIndex < state.history.length - 1) {
        state.historyIndex += 1;
        const item = state.history[state.historyIndex];
        selectChannel(item.channelId, false);
      }
    });

    // Sidebar clicks
    $("channels-list").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-channel-id]");
      if (btn) selectChannel(btn.dataset.channelId);
    });
    $("dms-list").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-channel-id]");
      if (btn) selectChannel(btn.dataset.channelId);
    });

    document.querySelectorAll(".sidebar-item[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => selectSpecialView(btn.dataset.view));
    });

    document.querySelectorAll(".rail-nav-btn[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".rail-nav-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const nav = btn.dataset.nav;
        if (nav === "home") selectChannel(state.activeChannelId || "c_general");
        else if (nav === "dms") {
          const firstDm = state.channels.find((c) => c.is_dm);
          if (firstDm) selectChannel(firstDm.id);
        } else if (nav === "threads") selectSpecialView("threads");
        else if (nav === "saved") selectSpecialView("saved");
      });
    });

    $("btn-toggle-channels").addEventListener("click", () => {
      state.channelsCollapsed = !state.channelsCollapsed;
      renderSidebar();
    });
    $("btn-toggle-dms").addEventListener("click", () => {
      state.dmsCollapsed = !state.dmsCollapsed;
      renderSidebar();
    });

    // Message list & thread drawer actions
    const delegateActions = (el) => {
      el.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-action]");
        if (!btn) return;
        e.stopPropagation();
        handleMessageAction(btn.dataset.action, btn.dataset.msgId, btn);
      });
    };
    delegateActions($("messages-list"));
    delegateActions($("thread-messages"));

    // Main composer
    const mainInput = $("main-composer-input");
    let lastTypingSent = 0;
    mainInput.addEventListener("input", () => {
      autoResize(mainInput);
      $("btn-send-message").disabled = !mainInput.value.trim();
      checkMentionPopup();
      if (Date.now() - lastTypingSent > 1800 && state.activeView === "channel") {
        lastTypingSent = Date.now();
        api("/api/typing", { method: "POST", body: JSON.stringify({ channel_id: state.activeChannelId }) }).catch(() => {});
      }
    });

    mainInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMainMessage();
      }
    });

    $("btn-send-message").addEventListener("click", sendMainMessage);

    document.querySelectorAll(".fmt-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyFormat(btn.dataset.fmt));
    });

    $("mention-popup").addEventListener("click", (e) => {
      const opt = e.target.closest("[data-username]");
      if (!opt) return;
      const pos = mainInput.selectionStart;
      const before = mainInput.value.slice(0, pos).replace(/@[a-zA-Z0-9_-]*$/, `@${opt.dataset.username} `);
      const after = mainInput.value.slice(pos);
      mainInput.value = before + after;
      $("mention-popup").classList.add("hidden");
      mainInput.focus();
      $("btn-send-message").disabled = !mainInput.value.trim();
    });

    $("btn-composer-mention").addEventListener("click", () => {
      mainInput.value += "@";
      mainInput.focus();
      checkMentionPopup();
    });

    $("btn-composer-emoji").addEventListener("click", (e) => {
      e.stopPropagation();
      openEmojiPopover(e.currentTarget, (emoji) => {
        mainInput.value += emoji;
        mainInput.focus();
        $("btn-send-message").disabled = !mainInput.value.trim();
      });
    });

    // Thread composer
    const threadInput = $("thread-composer-input");
    threadInput.addEventListener("input", () => {
      $("btn-send-thread").disabled = !threadInput.value.trim();
    });
    threadInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendThreadReply();
      }
    });
    $("btn-send-thread").addEventListener("click", sendThreadReply);
    $("btn-close-thread").addEventListener("click", closeThread);
    $("btn-thread-emoji").addEventListener("click", (e) => {
      e.stopPropagation();
      openEmojiPopover(e.currentTarget, (emoji) => {
        threadInput.value += emoji;
        threadInput.focus();
        $("btn-send-thread").disabled = !threadInput.value.trim();
      });
    });

    // Emoji popover selection & outside click
    $("emoji-popover").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-emoji]");
      if (btn && emojiCallback) {
        emojiCallback(btn.dataset.emoji);
        closeEmojiPopover();
      }
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#emoji-popover") && !e.target.closest("[data-action='emoji-picker']")) {
        closeEmojiPopover();
      }
    });

    // Pinned drawer
    $("btn-pinned-drawer").addEventListener("click", renderPinnedPanel);
    $("btn-close-pinned").addEventListener("click", () => $("pinned-panel").classList.add("hidden"));

    // Modals
    document.querySelectorAll("[data-close]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });

    $("btn-create-channel").addEventListener("click", () => openModal("modal-create-channel"));
    $("input-channel-private").addEventListener("change", (e) => {
      $("new-channel-prefix").textContent = e.target.checked ? "🔒" : "#";
    });
    $("form-create-channel").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = $("input-channel-name").value;
      const description = $("input-channel-desc").value;
      const is_private = $("input-channel-private").checked;
      const res = await api("/api/channels", {
        method: "POST",
        body: JSON.stringify({ name, description, is_private }),
      });
      $("form-create-channel").reset();
      $("new-channel-prefix").textContent = "#";
      closeModal("modal-create-channel");
      await loadBootstrap();
      await selectChannel(res.channel.id);
    });

    $("btn-new-dm").addEventListener("click", openNewDmModal);
    $("btn-new-message").addEventListener("click", openNewDmModal);
    $("dm-user-picker").addEventListener("click", async (e) => {
      const row = e.target.closest("[data-dm-user]");
      if (!row) return;
      const res = await api("/api/dms", { method: "POST", body: JSON.stringify({ user_id: row.dataset.dmUser }) });
      closeModal("modal-new-dm");
      await loadBootstrap();
      await selectChannel(res.channel.id);
    });

    $("btn-switch-user").addEventListener("click", openProfileModal);
    $("btn-rail-profile").addEventListener("click", openProfileModal);
    $("btn-workspace-menu").addEventListener("click", openProfileModal);

    $("btn-save-status").addEventListener("click", async () => {
      await api("/api/users/me", {
        method: "PUT",
        body: JSON.stringify({
          presence: $("select-presence").value,
          status_emoji: $("input-status-emoji").value.trim(),
          status_text: $("input-status-text").value.trim(),
        }),
      });
      closeModal("modal-profile");
    });

    $("persona-switcher-list").addEventListener("click", async (e) => {
      const row = e.target.closest("[data-switch-uid]");
      if (!row) return;
      state.userId = row.dataset.switchUid;
      localStorage.setItem("slackon_user_id", state.userId);
      closeModal("modal-profile");
      closeThread();
      await loadBootstrap();
      await selectChannel(state.activeChannelId || "c_general");
    });

    // Search Modal
    const openSearch = () => {
      openModal("modal-search");
      $("search-modal-input").focus();
    };
    $("btn-open-search").addEventListener("click", openSearch);
    $("btn-close-search").addEventListener("click", () => closeModal("modal-search"));
    $("search-modal-input").addEventListener("input", (e) => handleSearchInput(e.target.value));
    $("search-modal-results").addEventListener("click", async (e) => {
      const chBtn = e.target.closest("[data-jump-channel]");
      if (chBtn) {
        closeModal("modal-search");
        await selectChannel(chBtn.dataset.jumpChannel);
        return;
      }
      const dmBtn = e.target.closest("[data-jump-dm]");
      if (dmBtn) {
        const res = await api("/api/dms", { method: "POST", body: JSON.stringify({ user_id: dmBtn.dataset.jumpDm }) });
        closeModal("modal-search");
        await loadBootstrap();
        await selectChannel(res.channel.id);
      }
    });

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearch();
      } else if (e.key === "Escape") {
        document.querySelectorAll(".modal-backdrop").forEach((m) => m.classList.add("hidden"));
        closeEmojiPopover();
      }
    });
  }

  // ---------- Init ----------
  async function init() {
    applyTheme(state.theme);
    bindEvents();
    await loadBootstrap();
    await selectChannel(state.activeChannelId);
    connectSSE();
  }

  init().catch((err) => {
    console.error("Slackon failed to initialize:", err);
  });
})();
