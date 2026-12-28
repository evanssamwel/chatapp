const TOKEN_STORAGE_KEY = "chatapp_token";
const QUICK_EMOJIS = ["👍", "❤️", "😂", "🔥"];
const AVATAR_SWATCHES = [
    "#3b82f6",
    "#8b5cf6",
    "#ec4899",
    "#10b981",
    "#f59e0b",
    "#06b6d4",
    "#ef4444",
    "#6366f1",
];
const PAGE_SIZE = 50;

const state = {
    token: "",
    user: null,
    authMode: "login",
    rooms: [],
    dms: [],
    usersByName: {},
    onlineUsernames: new Set(),
    selectedProfileColor: "#3b82f6",
    activeRoom: null,
    oldestMessageId: null,
    hasMoreMessages: false,
    searchQuery: "",
    searchTimer: null,
    replyTarget: null,
    pendingAttachment: null,
    roomReads: {},
    socket: null,
    userSocket: null,
    userReconnectTimer: null,
    reconnectTimer: null,
    typingUsers: new Set(),
    typingTimer: null,
    isTyping: false,
    manualClose: false,
};

const els = {
    roomList: document.getElementById("room-list"),
    createRoomForm: document.getElementById("create-room-form"),
    newRoomInput: document.getElementById("new-room-input"),
    roomError: document.getElementById("room-error"),
    dmList: document.getElementById("dm-list"),
    startDmForm: document.getElementById("start-dm-form"),
    dmUsernameInput: document.getElementById("dm-username-input"),
    usersDatalist: document.getElementById("users-datalist"),
    dmError: document.getElementById("dm-error"),
    onlineList: document.getElementById("online-list"),
    onlineCount: document.getElementById("online-count"),
    currentUsername: document.getElementById("current-username"),
    currentUserAvatar: document.getElementById("current-user-avatar"),
    currentUserBio: document.getElementById("current-user-bio"),
    editProfileBtn: document.getElementById("edit-profile-btn"),
    signOutBtn: document.getElementById("sign-out-btn"),
    profileModal: document.getElementById("profile-modal"),
    profileForm: document.getElementById("profile-form"),
    profileBioInput: document.getElementById("profile-bio-input"),
    colorSwatches: document.getElementById("color-swatches"),
    profileError: document.getElementById("profile-error"),
    cancelProfileBtn: document.getElementById("cancel-profile-btn"),
    activeRoomName: document.getElementById("active-room-name"),
    activeRoomDescription: document.getElementById("active-room-description"),
    searchInput: document.getElementById("search-input"),
    connectionStatus: document.getElementById("connection-status"),
    messages: document.getElementById("messages"),
    typingIndicator: document.getElementById("typing-indicator"),
    messageForm: document.getElementById("message-form"),
    messageInput: document.getElementById("message-input"),
    sendBtn: document.getElementById("send-btn"),
    fileInput: document.getElementById("file-input"),
    attachBtn: document.getElementById("attach-btn"),
    replyBanner: document.getElementById("reply-banner"),
    replyBannerLabel: document.getElementById("reply-banner-label"),
    replyBannerSnippet: document.getElementById("reply-banner-snippet"),
    cancelReplyBtn: document.getElementById("cancel-reply-btn"),
    attachmentBanner: document.getElementById("attachment-banner"),
    attachmentBannerName: document.getElementById("attachment-banner-name"),
    cancelAttachmentBtn: document.getElementById("cancel-attachment-btn"),
    composerError: document.getElementById("composer-error"),
    authModal: document.getElementById("auth-modal"),
    tabLogin: document.getElementById("tab-login"),
    tabRegister: document.getElementById("tab-register"),
    authModalTitle: document.getElementById("auth-modal-title"),
    authModalSubtitle: document.getElementById("auth-modal-subtitle"),
    authForm: document.getElementById("auth-form"),
    authUsername: document.getElementById("auth-username"),
    authPassword: document.getElementById("auth-password"),
    authError: document.getElementById("auth-error"),
    authSubmitBtn: document.getElementById("auth-submit-btn"),
    toastContainer: document.getElementById("toast-container"),
};

function formatTime(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) {
        headers.set("Authorization", `Bearer ${state.token}`);
    }
    const response = await fetch(url, { ...options, headers });
    if (response.status === 401 && state.token) {
        handleSignOut("Session expired. Please sign in again.");
    }
    return response;
}

function setConnectionStatus(statusText, className) {
    els.connectionStatus.textContent = statusText;
    els.connectionStatus.className = `connection-pill ${className}`;
    const enabled = className === "connected";
    els.messageInput.disabled = !enabled;
    els.sendBtn.disabled = !enabled;
    els.attachBtn.disabled = !enabled;
}

function showComposerError(message) {
    if (!message) {
        els.composerError.hidden = true;
        els.composerError.textContent = "";
        return;
    }
    els.composerError.textContent = message;
    els.composerError.hidden = false;
}

function setReplyTarget(message) {
    state.replyTarget = message;
    if (!message) {
        els.replyBanner.hidden = true;
        return;
    }
    els.replyBannerLabel.textContent = `Replying to @${message.sender}`;
    els.replyBannerSnippet.textContent =
        message.content ||
        (message.attachment_name ? `📎 ${message.attachment_name}` : "");
    els.replyBanner.hidden = false;
    els.messageInput.focus();
}

function setPendingAttachment(attachment) {
    state.pendingAttachment = attachment;
    if (!attachment) {
        els.attachmentBanner.hidden = true;
        els.fileInput.value = "";
        return;
    }
    els.attachmentBannerName.textContent = attachment.name;
    els.attachmentBanner.hidden = false;
}

function showRoomError(message) {
    if (!message) {
        els.roomError.hidden = true;
        els.roomError.textContent = "";
        return;
    }
    els.roomError.textContent = message;
    els.roomError.hidden = false;
}

function showDmError(message) {
    if (!message) {
        els.dmError.hidden = true;
        els.dmError.textContent = "";
        return;
    }
    els.dmError.textContent = message;
    els.dmError.hidden = false;
}

function showAuthError(message) {
    if (!message) {
        els.authError.hidden = true;
        els.authError.textContent = "";
        return;
    }
    els.authError.textContent = message;
    els.authError.hidden = false;
}

function setAuthMode(mode) {
    state.authMode = mode;
    const isLogin = mode === "login";
    els.tabLogin.classList.toggle("active", isLogin);
    els.tabLogin.setAttribute("aria-selected", String(isLogin));
    els.tabRegister.classList.toggle("active", !isLogin);
    els.tabRegister.setAttribute("aria-selected", String(!isLogin));

    els.authModalTitle.textContent = isLogin ? "Welcome back" : "Create your account";
    els.authModalSubtitle.textContent = isLogin
        ? "Sign in to join rooms and sync your messages."
        : "Pick a unique username and password to get started.";
    els.authSubmitBtn.textContent = isLogin ? "Sign In" : "Create Account";
    els.authPassword.autocomplete = isLogin ? "current-password" : "new-password";
    showAuthError("");
}

function openAuthModal(errorMessage = "") {
    els.authModal.hidden = false;
    showAuthError(errorMessage);
    setTimeout(() => els.authUsername.focus(), 0);
}

function closeAuthModal() {
    els.authModal.hidden = true;
    els.authPassword.value = "";
    showAuthError("");
}

function getUserAvatarColor(username) {
    if (state.user && state.user.username === username && state.user.avatar_color) {
        return state.user.avatar_color;
    }
    const profile = state.usersByName[username];
    if (profile && profile.avatar_color) {
        return profile.avatar_color;
    }
    let hash = 0;
    for (let i = 0; i < (username || "").length; i += 1) {
        hash += username.charCodeAt(i);
    }
    return AVATAR_SWATCHES[hash % AVATAR_SWATCHES.length];
}

function renderCurrentUserCard() {
    if (!state.user) {
        els.currentUsername.textContent = "Not signed in";
        els.currentUserAvatar.textContent = "?";
        els.currentUserAvatar.style.backgroundColor = "#334155";
        els.currentUserBio.textContent = "Sign in to chat";
        return;
    }
    els.currentUsername.textContent = state.user.username;
    els.currentUserAvatar.textContent = state.user.username.slice(0, 1).toUpperCase();
    els.currentUserAvatar.style.backgroundColor =
        state.user.avatar_color || getUserAvatarColor(state.user.username);
    els.currentUserBio.textContent = state.user.bio || "Set a status...";
}

function renderColorSwatches() {
    els.colorSwatches.innerHTML = "";
    for (const color of AVATAR_SWATCHES) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "color-swatch";
        if (state.selectedProfileColor === color) {
            btn.classList.add("selected");
        }
        btn.style.backgroundColor = color;
        btn.setAttribute("aria-label", `Select color ${color}`);
        btn.addEventListener("click", () => {
            state.selectedProfileColor = color;
            renderColorSwatches();
        });
        els.colorSwatches.appendChild(btn);
    }
}

function openProfileModal() {
    if (!state.user) return;
    els.profileBioInput.value = state.user.bio || "";
    state.selectedProfileColor =
        state.user.avatar_color || getUserAvatarColor(state.user.username);
    els.profileError.hidden = true;
    els.profileError.textContent = "";
    renderColorSwatches();
    els.profileModal.hidden = false;
    setTimeout(() => els.profileBioInput.focus(), 0);
}

function updateActiveRoomHeader() {
    const room = state.activeRoom;
    if (!room) return;
    els.activeRoomName.textContent = getRoomLabel(room);
    if (room.is_dm && room.other_user) {
        const other =
            state.usersByName[room.other_user.username] || room.other_user;
        const isOnline = state.onlineUsernames.has(other.username);
        const statusWord = isOnline ? "Online" : "Offline";
        els.activeRoomDescription.textContent = other.bio
            ? `${statusWord} • ${other.bio}`
            : `${statusWord} • Private direct message`;
    } else {
        els.activeRoomDescription.textContent =
            room.description || `Chatting in #${room.name}`;
    }
}

function handleSignOut(notice = "") {
    closeSocket();
    closeUserSocket();
    state.token = "";
    state.user = null;
    state.rooms = [];
    state.dms = [];
    state.usersByName = {};
    state.onlineUsernames = new Set();
    state.activeRoom = null;
    state.roomReads = {};
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    document.title = "OnlineChat";
    renderCurrentUserCard();
    els.roomList.innerHTML = "";
    els.dmList.innerHTML = "";
    els.usersDatalist.innerHTML = "";
    els.onlineList.innerHTML = "";
    els.onlineCount.textContent = "0";
    els.messages.innerHTML = "";
    setConnectionStatus("Disconnected", "disconnected");
    setAuthMode("login");
    openAuthModal(notice);
}

function getRoomLabel(room) {
    if (room.is_dm && room.other_user) {
        return `@ ${room.other_user.username}`;
    }
    return `# ${room.name}`;
}

function updateDocumentTitle() {
    const totalUnread =
        state.rooms.reduce((sum, r) => sum + (r.unread_count || 0), 0) +
        state.dms.reduce((sum, d) => sum + (d.unread_count || 0), 0);
    document.title = totalUnread > 0 ? `(${totalUnread}) OnlineChat` : "OnlineChat";
}

function showToast(title, body, onClick) {
    const toast = document.createElement("button");
    toast.type = "button";
    toast.className = "toast-item";

    const titleEl = document.createElement("div");
    titleEl.className = "toast-title";
    titleEl.textContent = title;

    const bodyEl = document.createElement("div");
    bodyEl.className = "toast-body";
    bodyEl.textContent = body;

    toast.appendChild(titleEl);
    toast.appendChild(bodyEl);
    toast.addEventListener("click", () => {
        toast.remove();
        if (onClick) onClick();
    });

    els.toastContainer.appendChild(toast);
    setTimeout(() => toast.remove(), 4500);
}

function renderRooms() {
    els.roomList.innerHTML = "";
    for (const room of state.rooms) {
        const li = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "room-item";
        if (state.activeRoom && state.activeRoom.id === room.id) {
            button.classList.add("active");
        }

        const main = document.createElement("span");
        main.className = "room-item-main";
        const title = document.createElement("span");
        title.className = "room-item-title";
        title.textContent = `# ${room.name}`;
        main.appendChild(title);
        button.appendChild(main);

        if (room.unread_count > 0) {
            const badge = document.createElement("span");
            badge.className = "unread-badge";
            badge.textContent = room.unread_count > 99 ? "99+" : String(room.unread_count);
            button.appendChild(badge);
        }

        button.addEventListener("click", () => selectRoom(room));
        li.appendChild(button);
        els.roomList.appendChild(li);
    }
    updateDocumentTitle();
}

function renderDms() {
    els.dmList.innerHTML = "";
    for (const dm of state.dms) {
        const li = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "room-item";
        if (state.activeRoom && state.activeRoom.id === dm.id) {
            button.classList.add("active");
        }

        const otherName = dm.other_user.username;
        const isOnline = state.onlineUsernames.has(otherName);
        const avatar = document.createElement("span");
        avatar.className = "avatar avatar-sm";
        avatar.style.backgroundColor =
            dm.other_user.avatar_color || getUserAvatarColor(otherName);
        avatar.textContent = otherName.slice(0, 1).toUpperCase();

        const dot = document.createElement("span");
        dot.className = `avatar-dot status-dot ${isOnline ? "online" : "offline"}`;
        dot.title = isOnline ? "Online" : "Offline";
        avatar.appendChild(dot);
        button.appendChild(avatar);

        const main = document.createElement("span");
        main.className = "room-item-main";

        const title = document.createElement("span");
        title.className = "room-item-title";
        title.textContent = otherName;
        main.appendChild(title);

        if (dm.last_message && dm.last_message.content) {
            const preview = document.createElement("span");
            preview.className = "room-preview";
            const prefix =
                state.user && dm.last_message.sender === state.user.username
                    ? "You: "
                    : "";
            preview.textContent = `${prefix}${dm.last_message.content}`;
            main.appendChild(preview);
        }

        button.appendChild(main);

        if (dm.unread_count > 0) {
            const badge = document.createElement("span");
            badge.className = "unread-badge";
            badge.textContent = dm.unread_count > 99 ? "99+" : String(dm.unread_count);
            button.appendChild(badge);
        }

        button.addEventListener("click", () => selectRoom(dm));
        li.appendChild(button);
        els.dmList.appendChild(li);
    }
    updateDocumentTitle();
}

function renderOnlineUsers(users) {
    els.onlineCount.textContent = String(users.length);
    els.onlineList.innerHTML = "";
    const myUsername = state.user ? state.user.username : "";
    for (const user of users) {
        const li = document.createElement("li");
        li.className = "online-user";

        const dot = document.createElement("span");
        dot.className = "status-dot online";
        dot.setAttribute("aria-hidden", "true");

        const name = document.createElement("span");
        name.textContent = user === myUsername ? `${user} (you)` : user;

        li.appendChild(dot);
        li.appendChild(name);
        els.onlineList.appendChild(li);
    }
}

function renderTypingIndicator() {
    const users = Array.from(state.typingUsers);
    if (users.length === 0) {
        els.typingIndicator.textContent = "";
    } else if (users.length === 1) {
        els.typingIndicator.textContent = `${users[0]} is typing...`;
    } else {
        els.typingIndicator.textContent = `${users.join(", ")} are typing...`;
    }
}

function clearEmptyState() {
    const empty = els.messages.querySelector(".empty-state");
    if (empty) empty.remove();
}

function scrollToBottom() {
    els.messages.scrollTop = els.messages.scrollHeight;
}

function renderReactionsContainer(container, messageId, reactions) {
    container.innerHTML = "";
    const myUsername = state.user ? state.user.username : "";
    for (const reaction of reactions || []) {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "reaction-pill";
        if (myUsername && reaction.users.includes(myUsername)) {
            pill.classList.add("active");
        }
        pill.title = reaction.users.join(", ");
        pill.textContent = `${reaction.emoji} ${reaction.count}`;
        pill.addEventListener("click", () => toggleReaction(messageId, reaction.emoji));
        container.appendChild(pill);
    }
    container.hidden = !reactions || reactions.length === 0;
}

async function toggleReaction(messageId, emoji) {
    try {
        await apiFetch(`/api/messages/${messageId}/reactions`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ emoji }),
        });
    } catch {
        // Ignore transient network errors
    }
}

async function deleteMessageById(messageId) {
    try {
        await apiFetch(`/api/messages/${messageId}`, { method: "DELETE" });
    } catch {
        // Ignore transient network errors
    }
}

function startInlineEdit(row, message) {
    const textEl = row.querySelector(".message-text");
    const bubble = row.querySelector(".message-bubble");
    if (!bubble || bubble.querySelector(".inline-edit-form")) return;

    const currentText = textEl ? textEl.textContent || "" : "";
    if (textEl) textEl.hidden = true;

    const form = document.createElement("form");
    form.className = "inline-edit-form";

    const input = document.createElement("input");
    input.type = "text";
    input.value = currentText;
    input.maxLength = 2000;
    input.required = true;

    const restore = () => {
        form.remove();
        if (textEl) textEl.hidden = false;
    };

    const saveBtn = document.createElement("button");
    saveBtn.type = "submit";
    saveBtn.textContent = "Save";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "cancel-btn";
    cancelBtn.textContent = "Cancel";
    cancelBtn.addEventListener("click", restore);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const nextContent = input.value.trim();
        if (!nextContent || nextContent === currentText) {
            restore();
            return;
        }
        try {
            const res = await apiFetch(`/api/messages/${message.id}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ content: nextContent }),
            });
            restore();
            if (!res.ok && textEl) {
                textEl.textContent = currentText;
            }
        } catch {
            restore();
        }
    });

    form.appendChild(input);
    form.appendChild(saveBtn);
    form.appendChild(cancelBtn);
    bubble.appendChild(form);
    input.focus();
    input.select();
}

function scrollToMessage(messageId) {
    const target = els.messages.querySelector(
        `.message-row[data-message-id="${messageId}"]`
    );
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("highlight");
    setTimeout(() => target.classList.remove("highlight"), 1400);
}

function createMessageElement(message) {
    const row = document.createElement("div");
    row.className = "message-row";
    row.dataset.messageId = String(message.id);
    const isOwn =
        state.user &&
        (message.user_id === state.user.id || message.sender === state.user.username);
    if (isOwn) {
        row.classList.add("own");
    }

    const meta = document.createElement("div");
    meta.className = "message-meta";

    const avatar = document.createElement("span");
    avatar.className = "avatar avatar-xs";
    avatar.style.backgroundColor = getUserAvatarColor(message.sender);
    avatar.textContent = (message.sender || "?").slice(0, 1).toUpperCase();

    const sender = document.createElement("span");
    sender.className = "message-sender";
    sender.textContent = message.sender;

    const time = document.createElement("span");
    time.className = "message-time";
    time.textContent = formatTime(message.created_at);

    meta.appendChild(avatar);
    meta.appendChild(sender);
    meta.appendChild(time);

    const editedTag = document.createElement("span");
    editedTag.className = "message-edited";
    editedTag.textContent = "(edited)";
    editedTag.hidden = !message.edited_at;
    meta.appendChild(editedTag);

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    if (message.reply_to) {
        const quote = document.createElement("button");
        quote.type = "button";
        quote.className = "quoted-reply";

        const qSender = document.createElement("span");
        qSender.className = "quoted-reply-sender";
        qSender.textContent = `@${message.reply_to.sender}`;

        const qText = document.createElement("span");
        qText.className = "quoted-reply-text";
        qText.textContent =
            message.reply_to.content ||
            (message.reply_to.attachment_name
                ? `📎 ${message.reply_to.attachment_name}`
                : "");

        quote.appendChild(qSender);
        quote.appendChild(qText);
        quote.addEventListener("click", () => scrollToMessage(message.reply_to.id));
        bubble.appendChild(quote);
    }

    const textEl = document.createElement("div");
    textEl.className = "message-text";
    textEl.textContent = message.content || "";
    textEl.hidden = !message.content;
    bubble.appendChild(textEl);

    if (message.attachment_url) {
        const isImage =
            message.attachment_type && message.attachment_type.startsWith("image/");
        if (isImage) {
            const link = document.createElement("a");
            link.href = message.attachment_url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.className = "attachment-image-link";

            const img = document.createElement("img");
            img.src = message.attachment_url;
            img.alt = message.attachment_name || "Image attachment";
            img.className = "attachment-image";
            link.appendChild(img);
            bubble.appendChild(link);
        } else {
            const fileLink = document.createElement("a");
            fileLink.href = message.attachment_url;
            fileLink.target = "_blank";
            fileLink.rel = "noopener noreferrer";
            fileLink.download = message.attachment_name || "attachment";
            fileLink.className = "attachment-file";
            fileLink.textContent = `📎 ${message.attachment_name || "Download file"}`;
            bubble.appendChild(fileLink);
        }
    }

    const reactionsRow = document.createElement("div");
    reactionsRow.className = "reactions-row";
    renderReactionsContainer(reactionsRow, message.id, message.reactions || []);

    const actions = document.createElement("div");
    actions.className = "message-actions";

    for (const emoji of QUICK_EMOJIS) {
        const reactBtn = document.createElement("button");
        reactBtn.type = "button";
        reactBtn.className = "action-chip";
        reactBtn.title = `React with ${emoji}`;
        reactBtn.textContent = emoji;
        reactBtn.addEventListener("click", () => toggleReaction(message.id, emoji));
        actions.appendChild(reactBtn);
    }

    const replyBtn = document.createElement("button");
    replyBtn.type = "button";
    replyBtn.className = "action-chip";
    replyBtn.textContent = "Reply";
    replyBtn.addEventListener("click", () => setReplyTarget(message));
    actions.appendChild(replyBtn);

    if (state.user && message.user_id === state.user.id) {
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "action-chip";
        editBtn.textContent = "Edit";
        editBtn.addEventListener("click", () => startInlineEdit(row, message));
        actions.appendChild(editBtn);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "action-chip danger";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", () => deleteMessageById(message.id));
        actions.appendChild(delBtn);
    }

    row.appendChild(meta);
    row.appendChild(bubble);
    row.appendChild(reactionsRow);

    if (isOwn) {
        const readEl = document.createElement("div");
        readEl.className = "read-status";
        row.appendChild(readEl);
    }

    row.appendChild(actions);
    return row;
}

function refreshReadIndicators() {
    if (!state.user) return;
    const otherReads = Object.values(state.roomReads).filter(
        (r) => r.user_id !== state.user.id
    );
    const maxSeenId = otherReads.reduce(
        (max, r) => Math.max(max, r.last_read_message_id || 0),
        0
    );

    const ownRows = els.messages.querySelectorAll(".message-row.own");
    ownRows.forEach((row) => {
        const statusEl = row.querySelector(".read-status");
        if (!statusEl) return;
        const msgId = Number(row.dataset.messageId || 0);
        if (maxSeenId >= msgId && msgId > 0) {
            statusEl.textContent = "✓✓ Seen";
            statusEl.className = "read-status seen";
        } else {
            statusEl.textContent = "✓ Sent";
            statusEl.className = "read-status";
        }
    });
}

async function markActiveRoomRead(lastMessageId = null) {
    if (!state.activeRoom || !state.token) return;
    const roomId = state.activeRoom.id;
    const targetRoom =
        state.rooms.find((r) => r.id === roomId) ||
        state.dms.find((d) => d.id === roomId);
    if (targetRoom) {
        targetRoom.unread_count = 0;
        renderRooms();
        renderDms();
    }
    try {
        await apiFetch(`/api/rooms/${roomId}/read`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ last_read_message_id: lastMessageId }),
        });
    } catch {
        // Ignore transient errors
    }
}

async function loadRoomReads(room) {
    state.roomReads = {};
    try {
        const res = await apiFetch(`/api/rooms/${room.id}/reads`);
        if (!res.ok) return;
        const reads = await res.json();
        for (const receipt of reads) {
            state.roomReads[receipt.user_id] = receipt;
        }
        refreshReadIndicators();
    } catch {
        // Ignore transient errors
    }
}

function appendMessage(message) {
    clearEmptyState();
    const row = createMessageElement(message);
    els.messages.appendChild(row);
    refreshReadIndicators();
    scrollToBottom();
}

function updateMessageInDom(message) {
    const existing = els.messages.querySelector(
        `.message-row[data-message-id="${message.id}"]`
    );
    if (!existing) return;
    const textEl = existing.querySelector(".message-text");
    if (textEl) {
        textEl.textContent = message.content || "";
        textEl.hidden = !message.content;
    }
    const editedTag = existing.querySelector(".message-edited");
    if (editedTag) editedTag.hidden = !message.edited_at;
    const reactionsRow = existing.querySelector(".reactions-row");
    if (reactionsRow) {
        renderReactionsContainer(reactionsRow, message.id, message.reactions || []);
    }
}

function removeMessageFromDom(messageId) {
    const existing = els.messages.querySelector(
        `.message-row[data-message-id="${messageId}"]`
    );
    if (existing) existing.remove();
}

function updateReactionsInDom(messageId, reactions) {
    const existing = els.messages.querySelector(
        `.message-row[data-message-id="${messageId}"]`
    );
    if (!existing) return;
    const reactionsRow = existing.querySelector(".reactions-row");
    if (reactionsRow) {
        renderReactionsContainer(reactionsRow, messageId, reactions || []);
    }
}

function appendSystemNotice(text) {
    clearEmptyState();
    const notice = document.createElement("div");
    notice.className = "system-event";
    notice.textContent = text;
    els.messages.appendChild(notice);
    scrollToBottom();
}

function closeUserSocket() {
    clearTimeout(state.userReconnectTimer);
    state.userReconnectTimer = null;
    if (state.userSocket) {
        state.userSocket.close();
        state.userSocket = null;
    }
}

async function handleRoomActivity(payload) {
    const msg = payload.message;
    if (!msg) return;
    const isFromMe = state.user && msg.user_id === state.user.id;
    const isCurrentRoom = state.activeRoom && state.activeRoom.id === payload.room_id;

    if (payload.is_dm) {
        let dm = state.dms.find((d) => d.id === payload.room_id);
        if (!dm) {
            await loadDms();
            dm = state.dms.find((d) => d.id === payload.room_id);
        }
        const previewText =
            msg.content || (msg.attachment_name ? `📎 ${msg.attachment_name}` : "");
        if (dm) {
            dm.last_message = {
                id: msg.id,
                sender: msg.sender,
                content: previewText,
                created_at: msg.created_at,
            };
            if (!isCurrentRoom && !isFromMe) {
                dm.unread_count = (dm.unread_count || 0) + 1;
            }
            state.dms = [dm, ...state.dms.filter((d) => d.id !== dm.id)];
            renderDms();
            if (!isCurrentRoom && !isFromMe) {
                showToast(`@${msg.sender}`, previewText, () => selectRoom(dm));
            }
        }
    } else {
        const room = state.rooms.find((r) => r.id === payload.room_id);
        const previewText =
            msg.content || (msg.attachment_name ? `📎 ${msg.attachment_name}` : "");
        if (room) {
            room.last_message = {
                id: msg.id,
                sender: msg.sender,
                content: previewText,
                created_at: msg.created_at,
            };
            if (!isCurrentRoom && !isFromMe) {
                room.unread_count = (room.unread_count || 0) + 1;
                showToast(
                    `#${room.name} • ${msg.sender}`,
                    previewText,
                    () => selectRoom(room)
                );
            }
            renderRooms();
        }
    }
}

function connectUserSocket() {
    closeUserSocket();
    if (!state.token || !state.user) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({ token: state.token });
    const url = `${protocol}//${window.location.host}/ws/user?${params}`;
    const socket = new WebSocket(url);
    state.userSocket = socket;

    socket.addEventListener("message", (event) => {
        if (state.userSocket !== socket) return;
        let payload;
        try {
            payload = JSON.parse(event.data);
        } catch {
            return;
        }
        if (payload.type === "room_activity") {
            handleRoomActivity(payload);
        } else if (payload.type === "global_presence") {
            state.onlineUsernames = new Set(payload.online_usernames || []);
            renderDms();
            updateActiveRoomHeader();
        }
    });

    socket.addEventListener("close", (event) => {
        if (state.userSocket !== socket) return;
        state.userSocket = null;
        if (event.code === 4001) {
            handleSignOut("Session expired. Please sign in again.");
            return;
        }
        if (state.token && state.user) {
            state.userReconnectTimer = setTimeout(connectUserSocket, 2500);
        }
    });
}

function closeSocket() {
    clearTimeout(state.reconnectTimer);
    state.reconnectTimer = null;
    if (state.socket) {
        state.manualClose = true;
        state.socket.close();
        state.socket = null;
    }
}

function connectWebSocket(room) {
    closeSocket();
    if (!state.token || !state.user) return;
    state.manualClose = false;
    state.typingUsers.clear();
    renderTypingIndicator();

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({ token: state.token });
    const url = `${protocol}//${window.location.host}/ws/${room.id}?${params}`;

    setConnectionStatus("Connecting...", "connecting");
    const socket = new WebSocket(url);
    state.socket = socket;

    socket.addEventListener("open", () => {
        if (state.socket !== socket) return;
        setConnectionStatus("Connected", "connected");
        els.messageInput.focus();
    });

    socket.addEventListener("message", (event) => {
        if (state.socket !== socket) return;
        let payload;
        try {
            payload = JSON.parse(event.data);
        } catch {
            return;
        }

        if (payload.type === "message" && payload.message) {
            state.typingUsers.delete(payload.message.sender);
            renderTypingIndicator();
            if (!state.searchQuery) {
                appendMessage(payload.message);
            }
            if (state.user && payload.message.user_id !== state.user.id) {
                markActiveRoomRead(payload.message.id);
            }
        } else if (payload.type === "read_receipt" && payload.receipt) {
            state.roomReads[payload.receipt.user_id] = payload.receipt;
            refreshReadIndicators();
        } else if (payload.type === "message_updated" && payload.message) {
            updateMessageInDom(payload.message);
        } else if (payload.type === "message_deleted" && payload.message_id) {
            removeMessageFromDom(payload.message_id);
        } else if (payload.type === "reaction_updated" && payload.message_id) {
            updateReactionsInDom(payload.message_id, payload.reactions);
        } else if (payload.type === "presence") {
            renderOnlineUsers(payload.online_users || []);
            if (payload.username && state.user && payload.username !== state.user.username) {
                const verb = payload.action === "join" ? "joined" : "left";
                appendSystemNotice(`${payload.username} ${verb} ${getRoomLabel(room)}`);
            }
        } else if (payload.type === "typing") {
            if (payload.is_typing) {
                state.typingUsers.add(payload.username);
            } else {
                state.typingUsers.delete(payload.username);
            }
            renderTypingIndicator();
        }
    });

    socket.addEventListener("close", (event) => {
        if (state.socket !== socket) return;
        state.socket = null;
        setConnectionStatus("Disconnected", "disconnected");
        if (event.code === 4001) {
            handleSignOut("Session expired. Please sign in again.");
            return;
        }
        if (!state.manualClose && state.activeRoom && state.activeRoom.id === room.id) {
            state.reconnectTimer = setTimeout(() => connectWebSocket(room), 2000);
        }
    });
}

function renderLoadOlderButton(room) {
    const existing = els.messages.querySelector(".load-older-btn");
    if (existing) existing.remove();
    if (!state.hasMoreMessages || !state.oldestMessageId) return;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "load-older-btn";
    btn.textContent = "Load older messages";
    btn.addEventListener("click", () => loadOlderMessages(room));
    els.messages.prepend(btn);
}

async function loadHistory(room, query = "") {
    els.messages.innerHTML = "";
    state.oldestMessageId = null;
    state.hasMoreMessages = false;

    const params = new URLSearchParams({ limit: String(PAGE_SIZE) });
    if (query.trim()) {
        params.set("q", query.trim());
    }

    try {
        const res = await apiFetch(`/api/rooms/${room.id}/messages?${params}`);
        if (!res.ok) throw new Error("Failed to load messages");
        const messages = await res.json();
        if (messages.length === 0) {
            const empty = document.createElement("p");
            empty.className = "empty-state";
            empty.textContent = query.trim()
                ? `No messages matching "${query.trim()}" in ${getRoomLabel(room)}.`
                : `No messages in ${getRoomLabel(room)} yet. Say hello!`;
            els.messages.appendChild(empty);
        } else {
            state.oldestMessageId = messages[0].id;
            state.hasMoreMessages = messages.length === PAGE_SIZE;
            renderLoadOlderButton(room);
            for (const msg of messages) {
                appendMessage(msg);
            }
        }
    } catch {
        appendSystemNotice("Could not load message history.");
    }
}

async function loadOlderMessages(room) {
    if (!state.oldestMessageId) return;
    const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        before_id: String(state.oldestMessageId),
    });
    if (state.searchQuery.trim()) {
        params.set("q", state.searchQuery.trim());
    }

    const previousHeight = els.messages.scrollHeight;
    try {
        const res = await apiFetch(`/api/rooms/${room.id}/messages?${params}`);
        if (!res.ok) return;
        const older = await res.json();
        state.hasMoreMessages = older.length === PAGE_SIZE;

        const existingBtn = els.messages.querySelector(".load-older-btn");
        if (existingBtn) existingBtn.remove();

        if (older.length > 0) {
            state.oldestMessageId = older[0].id;
            const fragment = document.createDocumentFragment();
            for (const msg of older) {
                fragment.appendChild(createMessageElement(msg));
            }
            els.messages.prepend(fragment);
            renderLoadOlderButton(room);
            els.messages.scrollTop = els.messages.scrollHeight - previousHeight;
        }
    } catch {
        // Ignore transient errors
    }
}

async function selectRoom(room) {
    state.activeRoom = room;
    state.searchQuery = "";
    els.searchInput.value = "";
    setReplyTarget(null);
    setPendingAttachment(null);
    showComposerError("");
    updateActiveRoomHeader();
    renderRooms();
    renderDms();
    await loadHistory(room);
    await loadRoomReads(room);
    await markActiveRoomRead();
    if (state.token && state.user) {
        connectWebSocket(room);
    }
}

async function loadUsersDirectory() {
    try {
        const res = await apiFetch("/api/users");
        if (!res.ok) return;
        const users = await res.json();
        state.usersByName = {};
        els.usersDatalist.innerHTML = "";
        for (const user of users) {
            state.usersByName[user.username] = user;
            if (state.user && user.id === state.user.id) continue;
            const option = document.createElement("option");
            option.value = user.username;
            els.usersDatalist.appendChild(option);
        }
        renderDms();
        updateActiveRoomHeader();
    } catch {
        // Optional helper list; ignore transient errors
    }
}

async function loadDms() {
    try {
        const res = await apiFetch("/api/dms");
        if (!res.ok) return;
        state.dms = await res.json();
        renderDms();
    } catch {
        showDmError("Could not load direct messages.");
    }
}

async function loadWorkspace() {
    connectUserSocket();
    await Promise.all([loadRooms(), loadDms(), loadUsersDirectory()]);
}

async function loadRooms() {
    try {
        const res = await apiFetch("/api/rooms");
        if (!res.ok) throw new Error("Failed to load rooms");
        state.rooms = await res.json();
        renderRooms();
        if (state.rooms.length > 0 && !state.activeRoom) {
            await selectRoom(state.rooms[0]);
        }
    } catch {
        showRoomError("Could not load rooms.");
    }
}

function sendTypingState(isTyping) {
    if (!state.socket || state.socket.readyState !== WebSocket.OPEN) return;
    if (state.isTyping === isTyping) return;
    state.isTyping = isTyping;
    state.socket.send(JSON.stringify({ type: "typing", is_typing: isTyping }));
}

els.tabLogin.addEventListener("click", () => setAuthMode("login"));
els.tabRegister.addEventListener("click", () => setAuthMode("register"));

els.authForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showAuthError("");

    const endpoint =
        state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
    const username = els.authUsername.value.trim();
    const password = els.authPassword.value;

    try {
        const res = await fetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password }),
        });
        const data = await res.json();
        if (!res.ok) {
            const detail = Array.isArray(data.detail)
                ? data.detail[0]?.msg || "Invalid input"
                : data.detail || "Authentication failed";
            showAuthError(detail);
            return;
        }

        state.token = data.access_token;
        state.user = data.user;
        localStorage.setItem(TOKEN_STORAGE_KEY, state.token);
        renderCurrentUserCard();
        closeAuthModal();
        await loadWorkspace();
    } catch {
        showAuthError("Network error while contacting server.");
    }
});

els.signOutBtn.addEventListener("click", () => handleSignOut());
els.editProfileBtn.addEventListener("click", () => openProfileModal());
els.cancelProfileBtn.addEventListener("click", () => {
    els.profileModal.hidden = true;
});

els.profileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    els.profileError.hidden = true;
    try {
        const res = await apiFetch("/api/auth/me", {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                bio: els.profileBioInput.value.trim(),
                avatar_color: state.selectedProfileColor,
            }),
        });
        const data = await res.json();
        if (!res.ok) {
            els.profileError.textContent = data.detail || "Could not update profile";
            els.profileError.hidden = false;
            return;
        }
        state.user = data;
        state.usersByName[data.username] = data;
        renderCurrentUserCard();
        els.profileModal.hidden = true;
    } catch {
        els.profileError.textContent = "Network error while saving profile";
        els.profileError.hidden = false;
    }
});

els.createRoomForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showRoomError("");
    const rawName = els.newRoomInput.value.trim();
    if (!rawName) return;

    try {
        const res = await apiFetch("/api/rooms", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: rawName }),
        });
        const data = await res.json();
        if (!res.ok) {
            showRoomError(data.detail || "Could not create room");
            return;
        }
        els.newRoomInput.value = "";
        state.rooms.push(data);
        await selectRoom(data);
    } catch {
        showRoomError("Network error while creating room");
    }
});

els.startDmForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showDmError("");
    const username = els.dmUsernameInput.value.trim().replace(/^@/, "");
    if (!username) return;

    try {
        const res = await apiFetch("/api/dms", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username }),
        });
        const data = await res.json();
        if (!res.ok) {
            showDmError(data.detail || "Could not start direct message");
            return;
        }
        els.dmUsernameInput.value = "";
        const existingIndex = state.dms.findIndex((dm) => dm.id === data.id);
        if (existingIndex === -1) {
            state.dms.unshift(data);
        }
        await selectRoom(data);
    } catch {
        showDmError("Network error while starting DM");
    }
});

els.searchInput.addEventListener("input", () => {
    const query = els.searchInput.value;
    state.searchQuery = query;
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(() => {
        if (state.activeRoom) {
            loadHistory(state.activeRoom, query);
        }
    }, 250);
});

els.messageInput.addEventListener("input", () => {
    if (!els.messageInput.value.trim()) {
        clearTimeout(state.typingTimer);
        sendTypingState(false);
        return;
    }
    sendTypingState(true);
    clearTimeout(state.typingTimer);
    state.typingTimer = setTimeout(() => sendTypingState(false), 1500);
});

els.cancelReplyBtn.addEventListener("click", () => setReplyTarget(null));
els.cancelAttachmentBtn.addEventListener("click", () => setPendingAttachment(null));

els.attachBtn.addEventListener("click", () => {
    showComposerError("");
    els.fileInput.click();
});

els.fileInput.addEventListener("change", async () => {
    showComposerError("");
    const file = els.fileInput.files && els.fileInput.files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
        showComposerError("File exceeds 5 MB limit.");
        els.fileInput.value = "";
        return;
    }

    els.attachBtn.disabled = true;
    try {
        const params = new URLSearchParams({ filename: file.name });
        const res = await apiFetch(`/api/uploads?${params}`, {
            method: "POST",
            headers: {
                "Content-Type": file.type || "application/octet-stream",
            },
            body: file,
        });
        const data = await res.json();
        if (!res.ok) {
            showComposerError(data.detail || "Upload failed.");
            els.fileInput.value = "";
            return;
        }
        setPendingAttachment(data);
        els.messageInput.focus();
    } catch {
        showComposerError("Network error while uploading file.");
    } finally {
        els.attachBtn.disabled =
            !state.socket || state.socket.readyState !== WebSocket.OPEN;
    }
});

els.messageForm.addEventListener("submit", (event) => {
    event.preventDefault();
    showComposerError("");
    const content = els.messageInput.value.trim();
    const attachment = state.pendingAttachment;
    if ((!content && !attachment) || !state.socket || state.socket.readyState !== WebSocket.OPEN) {
        return;
    }
    const payload = { type: "message", content };
    if (state.replyTarget) {
        payload.reply_to_id = state.replyTarget.id;
    }
    if (attachment) {
        payload.attachment_url = attachment.url;
        payload.attachment_name = attachment.name;
        payload.attachment_type = attachment.content_type;
    }
    state.socket.send(JSON.stringify(payload));
    els.messageInput.value = "";
    setReplyTarget(null);
    setPendingAttachment(null);
    clearTimeout(state.typingTimer);
    sendTypingState(false);
});

async function init() {
    const savedToken = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!savedToken) {
        setAuthMode("login");
        openAuthModal();
        return;
    }

    state.token = savedToken;
    try {
        const res = await fetch("/api/auth/me", {
            headers: { Authorization: `Bearer ${state.token}` },
        });
        if (!res.ok) {
            handleSignOut();
            return;
        }
        state.user = await res.json();
        renderCurrentUserCard();
        await loadWorkspace();
    } catch {
        handleSignOut("Could not reach server.");
    }
}

init();
