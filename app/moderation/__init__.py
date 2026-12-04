from flask import Blueprint

# ЛР10: модерація контенту та система скарг
moderation_bp = Blueprint('moderation', __name__, url_prefix='/report', template_folder='templates')

from . import models, views  # noqa: E402,F401
