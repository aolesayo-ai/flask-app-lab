from flask import Blueprint

# ЛР10: REST API (JSON) для роботи з постами, лайками, коментарями, підписками й сповіщеннями
api_bp = Blueprint('api', __name__, url_prefix='/api/v1')

from . import views  # noqa: E402,F401
