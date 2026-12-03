"""ЛР10: розмежування прав доступу."""
from functools import wraps

from flask import abort
from flask_login import current_user


def admin_required(view):
    """Сторінка лише для адміністратора: гостю 401 (Flask-Login перекине на вхід), іншим 403."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(401)
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def check_owner_or_admin(obj):
    """Редагувати й видаляти пост/коментар може лише автор або адміністратор, інакше — 403."""
    if not (current_user.is_authenticated and current_user.can_modify(obj)):
        abort(403)
