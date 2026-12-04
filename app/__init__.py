import os

from flask import Flask, flash, redirect, render_template, request
import logging
from logging.handlers import RotatingFileHandler

from flask_bcrypt import Bcrypt          # ЛР9: хешування паролів алгоритмом bcrypt
from flask_ckeditor import CKEditor      # ЛР10: візуальний редактор форматованого тексту
from flask_login import LoginManager     # ЛР9: керування входом/виходом і сесією користувача
from flask_mail import Mail              # ЛР10: електронні листи
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect   # ЛР10: CSRF-захист усіх POST-запитів, зокрема AJAX
from flask_socketio import SocketIO      # ЛР10: повідомлення й сповіщення в реальному часі (WebSocket)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

from .config import config


class Base(DeclarativeBase):
    """Базовий клас моделей у стилі SQLAlchemy 2.0 з єдиним стилем назв обмежень."""
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
# ЛР9: об'єкт Bcrypt створюємо тут, а до застосунку підключаємо в create_app()
# (так само, як db і migrate — патерн application factory)
bcrypt = Bcrypt()

# ---------------- Лабораторна 9: Flask-Login ----------------
# LoginManager — головний об'єкт Flask-Login: пам'ятає, хто увійшов,
# і не пускає гостей на сторінки з @login_required
login_manager = LoginManager()
# endpoint сторінки входу: сюди перекидає гостя, який відкрив захищену сторінку
login_manager.login_view = 'users.login'
# текст flash-повідомлення, яке гість побачить на сторінці входу
login_manager.login_message = 'Увійдіть, щоб переглянути цю сторінку.'
# категорія цього повідомлення ('info' -> синій Bootstrap-алерт)
login_manager.login_message_category = 'info'

# ---------------- Лабораторна 10 ----------------
mail = Mail()
csrf = CSRFProtect()
ckeditor = CKEditor()
# async_mode='threading' — працює зі звичайним сервером розробки, без eventlet/gevent
socketio = SocketIO(async_mode='threading')


def _configure_logging(app):
    """ЛР10: журнал подій у logs/app.log (ротація: до 1 МБ, 5 архівних файлів)."""
    if app.testing:
        return
    os.makedirs(os.path.dirname(app.config['APP_LOG']), exist_ok=True)
    handler = RotatingFileHandler(app.config['APP_LOG'], maxBytes=1_000_000, backupCount=5,
                                  encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s | %(levelname)s | %(message)s'))
    handler.setLevel(logging.INFO)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def create_app(config_name=None):
    """Application factory: створює застосунок для середовища config_name."""
    if config_name is None:
        config_name = os.environ.get('FLASK_CONFIG', 'default')

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config[config_name])
    os.makedirs(app.instance_path, exist_ok=True)

    # розширення
    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    bcrypt.init_app(app)          # ЛР9: підключаємо bcrypt до конкретного застосунку
    login_manager.init_app(app)   # ЛР9: Flask-Login тепер обробляє кожен запит (current_user тощо)
    mail.init_app(app)            # ЛР10
    csrf.init_app(app)            # ЛР10: кожен POST має містити CSRF-токен (форма чи заголовок X-CSRFToken)
    ckeditor.init_app(app)        # ЛР10
    # обробники подій WebSocket треба зареєструвати ДО init_app: тоді Flask-SocketIO
    # запам'ятовує їх і підключає до кожного нового застосунку (важливо для тестів)
    from . import realtime  # noqa: F401
    socketio.init_app(app)        # ЛР10: WebSocket-з'єднання (див. app/realtime.py)
    _configure_logging(app)       # ЛР10

    # маршрути та блюпринти
    from .views import register_routes
    register_routes(app)

    # ЛР8: імпортуємо модель User, щоб вона зареєструвалась у db.metadata —
    # інакше Alembic не побачить таблицю users і не створить для неї міграцію
    from .users import models as _user_models  # noqa: F401 (щоб Alembic бачив модель)
    from .users.views import users_bp
    app.register_blueprint(users_bp, url_prefix='/users')

    from .products import products_bp
    from .products.storage import init_storage
    app.register_blueprint(products_bp)
    init_storage(app)

    from .posts import post_bp
    app.register_blueprint(post_bp)

    # ---------------- ЛР10: нові модулі ----------------
    from .notifications import notifications_bp
    app.register_blueprint(notifications_bp)

    from .search import search_bp
    app.register_blueprint(search_bp)

    from .messages import messages_bp
    app.register_blueprint(messages_bp)

    from .moderation import moderation_bp
    app.register_blueprint(moderation_bp)


    from .api import api_bp
    from .api.views import swagger_ui
    app.register_blueprint(api_bp)
    app.add_url_rule('/api/docs', 'api_docs', swagger_ui)   # ЛР10: Swagger UI

    from .admin_panel import init_admin
    init_admin(app)

    from .cli import register_cli
    register_cli(app)                # ЛР10: flask make-admin, flask seed-demo

    # обробники помилок
    @app.errorhandler(403)
    def forbidden(error):
        # ЛР10: спроба змінити чужий пост/коментар або зайти в адмінку без прав
        return render_template('403.html', title='Доступ заборонено'), 403

    @app.errorhandler(404)
    def page_not_found(error):
        if request.path.startswith('/api/'):
            # ЛР10: неіснуюча адреса API — відповідь у JSON, як і решта API
            return {'error': {'status': 404, 'message': 'Ресурс не знайдено.'}}, 404
        return render_template('404.html', title='Сторінку не знайдено'), 404

    @app.errorhandler(500)
    def server_error(error):
        # ЛР10: внутрішня помилка — відкочуємо незавершену транзакцію й пишемо в лог
        db.session.rollback()
        app.logger.exception('Внутрішня помилка сервера')
        return render_template('500.html', title='Помилка сервера'), 500

    @app.errorhandler(413)
    def file_too_large(error):
        flash('Файл занадто великий (максимум 5 МБ на запит).', 'error')
        return redirect(request.url)

    return app
