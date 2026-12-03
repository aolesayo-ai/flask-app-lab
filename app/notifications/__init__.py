from flask import Blueprint

# ЛР10: внутрішні сповіщення (дзвіночок у меню) + електронні листи про події
notifications_bp = Blueprint('notifications', __name__, url_prefix='/notifications',
                             template_folder='templates')

from . import models, views  # noqa: E402,F401
