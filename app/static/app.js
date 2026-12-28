const TOKEN_STORAGE_KEY = "chatapp_token";

const state = {
    token: "",
    user: null,
    authMode: "login",
    rooms: [],
    dms: [],
    activeRoom: null,
    socket: null,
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
    signOutBtn: document.getElementById("sign-out-btn"),
    activeRoomName: document.getElementById("active-room-name"),
    activeRoomDescription: document.getElementById("active-room-description"),
    connectionStatus: document.getElementById("connection-status"),
    messages: document.getElementById("messages"),
    typingIndicator: document.getElementById("typing-indicator"),
    messageForm: document.getElementById("message-form"),
    messageInput: document.getElementById("message-input"),
    sendBtn: document.getElementById("send-btn"),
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

function handleSignOut(notice = "") {
    closeSocket();
    state.token = "";
    state.user = null;
    state.rooms = [];
    state.dms = [];
    state.activeRoom = null;
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    els.currentUsername.textContent = "Not signed in";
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
        button.textContent = `# ${room.name}`;
        button.addEventListener("click", () => selectRoom(room));
        li.appendChild(button);
        els.roomList.appendChild(li);
    }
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
        button.textContent = `@ ${dm.other_user.username}`;
        button.addEventListener("click", () => selectRoom(dm));
        li.appendChild(button);
        els.dmList.appendChild(li);
    }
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

function appendMessage(message) {
    clearEmptyState();

    const row = document.createElement("div");
    row.className = "message-row";
    if (state.user && message.sender === state.user.username) {
        row.classList.add("own");
    }

    const meta = document.createElement("div");
    meta.className = "message-meta";

    const sender = document.createElement("span");
    sender.className = "message-sender";
    sender.textContent = message.sender;

    const time = document.createElement("span");
    time.className = "message-time";
    time.textContent = formatTime(message.created_at);

    meta.appendChild(sender);
    meta.appendChild(time);

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    bubble.textContent = message.content;

    row.appendChild(meta);
    row.appendChild(bubble);
    els.messages.appendChild(row);
    scrollToBottom();
}

function appendSystemNotice(text) {
    clearEmptyState();
    const notice = document.createElement("div");
    notice.className = "system-event";
    notice.textContent = text;
    els.messages.appendChild(notice);
    scrollToBottom();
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
            appendMessage(payload.message);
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

async function loadHistory(room) {
    els.messages.innerHTML = "";
    try {
        const res = await apiFetch(`/api/rooms/${room.id}/messages?limit=100`);
        if (!res.ok) throw new Error("Failed to load messages");
        const messages = await res.json();
        if (messages.length === 0) {
            const empty = document.createElement("p");
            empty.className = "empty-state";
            empty.textContent = `No messages in ${getRoomLabel(room)} yet. Say hello!`;
            els.messages.appendChild(empty);
        } else {
            for (const msg of messages) {
                appendMessage(msg);
            }
        }
    } catch {
        appendSystemNotice("Could not load message history.");
    }
}

async function selectRoom(room) {
    state.activeRoom = room;
    els.activeRoomName.textContent = getRoomLabel(room);
    els.activeRoomDescription.textContent = room.is_dm && room.other_user
        ? `Private direct message with @${room.other_user.username}`
        : room.description || `Chatting in #${room.name}`;
    renderRooms();
    renderDms();
    await loadHistory(room);
    if (state.token && state.user) {
        connectWebSocket(room);
    }
}

async function loadUsersDirectory() {
    try {
        const res = await apiFetch("/api/users");
        if (!res.ok) return;
        const users = await res.json();
        els.usersDatalist.innerHTML = "";
        for (const user of users) {
            if (state.user && user.id === state.user.id) continue;
            const option = document.createElement("option");
            option.value = user.username;
            els.usersDatalist.appendChild(option);
        }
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
        els.currentUsername.textContent = state.user.username;
        closeAuthModal();
        await loadWorkspace();
    } catch {
        showAuthError("Network error while contacting server.");
    }
});

els.signOutBtn.addEventListener("click", () => handleSignOut());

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

els.messageForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const content = els.messageInput.value.trim();
    if (!content || !state.socket || state.socket.readyState !== WebSocket.OPEN) {
        return;
    }
    state.socket.send(JSON.stringify({ type: "message", content }));
    els.messageInput.value = "";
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
        els.currentUsername.textContent = state.user.username;
        await loadWorkspace();
    } catch {
        handleSignOut("Could not reach server.");
    }
}

init();
