"""ЛР10: обмін повідомленнями та сповіщеннями в реальному часі (Flask-SocketIO, WebSocket).

Як це працює:
  1. Браузер після завантаження сторінки відкриває постійне з'єднання (WebSocket) із сервером.
  2. Під час підключення сервер додає користувача в його особисту «кімнату» user_<id>.
  3. Коли відбувається подія (нове повідомлення, сповіщення), сервер надсилає її в кімнату
     отримувача — і його сторінка оновлюється миттєво, без перезавантаження та без опитування.
"""
from flask import current_app
from flask_login import current_user
from flask_socketio import disconnect, join_room

from app import socketio


def user_room(user_id: int) -> str:
    return f'user_{user_id}'


def push(user_id: int, event: str, data: dict) -> None:
    """Надіслати подію конкретному користувачу (в усі його відкриті вкладки)."""
    try:
        socketio.emit(event, data, to=user_room(user_id))
    except Exception:  # noqa: BLE001 — збій сокета не повинен зривати основну дію
        current_app.logger.exception('Не вдалося надіслати подію %s у реальному часі', event)


@socketio.on('connect')
def on_connect(auth=None):
    """Підключаються лише ті, хто увійшов: кожен — у свою кімнату."""
    if not current_user.is_authenticated:
        return False            # відхиляємо з'єднання гостя
    join_room(user_room(current_user.id))
    return None


@socketio.on('typing')
def on_typing(data):
    """«Співрозмовник друкує…» у чаті: пересилаємо подію отримувачу."""
    if not current_user.is_authenticated:
        disconnect()
        return
    try:
        recipient_id = int((data or {}).get('to'))
    except (TypeError, ValueError):
        return
    socketio.emit('typing', {'from': current_user.username}, to=user_room(recipient_id))
