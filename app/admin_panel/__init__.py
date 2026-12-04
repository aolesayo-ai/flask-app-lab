"""ЛР10: адміністративна панель на Flask-Admin (/admin).

Доступ мають лише користувачі з роллю 'admin' (User.is_admin). Будь-хто інший отримує 403,
а гостя перекидає на сторінку входу.
"""
from datetime import datetime, timedelta

from flask import flash, redirect, request, url_for
from flask_admin import Admin, AdminIndexView, expose
from flask_admin.actions import action
from flask_admin.contrib.sqla import ModelView
from flask_admin.model import typefmt
from flask_admin.theme import Bootstrap4Theme
from flask_login import current_user
from markupsafe import Markup
from werkzeug.exceptions import abort
from wtforms import SelectField

from app import db
from app.messages.models import Message
from app.moderation.models import STATUS_LABELS, STATUS_NEW, STATUS_REJECTED, STATUS_RESOLVED, Report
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
            'messages': count(Message),
            'reports_new': db.session.scalar(db.select(db.func.count(Report.id)).where(Report.status == STATUS_NEW)),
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


def _format_datetime(view, value, *args):
    return value.strftime('%d.%m.%Y %H:%M')


class SecureModelView(SecureMixin, ModelView):
    page_size = 20
    can_view_details = True
    # дати показуємо як 04.12.2026 10:43 (без секунд і мікросекунд)
    column_type_formatters = {**typefmt.BASE_FORMATTERS, datetime: _format_datetime}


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


class ReportAdmin(SecureModelView):
    """ЛР10: модерація — розгляд скарг користувачів."""
    column_list = ('id', 'created_at', 'reporter', 'target', 'reason', 'details', 'status', 'resolved_by')
    column_labels = {'created_at': 'Дата', 'reporter': 'Скаржник', 'target': 'На що скарга',
                     'reason': 'Причина', 'details': 'Подробиці', 'status': 'Статус', 'resolved_by': 'Розглянув'}
    column_filters = ('status', 'reason')
    column_default_sort = ('created_at', True)
    can_create = False
    can_edit = False
    column_formatters = {
        'target': lambda v, c, m, p: Markup(
            f'<a href="{url_for("posts.detail_post", id=(m.post_id or m.comment.post_id))}" target="_blank">'
            f'{Markup.escape(m.target_label)}</a>') if (m.post or m.comment) else m.target_label,
        'reason': lambda v, c, m, p: m.reason_label,
        'status': lambda v, c, m, p: Markup(
            f'<span class="badge badge-{ {"new": "warning", "resolved": "success", "rejected": "secondary"}.get(m.status, "light") }">'
            f'{STATUS_LABELS.get(m.status, m.status)}</span>'),
    }

    def _resolve(self, ids, status, hide):
        reports = db.session.scalars(db.select(Report).where(Report.id.in_([int(i) for i in ids]))).all()
        for report in reports:
            if hide:
                if report.post is not None:
                    report.post.is_active = False          # пост ховаємо (автор і адмін його бачать)
                elif report.comment is not None:
                    db.session.delete(report.comment)      # коментар видаляємо
            report.status = status
            report.resolved_by = current_user
            report.resolved_at = datetime.utcnow()
        db.session.commit()
        return len(reports)

    @action('hide', 'Приховати контент і задовольнити', 'Приховати пост / видалити коментар за вибраними скаргами?')
    def action_hide(self, ids):
        flash(f'Опрацьовано скарг: {self._resolve(ids, STATUS_RESOLVED, hide=True)}. Контент приховано.', 'success')

    @action('reject', 'Відхилити скаргу', 'Позначити вибрані скарги як безпідставні?')
    def action_reject(self, ids):
        flash(f'Відхилено скарг: {self._resolve(ids, STATUS_REJECTED, hide=False)}.', 'info')


class MessageAdmin(SecureModelView):
    """ЛР10: перегляд особистих повідомлень (модерація)."""
    column_list = ('id', 'created_at', 'sender', 'recipient', 'body', 'is_read')
    column_searchable_list = ('body',)
    column_default_sort = ('created_at', True)
    can_create = False
    can_edit = False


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
    admin.add_view(ReportAdmin(Report, db.session, name='Скарги', endpoint='admin_reports'))
    admin.add_view(MessageAdmin(Message, db.session, name='Повідомлення', endpoint='admin_messages'))
    admin.add_view(NotificationAdmin(Notification, db.session, name='Сповіщення',
                                     endpoint='admin_notifications'))
    return admin
