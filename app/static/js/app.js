/*
 * ЛР10: асинхронна взаємодія з REST API (Fetch API) без перезавантаження сторінки.
 *   - кнопка «лайк»          -> POST/DELETE /api/v1/posts/<id>/like
 *   - кнопка «підписатися»   -> POST/DELETE /api/v1/users/<username>/follow
 *   - «прочитати всі»        -> POST /api/v1/notifications/read
 * CSRF-токен береться з <meta name="csrf-token"> і передається в заголовку X-CSRFToken.
 */
(function () {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

  async function api(method, url) {
    const response = await fetch(url, {
      method,
      headers: { 'X-CSRFToken': csrfToken, 'Accept': 'application/json' },
      credentials: 'same-origin',
    });
    if (response.status === 401) {               // не увійшли — ведемо на сторінку входу
      window.location.href = '/users/login?next=' + encodeURIComponent(window.location.pathname);
      return null;
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data?.error?.message || 'Помилка запиту');
    }
    return data;
  }

  function toast(message) {
    const box = document.createElement('div');
    box.className = 'alert alert-danger position-fixed bottom-0 end-0 m-3 shadow';
    box.style.zIndex = 2000;
    box.textContent = message;
    document.body.appendChild(box);
    setTimeout(() => box.remove(), 3500);
  }

  // ---------- лайки ----------
  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('.like-btn');
    if (!btn) return;
    event.preventDefault();
    const liked = btn.classList.contains('liked');
    btn.disabled = true;
    try {
      const data = await api(liked ? 'DELETE' : 'POST', `/api/v1/posts/${btn.dataset.postId}/like`);
      if (data) {
        btn.classList.toggle('liked', data.liked);
        btn.querySelector('.like-icon').textContent = data.liked ? '❤️' : '🤍';
        btn.querySelector('.like-count').textContent = data.likes;
        btn.title = data.liked ? 'Прибрати лайк' : 'Подобається';
      }
    } catch (e) { toast(e.message); }
    btn.disabled = false;
  });

  // ---------- підписки ----------
  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('.follow-btn');
    if (!btn) return;
    event.preventDefault();
    const following = btn.dataset.following === '1';
    btn.disabled = true;
    try {
      const data = await api(following ? 'DELETE' : 'POST', `/api/v1/users/${btn.dataset.username}/follow`);
      if (data) {
        btn.dataset.following = data.following ? '1' : '0';
        btn.textContent = data.following ? 'Ви підписані ✓' : '+ Підписатися';
        btn.classList.toggle('btn-primary', !data.following);
        btn.classList.toggle('btn-outline-secondary', data.following);
        const counter = document.querySelector(`[data-followers-of="${btn.dataset.username}"]`);
        if (counter) counter.textContent = data.followers;
      }
    } catch (e) { toast(e.message); }
    btn.disabled = false;
  });

  // ---------- сповіщення: «позначити всі прочитаними» ----------
  const readAll = document.getElementById('mark-all-read');
  if (readAll) {
    readAll.addEventListener('click', async () => {
      try {
        await api('POST', '/api/v1/notifications/read');
        document.querySelectorAll('.notif-item.unread').forEach((el) => el.classList.remove('unread'));
        document.querySelectorAll('.notif-badge').forEach((el) => el.remove());
        readAll.remove();
      } catch (e) { toast(e.message); }
    });
  }

  // ---------- кнопка «Відповісти» під коментарем ----------
  document.addEventListener('click', (event) => {
    const btn = event.target.closest('.reply-btn');
    if (!btn) return;
    event.preventDefault();
    const form = document.getElementById(`reply-form-${btn.dataset.commentId}`);
    if (form) {
      form.classList.toggle('d-none');
      form.querySelector('textarea')?.focus();
    }
  });
})();

/*
 * ЛР10: обране, чат і події в реальному часі (Socket.IO / WebSocket).
 */
(function () {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

  async function apiJson(method, url, body) {
    const response = await fetch(url, {
      method,
      headers: { 'X-CSRFToken': csrfToken, 'Accept': 'application/json', 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data?.error?.message || 'Помилка запиту');
    return data;
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // спливаюче повідомлення в кутку екрана
  function showToast(html, href) {
    const box = document.createElement(href ? 'a' : 'div');
    if (href) box.href = href;
    box.className = 'live-toast shadow';
    box.innerHTML = html;
    document.body.appendChild(box);
    setTimeout(() => box.classList.add('show'), 10);
    setTimeout(() => { box.classList.remove('show'); setTimeout(() => box.remove(), 400); }, 5000);
  }

  function setBadge(selector, count) {
    document.querySelectorAll(selector).forEach((link) => {
      let badge = link.querySelector('.notif-badge');
      if (!count) { badge?.remove(); return; }
      if (!badge) {
        badge = document.createElement('span');
        badge.className = 'badge rounded-pill bg-danger notif-badge';
        link.appendChild(badge);
      }
      badge.textContent = count;
    });
  }

  // ---------- обране (закладки) ----------
  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('.bookmark-btn');
    if (!btn) return;
    event.preventDefault();
    const saved = btn.classList.contains('saved');
    btn.disabled = true;
    try {
      const data = await apiJson(saved ? 'DELETE' : 'POST', `/api/v1/posts/${btn.dataset.postId}/bookmark`);
      btn.classList.toggle('saved', data.saved);
      btn.title = data.saved ? 'Прибрати з обраного' : 'Зберегти в обране';
      btn.querySelector('i').className = data.saved ? 'fas fa-bookmark' : 'far fa-bookmark';
    } catch (e) {
      if (e.message.includes('увійти')) window.location.href = '/users/login?next=' + encodeURIComponent(location.pathname);
    }
    btn.disabled = false;
  });

  // ---------- чат ----------
  const chat = document.querySelector('.chat-box');
  const chatMessages = document.getElementById('chat-messages');

  const shownIds = new Set();      // id вже показаних повідомлень — щоб не було дублікатів
  function appendMessage(msg, mine) {
    if (!chatMessages || shownIds.has(msg.id)) return;
    shownIds.add(msg.id);
    document.getElementById('chat-empty')?.remove();
    const el = document.createElement('div');
    el.className = `chat-msg ${mine ? 'mine' : 'theirs'}`;
    el.innerHTML = `<div class="chat-bubble">${escapeHtml(msg.body)}</div><div class="chat-time">${escapeHtml(msg.created_at || '')}</div>`;
    chatMessages.insertBefore(el, document.getElementById('bottom'));
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  if (chatMessages) chatMessages.scrollTop = chatMessages.scrollHeight;

  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  if (chat && chatForm && chatInput) {
    // надсилання без перезавантаження сторінки (REST API); якщо щось не так — звичайна відправка форми
    chatForm.addEventListener('submit', async (event) => {
      const body = chatInput.value.trim();
      if (!body) { event.preventDefault(); return; }
      event.preventDefault();
      try {
        const msg = await apiJson('POST', `/api/v1/messages/${chat.dataset.chatPartner}`, { body });
        appendMessage(msg, true);
        chatInput.value = '';
      } catch (e) {
        showToast(`⚠️ ${escapeHtml(e.message)}`);
      }
    });
    chatInput.addEventListener('keydown', (event) => {      // Enter — надіслати, Shift+Enter — новий рядок
      if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); chatForm.requestSubmit(); }
    });
  }

  // ---------- реальний час ----------
  if (typeof io === 'undefined' || !document.body.dataset.userId) return;
  const socket = io({ transports: ['websocket', 'polling'] });

  socket.on('connect', () => document.getElementById('live-badge')?.classList.remove('d-none'));
  socket.on('disconnect', () => document.getElementById('live-badge')?.classList.add('d-none'));

  // нове сповіщення: оновлюємо дзвіночок і показуємо спливаюче повідомлення
  socket.on('notification', (data) => {
    setBadge('.notif-bell', data.unread);
    showToast(`<span class="me-2">${data.icon}</span>${escapeHtml(data.message)}`, data.open_url);
  });

  // нове особисте повідомлення
  socket.on('message', (msg) => {
    const me = document.body.dataset.username;
    const mine = msg.sender === me;
    if (chat && (msg.sender === chat.dataset.chatPartner || (mine && msg.recipient === chat.dataset.chatPartner))) {
      // ми зараз у цьому чаті: додаємо повідомлення одразу (своє — якщо надіслане з іншої вкладки)
      appendMessage(msg, mine);
      if (!mine) fetch(`/messages/${encodeURIComponent(msg.sender)}`, { credentials: 'same-origin' });  // прочитано
      return;
    }
    if (!mine) {
      setBadge('.msg-link', msg.unread);
      showToast(`✉️ <b>${escapeHtml(msg.sender)}</b>: ${escapeHtml(msg.body.slice(0, 80))}`,
                `/messages/${encodeURIComponent(msg.sender)}`);
    }
  });

  // «друкує…»
  const indicator = document.getElementById('typing-indicator');
  let typingTimer;
  socket.on('typing', (data) => {
    if (!indicator || !chat || data.from !== chat.dataset.chatPartner) return;
    indicator.textContent = 'друкує…';
    clearTimeout(typingTimer);
    typingTimer = setTimeout(() => { indicator.textContent = '@' + chat.dataset.chatPartner; }, 2000);
  });
  let lastTyping = 0;
  chatInput?.addEventListener('input', () => {
    if (Date.now() - lastTyping > 1500) {
      socket.emit('typing', { to: chat.dataset.partnerId });
      lastTyping = Date.now();
    }
  });
})();
