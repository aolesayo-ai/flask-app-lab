"""ЛР10: REST API.

Принципи REST:
  * ресурс визначає URL (/posts/5, /posts/5/comments), а дію — HTTP-метод:
      GET — отримати, POST — створити, PUT — змінити, DELETE — видалити;
  * дані передаються у форматі JSON;
  * результат повідомляє код стану HTTP: 200 OK, 201 Created, 204 No Content,
    400 Bad Request, 401 Unauthorized, 403 Forbidden, 404 Not Found.

Автентифікація — та сама сесія Flask-Login, що й на сайті. Запити, що змінюють дані
(POST/PUT/DELETE), мають містити CSRF-токен у заголовку X-CSRFToken (його додає app.js).
"""
from functools import wraps

from flask import current_app, jsonify, request, url_for
from flask_login import current_user
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.exceptions import HTTPException

from app import db
from app.notifications.models import KIND_COMMENT, KIND_FOLLOW, KIND_LIKE, Notification, notify
from app.posts.models import CATEGORIES, Comment, Post
from app.users.models import User
from app.utils.text import sanitize_html

from . import api_bp


# ---------------- допоміжне ----------------

def error(status, message):
    """Єдиний формат помилки: {"error": {"status": 404, "message": "..."}}."""
    response = jsonify({'error': {'status': status, 'message': message}})
    response.status_code = status
    return response


def handle_http_error(exc):
    """Будь-яка HTTP-помилка всередині /api повертається як JSON, а не HTML-сторінка."""
    return error(exc.code, exc.description)


# Реєструємо саме за КОДАМИ: Flask спершу шукає обробник за кодом помилки в усьому застосунку
# (а там є HTML-обробник 404), і лише потім — за класом винятку. Обробник блюпринта за кодом
# має пріоритет над обробником застосунку за тим самим кодом.
for _code in (400, 401, 403, 404, 405, 409, 413, 415, 500):
    api_bp.register_error_handler(_code, handle_http_error)
api_bp.register_error_handler(HTTPException, handle_http_error)


def api_login_required(view):
    """Як @login_required, але замість перенаправлення на сторінку входу повертає JSON 401."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return error(401, 'Потрібно увійти в систему.')
        return view(*args, **kwargs)
    return wrapper


def user_to_dict(user):
    return {
        'id': user.id, 'username': user.username, 'full_name': user.full_name,
        'bio': user.bio, 'location': user.location,
        'avatar': url_for('users.static', filename=f'avatars/{user.avatar}', _external=True) if user.avatar else None,
        'followers': len(user.followers), 'following': len(user.following), 'posts': len(user.posts),
        'url': url_for('users.profile_page', username=user.username, _external=True),
    }


def post_to_dict(post, full=False):
    data = {
        'id': post.id, 'title': post.title, 'category': post.category,
        'excerpt': post.excerpt,
        'author': post.user.username if post.user else None,
        'posted': post.posted.isoformat() if post.posted else None,
        'tags': [tag.name for tag in post.tags],
        'likes': post.like_count, 'liked': post.is_liked_by(current_user),
        'saved': post.is_saved_by(current_user),
        'comments': len(post.comments),
        'image': url_for('posts.static', filename=f'uploads/{post.image}', _external=True) if post.image else None,
        'url': url_for('posts.detail_post', id=post.id, _external=True),
    }
    if full:
        data['content'] = post.content
    return data


def comment_to_dict(comment):
    return {
        'id': comment.id, 'body': comment.body, 'author': comment.user.username,
        'parent_id': comment.parent_id,
        'created_at': comment.created_at.isoformat() if comment.created_at else None,
    }


def get_json():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None
    return data


# ---------------- пости ----------------

@api_bp.get('/posts')
def list_posts():
    """GET /api/v1/posts?page=1 — список видимих постів з пагінацією."""
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', current_app.config['POSTS_PER_PAGE'], type=int), 50)
    stmt = (db.select(Post)
            .options(joinedload(Post.user), selectinload(Post.tags), selectinload(Post.liked_by),
                     selectinload(Post.comments))
            .where(Post.is_active.is_(True))
            .order_by(Post.posted.desc()))
    pagination = db.paginate(stmt, page=page, per_page=per_page, error_out=False)
    return jsonify({
        'items': [post_to_dict(p) for p in pagination.items],
        'page': pagination.page, 'pages': pagination.pages, 'total': pagination.total,
        'has_next': pagination.has_next, 'has_prev': pagination.has_prev,
    })


@api_bp.get('/posts/<int:id>')
def get_post(id):
    post = db.get_or_404(Post, id)
    return jsonify(post_to_dict(post, full=True))


@api_bp.post('/posts')
@api_login_required
def create_post():
    """POST /api/v1/posts — створити пост. Тіло: {"title": "...", "content": "...", "category": "tech"}."""
    data = get_json()
    if data is None:
        return error(400, 'Очікується JSON-об\'єкт.')
    title = str(data.get('title', '')).strip()
    content = sanitize_html(str(data.get('content', '')))
    category = data.get('category', 'other')
    if not 3 <= len(title) <= 150:
        return error(400, 'Заголовок: від 3 до 150 символів.')
    if not content.strip():
        return error(400, 'Текст поста не може бути порожнім.')
    if category not in CATEGORIES:
        return error(400, f'Категорія має бути однією з: {", ".join(CATEGORIES)}.')
    post = Post(title=title, content=content, category=category, user=current_user)
    db.session.add(post)
    db.session.commit()
    current_app.logger.info('API: %s створив пост #%s', current_user.username, post.id)
    response = jsonify(post_to_dict(post, full=True))
    response.status_code = 201                                   # 201 Created
    response.headers['Location'] = url_for('api.get_post', id=post.id)
    return response


@api_bp.put('/posts/<int:id>')
@api_login_required
def update_post(id):
    post = db.get_or_404(Post, id)
    if not current_user.can_modify(post):
        return error(403, 'Редагувати пост може лише автор або адміністратор.')
    data = get_json()
    if data is None:
        return error(400, 'Очікується JSON-об\'єкт.')
    if 'title' in data:
        title = str(data['title']).strip()
        if not 3 <= len(title) <= 150:
            return error(400, 'Заголовок: від 3 до 150 символів.')
        post.title = title
    if 'content' in data:
        post.content = sanitize_html(str(data['content']))
    if 'category' in data:
        if data['category'] not in CATEGORIES:
            return error(400, 'Невідома категорія.')
        post.category = data['category']
    db.session.commit()
    return jsonify(post_to_dict(post, full=True))


@api_bp.delete('/posts/<int:id>')
@api_login_required
def delete_post(id):
    post = db.get_or_404(Post, id)
    if not current_user.can_modify(post):
        return error(403, 'Видалити пост може лише автор або адміністратор.')
    db.session.delete(post)
    db.session.commit()
    return '', 204                                               # 204 No Content


# ---------------- лайки ----------------

@api_bp.post('/posts/<int:id>/like')
@api_login_required
def like_post(id):
    """Поставити лайк. Повторний лайк нічого не змінює (ідемпотентність)."""
    post = db.get_or_404(Post, id)
    if current_user not in post.liked_by:
        post.liked_by.append(current_user)
        notify(post.user, current_user, KIND_LIKE,
               f'{current_user.username} вподобав(-ла) ваш пост «{post.title}»',
               link=url_for('posts.detail_post', id=post.id))
        db.session.commit()
    return jsonify({'liked': True, 'likes': post.like_count})


@api_bp.delete('/posts/<int:id>/like')
@api_login_required
def unlike_post(id):
    post = db.get_or_404(Post, id)
    if current_user in post.liked_by:
        post.liked_by.remove(current_user)
        db.session.commit()
    return jsonify({'liked': False, 'likes': post.like_count})


# ---------------- коментарі ----------------

@api_bp.get('/posts/<int:id>/comments')
def list_comments(id):
    post = db.get_or_404(Post, id)
    return jsonify({'items': [comment_to_dict(c) for c in post.comments]})


@api_bp.post('/posts/<int:id>/comments')
@api_login_required
def add_comment(id):
    post = db.get_or_404(Post, id)
    data = get_json()
    body = str((data or {}).get('body', '')).strip()
    if not 1 <= len(body) <= 2000:
        return error(400, 'Коментар: від 1 до 2000 символів.')
    comment = Comment(body=body, post=post, user=current_user)
    db.session.add(comment)
    notify(post.user, current_user, KIND_COMMENT,
           f'{current_user.username} прокоментував(-ла) ваш пост «{post.title}»',
           link=url_for('posts.detail_post', id=post.id) + '#comments',
           email_template='new_comment', post=post, comment=comment)
    db.session.commit()
    response = jsonify(comment_to_dict(comment))
    response.status_code = 201
    return response


# ---------------- користувачі й підписки ----------------

@api_bp.get('/users/<username>')
def get_user(username):
    user = db.first_or_404(db.select(User).where(User.username == username))
    return jsonify(user_to_dict(user))


@api_bp.post('/users/<username>/follow')
@api_login_required
def follow(username):
    user = db.first_or_404(db.select(User).where(User.username == username))
    if user.id == current_user.id:
        return error(400, 'Не можна підписатися на самого себе.')
    if current_user.follow(user):
        notify(user, current_user, KIND_FOLLOW, f'{current_user.username} підписався(-лась) на вас',
               link=url_for('users.profile_page', username=current_user.username),
               email_template='new_follower')
        db.session.commit()
        current_app.logger.info('%s підписався на %s', current_user.username, user.username)
    return jsonify({'following': True, 'followers': len(user.followers)})


@api_bp.delete('/users/<username>/follow')
@api_login_required
def unfollow(username):
    user = db.first_or_404(db.select(User).where(User.username == username))
    if current_user.unfollow(user):
        db.session.commit()
    return jsonify({'following': False, 'followers': len(user.followers)})


# ---------------- сповіщення ----------------

@api_bp.get('/notifications')
@api_login_required
def list_notifications():
    only_unread = request.args.get('unread') == '1'
    stmt = db.select(Notification).where(Notification.recipient_id == current_user.id)
    if only_unread:
        stmt = stmt.where(Notification.is_read.is_(False))
    items = db.session.scalars(stmt.order_by(Notification.created_at.desc()).limit(20)).all()
    return jsonify({'items': [n.to_dict() for n in items]})


@api_bp.post('/notifications/read')
@api_login_required
def read_notifications():
    """Позначити всі сповіщення прочитаними."""
    db.session.execute(
        db.update(Notification)
        .where(Notification.recipient_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True))
    db.session.commit()
    return jsonify({'unread': 0})


# ---------------- ЛР10: обране ----------------

@api_bp.post('/posts/<int:id>/bookmark')
@api_login_required
def bookmark_post(id):
    """Зберегти пост в обране."""
    post = db.get_or_404(Post, id)
    if post not in current_user.saved_posts:
        current_user.saved_posts.append(post)
        db.session.commit()
    return jsonify({'saved': True})


@api_bp.delete('/posts/<int:id>/bookmark')
@api_login_required
def unbookmark_post(id):
    post = db.get_or_404(Post, id)
    if post in current_user.saved_posts:
        current_user.saved_posts.remove(post)
        db.session.commit()
    return jsonify({'saved': False})


# ---------------- ЛР10: особисті повідомлення ----------------

@api_bp.get('/messages/<username>')
@api_login_required
def get_messages(username):
    """Історія діалогу з користувачем."""
    from app.messages.models import conversation_stmt
    partner = db.first_or_404(db.select(User).where(User.username == username))
    items = db.session.scalars(conversation_stmt(current_user.id, partner.id)).all()
    return jsonify({'items': [m.to_dict() for m in items]})


@api_bp.post('/messages/<username>')
@api_login_required
def post_message(username):
    """Надіслати повідомлення. Тіло: {"body": "..."}; доставляється отримувачу миттєво через WebSocket."""
    from app.messages.models import send_message
    partner = db.first_or_404(db.select(User).where(User.username == username))
    if partner.id == current_user.id:
        return error(400, 'Не можна написати самому собі.')
    if not partner.can_receive_message_from(current_user):
        return error(403, 'Користувач приймає повідомлення лише від тих, на кого підписаний.')
    body = str((get_json() or {}).get('body', '')).strip()
    if not 1 <= len(body) <= 2000:
        return error(400, 'Повідомлення: від 1 до 2000 символів.')
    message = send_message(current_user, partner, body)
    response = jsonify(message.to_dict())
    response.status_code = 201
    return response


# ---------------- ЛР10: документація API (OpenAPI / Swagger) ----------------

@api_bp.get('/openapi.json')
def openapi_spec():
    """Специфікація API у форматі OpenAPI 3 (її читає Swagger UI)."""
    from .openapi import build_spec
    return jsonify(build_spec())


def swagger_ui():
    """Сторінка Swagger UI (/api/docs): інтерактивна документація й тестування API."""
    from flask import render_template
    return render_template('swagger.html')
