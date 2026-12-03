"""ЛР10: адміністративна панель на Flask-Admin (/admin).

Доступ мають лише користувачі з роллю 'admin' (User.is_admin). Будь-хто інший отримує 403,
а гостя перекидає на сторінку входу.
"""
from datetime import datetime, timedelta

from flask import redirect, request, url_for
from flask_admin import Admin, AdminIndexView, expose
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme
from flask_login import current_user
from markupsafe import Markup
from werkzeug.exceptions import abort
from wtforms import SelectField

from app import db
from app.notifications.models import Notification
from app.posts.models import CATEGORIES, Comment, Post, Tag, post_likes
from app.users.models import ROLE_ADMIN, ROLE_USER, User, followers
from app.utils.text import sanitize_html


class SecureMixin:
    """Спільна перевірка доступу для всіх сторінок адмінки."""

    def is_accessible(self):
        return current_user.is_authenticated and current_user.is_admin

    def inaccessible_callback(self, name, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('users.login', next=request.url))
        abort(403)


class DashboardView(SecureMixin, AdminIndexView):
    """Головна сторінка адмінки: статистика активності."""

    @expose('/')
    def index(self):
        count = lambda model: db.session.scalar(db.select(db.func.count()).select_from(model))  # noqa: E731
        stats = {
            'users': count(User), 'posts': count(Post), 'comments': count(Comment),
            'likes': count(post_likes), 'follows': count(followers), 'tags': count(Tag),
        }
        # пости за категоріями (для кругової діаграми)
        by_category = dict(db.session.execute(
            db.select(Post.category, db.func.count(Post.id)).group_by(Post.category)).all())
        # пости за останні 7 днів (для стовпчикової діаграми)
        today = datetime.utcnow().date()
        days = [today - timedelta(days=i) for i in range(6, -1, -1)]
        rows = db.session.execute(
            db.select(db.func.date(Post.posted), db.func.count(Post.id))
            .where(Post.posted >= datetime.combine(days[0], datetime.min.time()))
            .group_by(db.func.date(Post.posted))).all()
        per_day = {str(d): c for d, c in rows}
        # найактивніші автори
        top_authors = db.session.execute(
            db.select(User.username, db.func.count(Post.id).label('n'))
            .join(Post, Post.user_id == User.id).group_by(User.id).order_by(db.desc('n')).limit(5)).all()
        return self.render(
            'admin/dashboard.html', stats=stats,
            category_labels=list(CATEGORIES), category_values=[by_category.get(c, 0) for c in CATEGORIES],
            day_labels=[d.strftime('%d.%m') for d in days], day_values=[per_day.get(str(d), 0) for d in days],
            top_authors=top_authors)


class SecureModelView(SecureMixin, ModelView):
    page_size = 20
    can_view_details = True


class UserAdmin(SecureModelView):
    column_list = ('id', 'username', 'email', 'full_name', 'role', 'created_at')
    column_searchable_list = ('username', 'email', 'full_name')
    column_filters = ('role',)
    column_sortable_list = ('id', 'username', 'email', 'role', 'created_at')
    # пароль (хеш) ніколи не показуємо і не редагуємо в адмінці
    column_exclude_list = ('password',)
    column_details_exclude_list = ('password',)
    form_columns = ('username', 'email', 'full_name', 'bio', 'location', 'role', 'email_notifications')
    form_overrides = {'role': SelectField}
    form_args = {'role': {'choices': [(ROLE_USER, 'Користувач'), (ROLE_ADMIN, 'Адміністратор')]}}
    can_create = False   # нові користувачі з'являються через реєстрацію (з хешованим паролем)


class PostAdmin(SecureModelView):
    column_list = ('id', 'title', 'user', 'category', 'is_active', 'posted')
    column_searchable_list = ('title', 'content')
    column_filters = ('category', 'is_active', 'posted')
    column_sortable_list = ('id', 'title', 'category', 'is_active', 'posted')
    column_default_sort = ('posted', True)
    form_columns = ('title', 'content', 'category', 'is_active', 'user', 'tags')
    form_overrides = {'category': SelectField}
    form_args = {'category': {'choices': [(c, c) for c in CATEGORIES]}}
    column_formatters = {
        'title': lambda v, c, m, p: Markup(f'<a href="{url_for("posts.detail_post", id=m.id)}" '
                                          f'target="_blank">{Markup.escape(m.title)}</a>'),
    }

    def on_model_change(self, form, model, is_created):
        model.content = sanitize_html(model.content)   # той самий XSS-захист, що й на сайті


class CommentAdmin(SecureModelView):
    column_list = ('id', 'body', 'user', 'post', 'created_at')
    column_searchable_list = ('body',)
    column_default_sort = ('created_at', True)
    form_columns = ('body',)
    can_create = False


class TagAdmin(SecureModelView):
    column_list = ('id', 'name')
    column_searchable_list = ('name',)
    form_columns = ('name',)


class NotificationAdmin(SecureModelView):
    column_list = ('id', 'recipient', 'kind', 'message', 'is_read', 'created_at')
    column_filters = ('kind', 'is_read')
    column_default_sort = ('created_at', True)
    can_create = False
    can_edit = False


def init_admin(app):
    admin = Admin(app, name='Адмін-панель', url='/admin',
                  index_view=DashboardView(name='Статистика', url='/admin', template='admin/dashboard.html'),
                  theme=Bootstrap4Theme(swatch=app.config.get('FLASK_ADMIN_SWATCH', 'default')))
    admin.add_view(UserAdmin(User, db.session, name='Користувачі', endpoint='admin_users'))
    admin.add_view(PostAdmin(Post, db.session, name='Пости', endpoint='admin_posts'))
    admin.add_view(CommentAdmin(Comment, db.session, name='Коментарі', endpoint='admin_comments'))
    admin.add_view(TagAdmin(Tag, db.session, name='Теги', endpoint='admin_tags'))
    admin.add_view(NotificationAdmin(Notification, db.session, name='Сповіщення',
                                     endpoint='admin_notifications'))
    return admin
