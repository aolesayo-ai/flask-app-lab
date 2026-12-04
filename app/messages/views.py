from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from sqlalchemy import or_
from wtforms import SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length

from app import db
from app.users.models import User

from . import messages_bp
from .models import Message, conversation_stmt, send_message, unread_count


class MessageForm(FlaskForm):
    body = TextAreaField('Повідомлення', validators=[
        DataRequired(message='Повідомлення не може бути порожнім'),
        Length(max=2000, message='До 2000 символів'),
    ], render_kw={'rows': 2, 'placeholder': 'Напишіть повідомлення…'})
    submit = SubmitField('Надіслати')


@messages_bp.app_context_processor
def inject_unread_messages():
    """Кількість непрочитаних повідомлень для значка в меню."""
    if current_user.is_authenticated:
        return {'unread_messages': unread_count(current_user.id)}
    return {'unread_messages': 0}


@messages_bp.route('/')
@login_required
def inbox():
    """Список діалогів: для кожного співрозмовника — останнє повідомлення і кількість непрочитаних."""
    messages = db.session.scalars(
        db.select(Message)
        .where(or_(Message.sender_id == current_user.id, Message.recipient_id == current_user.id))
        .order_by(Message.created_at.desc(), Message.id.desc())).all()
    dialogs = {}
    for msg in messages:
        partner = msg.recipient if msg.sender_id == current_user.id else msg.sender
        dialog = dialogs.setdefault(partner.id, {'partner': partner, 'last': msg, 'unread': 0})
        if msg.recipient_id == current_user.id and not msg.is_read:
            dialog['unread'] += 1
    return render_template('messages/inbox.html', dialogs=list(dialogs.values()), title='Повідомлення')


@messages_bp.route('/<username>', methods=['GET', 'POST'])
@login_required
def conversation(username):
    partner = db.first_or_404(db.select(User).where(User.username == username))
    if partner.id == current_user.id:
        return redirect(url_for('messages.inbox'))
    form = MessageForm()
    can_write = partner.can_receive_message_from(current_user)

    if form.validate_on_submit():
        if not can_write:
            abort(403)
        send_message(current_user, partner, form.body.data)
        return redirect(url_for('messages.conversation', username=username) + '#bottom')   # PRG

    # відкрили діалог — позначаємо вхідні повідомлення прочитаними
    db.session.execute(db.update(Message)
                       .where(Message.sender_id == partner.id, Message.recipient_id == current_user.id,
                              Message.is_read.is_(False))
                       .values(is_read=True))
    db.session.commit()
    history = db.session.scalars(conversation_stmt(current_user.id, partner.id)).all()
    if form.is_submitted() and form.errors:
        flash('Повідомлення не надіслано: ' + '; '.join(form.body.errors), 'error')
    return render_template('messages/conversation.html', partner=partner, history=history, form=form,
                           can_write=can_write, title=f'Чат з {partner.username}')
