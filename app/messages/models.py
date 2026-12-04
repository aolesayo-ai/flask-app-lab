from datetime import datetime

from flask import current_app, url_for
from sqlalchemy import DateTime, ForeignKey, Text, and_, func, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import db


class Message(db.Model):
    """ЛР10: особисте повідомлення. Два зовнішні ключі на users: відправник і отримувач."""
    __tablename__ = 'messages'

    id: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=False,
                                              index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=db.false())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(),
                                                 default=datetime.utcnow)

    # foreign_keys потрібен, бо обидва ключі ведуть у ту саму таблицю users
    sender: Mapped['User'] = relationship(foreign_keys=[sender_id])
    recipient: Mapped['User'] = relationship(foreign_keys=[recipient_id])

    def to_dict(self) -> dict:
        return {
            'id': self.id, 'body': self.body, 'is_read': self.is_read,
            'sender': self.sender.username, 'recipient': self.recipient.username,
            'created_at': self.created_at.strftime('%d.%m.%Y %H:%M') if self.created_at else None,
        }


def conversation_stmt(user_a_id: int, user_b_id: int):
    """Усі повідомлення між двома користувачами в хронологічному порядку."""
    return (db.select(Message)
            .where(or_(and_(Message.sender_id == user_a_id, Message.recipient_id == user_b_id),
                       and_(Message.sender_id == user_b_id, Message.recipient_id == user_a_id)))
            .order_by(Message.created_at, Message.id))


def unread_count(user_id: int) -> int:
    return db.session.scalar(db.select(func.count(Message.id))
                             .where(Message.recipient_id == user_id, Message.is_read.is_(False))) or 0


def send_message(sender, recipient, body: str) -> Message:
    """Зберігає повідомлення, миттєво доставляє його через WebSocket і (за налаштуванням) шле лист."""
    message = Message(sender=sender, recipient=recipient, body=body.strip())
    db.session.add(message)
    db.session.commit()

    # реальний час: отримувачу — нове повідомлення + лічильник, відправнику — у його інші вкладки
    from app.realtime import push
    payload = message.to_dict()
    push(recipient.id, 'message', {**payload, 'unread': unread_count(recipient.id)})
    push(sender.id, 'message', payload)

    settings = recipient.settings
    if settings is None or settings.email_on_message:
        from app.utils.email import send_email
        try:
            send_email(f'Нове повідомлення від {sender.username}', [recipient.email], 'new_message',
                       recipient=recipient, actor=sender, message=message,
                       link=url_for('messages.conversation', username=sender.username, _external=True))
        except Exception:  # noqa: BLE001
            current_app.logger.exception('Помилка листа про повідомлення')
    current_app.logger.info('Повідомлення %s -> %s', sender.username, recipient.username)
    return message
