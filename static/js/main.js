/* ── Utility helpers ─────────────────────────────────────────────────────── */

/** Get value of input/select/textarea by id */
function val(id) {
  const el = document.getElementById(id);
  return el ? el.value.trim() : '';
}

/** Generic API POST */
async function api(url, body, method = 'POST') {
  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return await res.json();
  } catch (e) {
    return { success: false, message: 'Network error. Please try again.' };
  }
}

/** Generic fetch (GET / DELETE) */
async function fetchJSON(url, method = 'GET') {
  try {
    const res = await fetch(url, { method });
    return await res.json();
  } catch (e) {
    return { success: false, message: 'Network error.' };
  }
}

/** Show inline alert in #alertBox */
function showAlert(message, type = 'info') {
  const el = document.getElementById('alertBox');
  if (!el) return;
  const icons = { success: 'fa-check-circle', error: 'fa-exclamation-circle', info: 'fa-info-circle' };
  el.innerHTML = `<div class="alert alert-${type}"><i class="fas ${icons[type] || icons.info}"></i> ${message}</div>`;
  el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  if (type === 'success') setTimeout(() => { el.innerHTML = ''; }, 5000);
}

/** Toggle password visibility */
function togglePw(inputId, icon) {
  const input = document.getElementById(inputId);
  if (input.type === 'password') {
    input.type = 'text';
    icon.classList.replace('fa-eye', 'fa-eye-slash');
  } else {
    input.type = 'password';
    icon.classList.replace('fa-eye-slash', 'fa-eye');
  }
}

/* ── Navbar ──────────────────────────────────────────────────────────────── */

function toggleNav() {
  document.getElementById('navLinks').classList.toggle('open');
}

/* ── Auth state ──────────────────────────────────────────────────────────── */

async function initNavAuth() {
  const res = await fetchJSON('/api/me');
  const authEl = document.getElementById('navAuth');
  const bellEl = document.getElementById('navBell');

  if (res.success) {
    authEl.innerHTML = `
      <div style="display:flex;align-items:center;gap:0.5rem">
        <span style="color:rgba(255,255,255,0.75);font-size:0.88rem"><i class="fas fa-user-circle"></i> ${res.data.name}</span>
        ${res.data.role === 'admin' ? '<a href="/admin" style="color:#fde68a;font-size:0.85rem;padding:0.3rem 0.6rem;border-radius:4px;border:1px solid #fde68a"><i class="fas fa-shield-alt"></i> Admin</a>' : ''}
        <button onclick="doLogout()" class="btn btn-sm" style="background:rgba(255,255,255,0.1);color:white;border:none"><i class="fas fa-sign-out-alt"></i> Logout</button>
      </div>`;
    bellEl.style.display = 'block';
    updateCartBadge();
    updateNotifBadge();
  }
}

async function doLogout() {
  await api('/api/logout', {});
  location.href = '/';
}

/** Redirect to login if not authenticated (for protected pages) */
async function checkAuthRedirect() {
  const res = await fetchJSON('/api/me');
  if (!res.success) {
    location.href = '/login';
  }
}

/* ── Cart badge ──────────────────────────────────────────────────────────── */

async function updateCartBadge() {
  const res = await fetchJSON('/api/cart');
  const badge = document.getElementById('cartBadge');
  if (!badge) return;
  if (res.success && res.data && res.data.length) {
    const count = res.data.reduce((a, i) => a + i.quantity, 0);
    badge.textContent = count;
    badge.style.display = 'inline';
  } else {
    badge.textContent = '';
    badge.style.display = 'none';
  }
}

/* ── Notifications ───────────────────────────────────────────────────────── */

async function updateNotifBadge() {
  const res = await fetchJSON('/api/notifications');
  if (!res.success) return;
  const unread = (res.data || []).filter(n => !n.is_read).length;
  const badge = document.getElementById('notifBadge');
  if (!badge) return;
  if (unread > 0) { badge.textContent = unread; badge.style.display = 'inline'; }
  else { badge.textContent = ''; badge.style.display = 'none'; }
}

async function loadNotifications() {
  const panel = document.getElementById('notifPanel');
  panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
  if (panel.style.display === 'none') return;

  const res = await fetchJSON('/api/notifications');
  const list = document.getElementById('notifList');
  if (!res.success || !res.data || !res.data.length) {
    list.innerHTML = '<p style="padding:1rem;color:#888;text-align:center">No notifications</p>';
    return;
  }
  list.innerHTML = res.data.map(n => `
    <div class="notif-item ${n.is_read ? '' : 'unread'}">
      <span>${n.message}</span>
      <small>${n.created_at}</small>
    </div>`).join('');
  // Mark all as read
  await api('/api/notifications/read', {});
  const badge = document.getElementById('notifBadge');
  if (badge) { badge.textContent = ''; badge.style.display = 'none'; }
}

function closeNotif() {
  document.getElementById('notifPanel').style.display = 'none';
}

// Close notif panel when clicking outside
document.addEventListener('click', e => {
  const panel = document.getElementById('notifPanel');
  if (!panel) return;
  const bell = document.querySelector('.nav-bell');
  if (panel.style.display === 'block' && !panel.contains(e.target) && (!bell || !bell.contains(e.target))) {
    panel.style.display = 'none';
  }
});

/* ── Chatbot ─────────────────────────────────────────────────────────────── */

function toggleChat() {
  const win = document.getElementById('chatbotWindow');
  win.style.display = win.style.display === 'none' ? 'flex' : 'none';
  win.style.flexDirection = 'column';
  if (win.style.display === 'flex') {
    document.getElementById('chatInput').focus();
  }
}

async function sendChat() {
  const input = document.getElementById('chatInput');
  const msg = input.value.trim();
  if (!msg) return;
  input.value = '';
  appendChatMsg(msg, 'user');
  const res = await api('/api/chatbot', { message: msg });
  appendChatMsg(res.data ? res.data.reply : 'Sorry, something went wrong.', 'bot');
}

function appendChatMsg(text, sender) {
  const msgs = document.getElementById('chatMessages');
  const div = document.createElement('div');
  div.className = `chat-msg ${sender === 'bot' ? 'bot-msg' : 'user-msg'}`;
  div.textContent = text;
  msgs.appendChild(div);
  msgs.scrollTop = msgs.scrollHeight;
}

/* ── Init ────────────────────────────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
  initNavAuth();
});
