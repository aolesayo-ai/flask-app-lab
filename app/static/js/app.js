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
