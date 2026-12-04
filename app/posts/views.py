import os
from datetime import datetime, timedelta
import re

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from markupsafe import Markup, escape
# ЛР8 п.13: «жадібне» завантаження зв'язків — без проблеми N+1
from sqlalchemy.orm import joinedload, selectinload

from app import db
from app.notifications.models import KIND_COMMENT, KIND_REPLY, notify
from app.users.models import User, bookmarks, followers
from app.utils.decorators import check_owner_or_admin
from app.utils.text import sanitize_html
from app.utils.uploads import InvalidImageError, delete_file, save_image

from . import post_bp
from .forms import CATEGORY_LABELS, CommentForm, DeleteForm, PostForm
from .models import Comment, Post, Tag, post_likes, post_tags


@post_bp.app_template_filter('post_category')
def post_category_label(value):
    return CATEGORY_LABELS.get(value, value or '—')


@post_bp.app_template_filter('render_content')
def render_content(content):
    """ЛР10: безпечний вивід тексту поста як HTML.

    Новий вміст із CKEditor уже очищений під час збереження, але старі пости (ЛР6-9) зберігались
    як звичайний текст без перевірки. Тому очищаємо ще й під час показу (другий рівень захисту від XSS),
    а звичайний текст перетворюємо на абзаци.
    """
    content = content or ''
    if not re.search(r'<[a-zA-Z][^>]*>', content):        # звичайний текст без тегів
        paragraphs = [escape(p).replace('\n', Markup('<br>')) for p in content.split('\n\n') if p.strip()]
        return Markup(''.join(Markup('<p>{}</p>').format(p) for p in paragraphs))
    return Markup(sanitize_html(content))


def upload_folder():
    """Папка для картинок постів: app/posts/static/uploads (або POST_UPLOAD_FOLDER з конфігурації)."""
    return current_app.config.get('POST_UPLOAD_FOLDER') or os.path.join(post_bp.static_folder, 'uploads')


@post_bp.app_template_global()
def post_image_url(post):
    """URL картинки поста: завантажена користувачем або стандартна за категорією."""
    if post.image and os.path.isfile(os.path.join(upload_folder(), post.image)):
        return url_for('posts.static', filename=f'uploads/{post.image}')
    name = post.category if post.category in CATEGORY_LABELS else 'default'
    return url_for('posts.static', filename=f'img/{name}.jpg')


def posts_query():
    """Базовий запит видимих постів з усіма зв'язками, потрібними карткам (2-4 SQL-запити замість N+1)."""
    return (db.select(Post)
            .options(joinedload(Post.user), selectinload(Post.tags),
                     selectinload(Post.liked_by), selectinload(Post.comments), selectinload(Post.saved_by))
            .where(Post.is_active.is_(True))
            .order_by(Post.posted.desc(), Post.id.desc()))


def paginate(stmt):
    page = request.args.get('page', 1, type=int)
    return db.paginate(stmt, page=page, per_page=current_app.config['POSTS_PER_PAGE'], error_out=False)


def _parse_new_tags(raw):
    """'Flask, #python ,  ' -> ['flask', 'python'] (без дублікатів, лише літери/цифри/_/-)."""
    names = []
    for part in (raw or '').split(','):
        name = re.sub(r'[^\w\-]', '', part.strip().lstrip('#').lower())[:50]
        if name and name not in names:
            names.append(name)
    return names


def _fill_post(post, form):
    """Переносить дані з форми в пост (populate_obj не підходить через теги та картинку)."""
    post.title = form.title.data.strip()
    post.content = sanitize_html(form.content.data)     # ЛР10: захист від XSS
    post.category = form.category.data
    post.is_active = form.enabled.data
    post.posted = form.publish_date.data

    # теги: вибрані галочками + нові з текстового поля
    selected = form.tags.data or []
    tags = db.session.scalars(db.select(Tag).where(Tag.id.in_(selected))).all() if selected else []
    for name in _parse_new_tags(form.new_tags.data):
        tag = db.session.scalar(db.select(Tag).where(Tag.name == name)) or Tag(name=name)
        if tag not in tags:
            tags.append(tag)
    post.tags = tags

    # картинка
    if form.remove_image.data and post.image:
        delete_file(upload_folder(), post.image)
        post.image = None
    file = form.image.data
    if file and getattr(file, 'filename', ''):
        new_name = save_image(file, upload_folder(), max_size=(1200, 900))
        delete_file(upload_folder(), post.image)
        post.image = new_name


# ---------- Read ----------

@post_bp.route('')
def all_posts():
    """Усі пости з пагінацією; ?tag=flask — фільтр за хештегом."""
    stmt = posts_query()
    tag_name = request.args.get('tag', '').strip().lower()
    if tag_name:
        stmt = stmt.where(Post.tags.any(Tag.name == tag_name))
    return render_template('posts/posts.html', pagination=paginate(stmt), tag_name=tag_name,
                           heading=f'#{tag_name}' if tag_name else 'Усі пости', title='Пости')


@post_bp.route('/feed')
@login_required
def feed():
    """ЛР10: персоналізована стрічка — пости тих, на кого я підписана, і мої власні."""
    followed_ids = db.select(followers.c.followed_id).where(followers.c.follower_id == current_user.id)
    stmt = posts_query().where(
        db.or_(Post.user_id.in_(followed_ids), Post.user_id == current_user.id))
    pagination = paginate(stmt)
    # підказка «кого почитати», якщо стрічка порожня або підписок мало
    suggestions = db.session.scalars(
        db.select(User).where(User.id != current_user.id, User.id.not_in(followed_ids))
        .order_by(db.func.random()).limit(4)).all()
    return render_template('posts/feed.html', pagination=pagination, suggestions=suggestions,
                           popular=popular_posts(exclude_user=current_user), title='Моя стрічка')


# ---------- ЛР10: рекомендації публікацій ----------

def popular_posts(limit=5, exclude_user=None):
    """«Популярне»: найбільше лайків за останні 30 днів; без власних і вже лайкнутих постів."""
    likes = db.func.count(post_likes.c.user_id)
    stmt = (db.select(Post)
            .outerjoin(post_likes, post_likes.c.post_id == Post.id)
            .where(Post.is_active.is_(True), Post.posted >= datetime.utcnow() - timedelta(days=30))
            .group_by(Post.id)
            .order_by(likes.desc(), Post.posted.desc())
            .limit(limit))
    if exclude_user is not None:
        liked_ids = db.select(post_likes.c.post_id).where(post_likes.c.user_id == exclude_user.id)
        stmt = stmt.where(Post.user_id != exclude_user.id, Post.id.not_in(liked_ids))
    return db.session.scalars(stmt).all()


def related_posts(post, limit=3):
    """«Схожі пости»: найбільше спільних тегів, далі — та сама категорія."""
    tag_ids = [t.id for t in post.tags]
    common = db.func.count(post_tags.c.tag_id)
    stmt = (db.select(Post)
            .outerjoin(post_tags, db.and_(post_tags.c.post_id == Post.id, post_tags.c.tag_id.in_(tag_ids or [0])))
            .where(Post.id != post.id, Post.is_active.is_(True))
            .group_by(Post.id)
            .order_by(common.desc(), (Post.category == post.category).desc(), Post.posted.desc())
            .limit(limit))
    return db.session.scalars(stmt).all()


@post_bp.route('/saved')
@login_required
def saved():
    """ЛР10: збережені («обрані») пости, нові закладки зверху."""
    stmt = (posts_query().join(bookmarks, bookmarks.c.post_id == Post.id)
            .where(bookmarks.c.user_id == current_user.id)
            .order_by(None).order_by(bookmarks.c.created_at.desc(), Post.id.desc()))
    return render_template('posts/saved.html', pagination=paginate(stmt), title='Збережене')


@post_bp.route('/<int:id>')
def detail_post(id):
    post = db.get_or_404(Post, id)
    if not post.is_active and not (current_user.is_authenticated and current_user.can_modify(post)):
        abort(404)   # приховані пости бачить лише автор і адмін
    top_comments = [c for c in post.comments if c.parent_id is None]
    return render_template('posts/detail_post.html', post=post, comments=top_comments,
                           comment_form=CommentForm(), delete_form=DeleteForm(),
                           related=related_posts(post), title=post.title)


# ---------- Create ----------

@post_bp.route('/create', methods=['GET', 'POST'])
@login_required
def add_post():
    form = PostForm()
    if form.validate_on_submit():
        post = Post(user=current_user)           # ЛР10: автор — той, хто увійшов
        try:
            _fill_post(post, form)
        except InvalidImageError as exc:
            form.image.errors.append(str(exc))
        else:
            db.session.add(post)
            db.session.commit()
            current_app.logger.info('%s створив пост #%s', current_user.username, post.id)
            flash('Post added successfully', 'success')
            return redirect(url_for('posts.detail_post', id=post.id))  # PRG

    if form.is_submitted():
        flash('Пост не збережено: виправте помилки у формі.', 'error')
    return render_template('posts/add_post.html', form=form, title='Новий пост', post=None)


# ---------- Update ----------

@post_bp.route('/<int:id>/update', methods=['GET', 'POST'])
@login_required
def edit_post(id):
    post = db.get_or_404(Post, id)
    check_owner_or_admin(post)                   # ЛР10: чужий пост — 403
    form = PostForm(obj=post)

    if form.validate_on_submit():
        try:
            _fill_post(post, form)
        except InvalidImageError as exc:
            form.image.errors.append(str(exc))
        else:
            db.session.commit()
            flash('Post updated successfully', 'success')
            return redirect(url_for('posts.detail_post', id=post.id))

    if not form.is_submitted():
        form.publish_date.data = post.posted
        form.enabled.data = post.is_active
        form.tags.data = [tag.id for tag in post.tags]
    else:
        flash('Зміни не збережено: виправте помилки у формі.', 'error')
    return render_template('posts/add_post.html', form=form, title='Редагування поста', post=post)


# ---------- Delete ----------

@post_bp.route('/<int:id>/delete', methods=['GET', 'POST'])
@login_required
def delete_post(id):
    post = db.get_or_404(Post, id)
    check_owner_or_admin(post)
    form = DeleteForm()

    if form.validate_on_submit():
        delete_file(upload_folder(), post.image)
        db.session.delete(post)                  # коментарі й лайки видаляються каскадно
        db.session.commit()
        current_app.logger.info('%s видалив пост #%s', current_user.username, id)
        flash(f'Пост «{post.title}» видалено.', 'success')
        return redirect(url_for('posts.all_posts'))

    return render_template('posts/delete_confirm.html', post=post, form=form, title='Видалення поста')


# ---------- ЛР10: коментарі ----------

@post_bp.route('/<int:id>/comment', methods=['POST'])
@login_required
def add_comment(id):
    post = db.get_or_404(Post, id)
    form = CommentForm()
    if not form.validate_on_submit():
        flash('Коментар не додано: ' + '; '.join(form.body.errors or ['перевірте дані']), 'error')
        return redirect(url_for('posts.detail_post', id=id) + '#comments')

    parent = None
    if form.parent_id.data:
        parent = db.session.get(Comment, int(form.parent_id.data)) if form.parent_id.data.isdigit() else None
        if parent is None or parent.post_id != post.id:
            abort(400)
    comment = Comment(body=form.body.data.strip(), post=post, user=current_user, parent=parent)
    db.session.add(comment)

    link = url_for('posts.detail_post', id=post.id) + '#comments'
    # сповіщення автору поста (+ лист) і автору коментаря, на який відповіли
    notify(post.user, current_user, KIND_COMMENT,
           f'{current_user.username} прокоментував(-ла) ваш пост «{post.title}»', link=link,
           email_template='new_comment', post=post, comment=comment)
    if parent is not None and parent.user_id != post.user_id:
        notify(parent.user, current_user, KIND_REPLY,
               f'{current_user.username} відповів(-ла) на ваш коментар', link=link)
    db.session.commit()
    flash('Коментар додано.', 'success')
    return redirect(url_for('posts.detail_post', id=id) + f'#comment-{comment.id}')


@post_bp.route('/comment/<int:cid>/edit', methods=['GET', 'POST'])
@login_required
def edit_comment(cid):
    comment = db.get_or_404(Comment, cid)
    check_owner_or_admin(comment)
    form = CommentForm(obj=comment)
    if form.validate_on_submit():
        comment.body = form.body.data.strip()
        db.session.commit()
        flash('Коментар оновлено.', 'success')
        return redirect(url_for('posts.detail_post', id=comment.post_id) + f'#comment-{comment.id}')
    return render_template('posts/edit_comment.html', form=form, comment=comment, title='Редагування коментаря')


@post_bp.route('/comment/<int:cid>/delete', methods=['POST'])
@login_required
def delete_comment(cid):
    comment = db.get_or_404(Comment, cid)
    check_owner_or_admin(comment)
    if not DeleteForm().validate_on_submit():
        abort(400)
    post_id = comment.post_id
    db.session.delete(comment)                   # відповіді на нього видаляються каскадно
    db.session.commit()
    flash('Коментар видалено.', 'success')
    return redirect(url_for('posts.detail_post', id=post_id) + '#comments')
