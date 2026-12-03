from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db

from . import notifications_bp
from .models import Notification


@notifications_bp.app_context_processor
def inject_unread_count():
    """Кількість непрочитаних сповіщень доступна в усіх шаблонах (дзвіночок у меню)."""
    if current_user.is_authenticated:
        count = db.session.scalar(
            db.select(db.func.count(Notification.id))
            .where(Notification.recipient_id == current_user.id, Notification.is_read.is_(False)))
        return {'unread_notifications': count or 0}
    return {'unread_notifications': 0}


@notifications_bp.route('/')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    stmt = (db.select(Notification)
            .where(Notification.recipient_id == current_user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc()))
    pagination = db.paginate(stmt, page=page, per_page=15, error_out=False)
    return render_template('notifications/index.html', pagination=pagination, title='Сповіщення')


@notifications_bp.route('/<int:id>/open')
@login_required
def open_one(id):
    """Позначає сповіщення прочитаним і переходить за його посиланням."""
    note = db.get_or_404(Notification, id)
    if note.recipient_id != current_user.id:
        return redirect(url_for('notifications.index'))
    note.is_read = True
    db.session.commit()
    return redirect(note.link or url_for('notifications.index'))


@notifications_bp.route('/go')
@login_required
def go():
    """Посилання з електронного листа: відкриває список сповіщень."""
    return redirect(url_for('notifications.index'))
