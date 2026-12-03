"""ЛР10: електронні сповіщення через Flask-Mail.

Лист надсилається у фоновому потоці, щоб сторінка не «зависала», поки працює поштовий сервер.
Якщо пошта не налаштована (немає MAIL_SERVER у .env), лист не надсилається, а записується в лог —
так зручно розробляти й тестувати без справжньої поштової скриньки.
"""
from threading import Thread

from flask import current_app, render_template
from flask_mail import Message

from app import mail


def _send_async(app, message):
    with app.app_context():
        try:
            mail.send(message)
            app.logger.info('Лист "%s" надіслано на %s', message.subject, message.recipients)
        except Exception:  # noqa: BLE001 — пошта не повинна «класти» сайт
            app.logger.exception('Не вдалося надіслати лист "%s"', message.subject)


def send_email(subject: str, recipients: list[str], template: str, **context) -> Message:
    """Формує лист із шаблонів email/<template>.txt і .html та надсилає його."""
    app = current_app._get_current_object()
    message = Message(
        subject=f"{app.config['MAIL_SUBJECT_PREFIX']} {subject}",
        recipients=recipients,
        sender=app.config['MAIL_DEFAULT_SENDER'],
    )
    message.body = render_template(f'email/{template}.txt', **context)
    message.html = render_template(f'email/{template}.html', **context)

    if not app.config.get('MAIL_SERVER') or app.config.get('MAIL_SUPPRESS_SEND'):
        # режим розробки / тестів: лист не відправляється, а потрапляє в лог (і в mail.record_messages)
        app.logger.info('[EMAIL не надіслано: пошта не налаштована] %s -> %s', message.subject, recipients)
        if app.config.get('MAIL_SUPPRESS_SEND'):
            mail.send(message)  # Flask-Mail лише «запам'ятає» лист — так тести бачать, що він був
        return message

    Thread(target=_send_async, args=(app, message), daemon=True).start()
    return message
