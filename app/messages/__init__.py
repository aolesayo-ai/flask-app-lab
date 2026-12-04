from flask import Blueprint

# ЛР10: особисті повідомлення між користувачами (чат)
messages_bp = Blueprint('messages', __name__, url_prefix='/messages', template_folder='templates')

from . import models, views  # noqa: E402,F401
