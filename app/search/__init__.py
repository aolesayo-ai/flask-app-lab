from flask import Blueprint

# ЛР10: пошук користувачів і публікацій
search_bp = Blueprint('search', __name__, url_prefix='/search', template_folder='templates')

from . import views  # noqa: E402,F401
