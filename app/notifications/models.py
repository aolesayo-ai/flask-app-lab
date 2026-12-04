from datetime import datetime

from flask import current_app, url_for
from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import db

# типи подій, про які користувач отримує сповіщення
KIND_FOLLOW = 'follow'     # на вас підписались
KIND_COMMENT = 'comment'   # коментар до вашого поста
KIND_REPLY = 'reply'       # відповідь на ваш коментар
KIND_LIKE = 'like'         # лайк вашого поста
KIND_REPORT = 'report'     # нова скарга (для адміністраторів)

KIND_ICONS = {KIND_FOLLOW: '👤', KIND_COMMENT: '💬', KIND_REPLY: '↩️', KIND_LIKE: '❤️', KIND_REPORT: '🚩'}


class Notification(db.Model):
    """ЛР10: внутрішнє сповіщення. recipient — кому, actor — хто зробив дію."""
    __tablename__ = 'notifications'

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=False,
                                              index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(String(255), nullable=False)
    link: Mapped[str | None] = mapped_column(String(255))
    is_read: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=db.false())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    # foreign_keys потрібен, бо в таблиці ДВА ключі на users (recipient і actor)
    recipient: Mapped['User'] = relationship(foreign_keys=[recipient_id])
    actor: Mapped['User | None'] = relationship(foreign_keys=[actor_id])

    @property
    def icon(self) -> str:
        return KIND_ICONS.get(self.kind, '🔔')

    def to_dict(self) -> dict:
        """Подання для REST API (JSON)."""
        return {
            'id': self.id, 'kind': self.kind, 'message': self.message, 'link': self.link,
            'is_read': self.is_read, 'created_at': self.created_at.isoformat() if self.created_at else None,
            'actor': self.actor.username if self.actor else None,
        }


def notify(recipient, actor, kind, message, link=None, email_template=None, **email_context):
    """Створює сповіщення для recipient. Самому собі сповіщення не надсилаємо.

    Якщо передано email_template і користувач не вимкнув листи — надсилаємо ще й електронного листа.
    Повертає створений Notification або None.
    """
    if recipient is None or (actor is not None and recipient.id == actor.id):
        return None
    note = Notification(recipient=recipient, actor=actor, kind=kind, message=message, link=link)
    db.session.add(note)
    db.session.flush()   # отримати id сповіщення

    # ЛР10: реальний час — дзвіночок отримувача оновлюється миттєво, без перезавантаження сторінки
    from app.realtime import push
    unread = db.session.scalar(db.select(db.func.count(Notification.id)).where(
        Notification.recipient_id == recipient.id, Notification.is_read.is_(False))) or 0
    push(recipient.id, 'notification', {**note.to_dict(), 'icon': note.icon, 'unread': unread,
                                        'open_url': url_for('notifications.open_one', id=note.id)})

    if email_template and recipient.email_notifications:
        from app.utils.email import send_email
        try:
            send_email(message, [recipient.email], email_template, recipient=recipient, actor=actor,
                       link=url_for('notifications.go', _external=True) if link else None, **email_context)
        except Exception:  # noqa: BLE001 — помилка пошти не повинна зривати дію користувача
            current_app.logger.exception('Помилка під час формування листа')
    return note
