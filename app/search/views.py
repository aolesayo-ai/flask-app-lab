from flask import current_app, render_template, request
from sqlalchemy import or_
from sqlalchemy.orm import joinedload, selectinload

from app import db
from app.posts.models import Post, Tag
from app.users.models import User

from . import search_bp


def search_posts_stmt(query: str):
    """Пости, у заголовку, тексті чи тегах яких є query.

    ilike — пошук без урахування регістру. Значення query SQLAlchemy передає в базу як ПАРАМЕТР
    (WHERE title LIKE ?), а не вставляє в текст SQL, тому SQL-ін'єкція неможлива.
    """
    pattern = f'%{query}%'
    return (db.select(Post)
            .options(joinedload(Post.user), selectinload(Post.tags), selectinload(Post.liked_by))
            .where(Post.is_active.is_(True))
            .where(or_(Post.title.ilike(pattern), Post.content.ilike(pattern),
                       Post.tags.any(Tag.name.ilike(pattern))))
            .order_by(Post.posted.desc()))


def search_users_stmt(query: str):
    pattern = f'%{query}%'
    return (db.select(User)
            .where(or_(User.username.ilike(pattern), User.full_name.ilike(pattern),
                       User.bio.ilike(pattern)))
            .order_by(User.username))


@search_bp.route('/')
def index():
    query = request.args.get('q', '').strip()[:100]
    kind = request.args.get('type', 'posts')
    if kind not in ('posts', 'users'):
        kind = 'posts'
    page = request.args.get('page', 1, type=int)

    pagination = None
    counts = {'posts': 0, 'users': 0}
    if query:
        counts['posts'] = db.session.scalar(
            db.select(db.func.count()).select_from(search_posts_stmt(query).order_by(None).subquery()))
        counts['users'] = db.session.scalar(
            db.select(db.func.count()).select_from(search_users_stmt(query).order_by(None).subquery()))
        if kind == 'posts':
            pagination = db.paginate(search_posts_stmt(query), page=page,
                                     per_page=current_app.config['POSTS_PER_PAGE'], error_out=False)
        else:
            pagination = db.paginate(search_users_stmt(query), page=page,
                                     per_page=current_app.config['USERS_PER_PAGE'], error_out=False)

    return render_template('search/index.html', query=query, kind=kind, pagination=pagination,
                           counts=counts, title='Пошук')
