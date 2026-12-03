import os

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def _env_bool(name, default=False):
    """Читає булеве значення зі змінної середовища: '1', 'true', 'yes' -> True."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


class Config:
    """Базова конфігурація, спільна для всіх середовищ.

    ЛР10: усі конфіденційні параметри (секретний ключ, пароль пошти) беруться зі змінних
    середовища (.env), а не зберігаються в коді.
    """
    SECRET_KEY = os.environ.get('SECRET_KEY', 'super_secret_key_123')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Лабораторна 8, п.13: журнал SQL-запитів вмикається змінною середовища SQLALCHEMY_ECHO=1
    SQLALCHEMY_ECHO = os.environ.get('SQLALCHEMY_ECHO') == '1'
    DEBUG = False
    TESTING = False

    # Лабораторна №5
    CONTACT_LOG = os.path.join(BASE_DIR, 'logs', 'contact.log')
    PRODUCTS_DB = os.path.join(BASE_DIR, 'data', 'products.json')
    PRODUCT_UPLOAD_FOLDER = None          # None -> app/products/static/uploads
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 МБ на запит (на файл — 2 МБ у формі)

    # ---------------- ЛР10 ----------------
    APP_NAME = 'Пітон-Соцмережа'
    APP_LOG = os.path.join(BASE_DIR, 'logs', 'app.log')

    # пагінація: скільки елементів на сторінці
    POSTS_PER_PAGE = int(os.environ.get('POSTS_PER_PAGE', 6))
    COMMENTS_PER_PAGE = 20
    USERS_PER_PAGE = 12

    # куди зберігати завантажені картинки (None -> папки static/uploads у блюпринтах)
    POST_UPLOAD_FOLDER = None
    AVATAR_UPLOAD_FOLDER = None

    # візуальний редактор CKEditor 4 (завантажується з CDN)
    CKEDITOR_PKG_TYPE = 'standard'
    CKEDITOR_LANGUAGE = 'uk'
    CKEDITOR_HEIGHT = 260
    CKEDITOR_ENABLE_CSRF = True

    # електронна пошта (Flask-Mail). Якщо MAIL_SERVER порожній — листи лише пишуться в лог.
    MAIL_SERVER = os.environ.get('MAIL_SERVER')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = _env_bool('MAIL_USE_TLS', True)
    MAIL_USE_SSL = _env_bool('MAIL_USE_SSL', False)
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER', 'noreply@flask-social.local')
    MAIL_SUBJECT_PREFIX = '[Пітон-Соцмережа]'
    MAIL_SUPPRESS_SEND = _env_bool('MAIL_SUPPRESS_SEND', False)

    # Flask-Admin: тема оформлення
    FLASK_ADMIN_SWATCH = 'flatly'


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'data.sqlite'),
    )


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    MAIL_SUPPRESS_SEND = True       # листи не надсилаються, але тести можуть їх перевірити
    MAIL_SERVER = 'localhost'
    POSTS_PER_PAGE = 3              # маленька сторінка, щоб легко перевіряти пагінацію


class ProductionConfig(Config):
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'prod.sqlite'),
    )
    SESSION_COOKIE_SECURE = True    # кукі сесії лише по HTTPS
    REMEMBER_COOKIE_SECURE = True


config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}
