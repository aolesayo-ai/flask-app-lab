from datetime import datetime

from flask_wtf import FlaskForm
# ЛР8: SelectMultipleField — поле, де можна вибрати КІЛЬКА варіантів (для тегів)
from wtforms import (BooleanField, SelectField, SelectMultipleField, StringField, SubmitField,
                     TextAreaField)
from wtforms.fields import DateTimeLocalField
from wtforms.validators import DataRequired, Length
# ЛР8: віджети визначають, ЯК поле виглядає в HTML (логіка поля від цього не змінюється)
from wtforms.widgets import CheckboxInput, ListWidget

from app import db   # ЛР8: потрібен, щоб завантажити авторів і теги з бази

CATEGORY_CHOICES = [
    ('news', 'Новина'),
    ('publication', 'Публікація'),
    ('tech', 'Технології'),
    ('other', 'Інше'),
]
CATEGORY_LABELS = dict(CATEGORY_CHOICES)


class PostForm(FlaskForm):
    title = StringField('Заголовок', validators=[
        DataRequired(message='Вкажіть заголовок'),
        Length(min=3, max=150, message='Заголовок: від 3 до 150 символів'),
    ])
    content = TextAreaField('Текст поста', validators=[
        DataRequired(message='Додайте текст поста'),
    ], render_kw={'rows': 6})
    enabled = BooleanField('Опублікувати (пост видно на сайті)', default=True)
    publish_date = DateTimeLocalField('Дата публікації', format='%Y-%m-%dT%H:%M',
                                      default=datetime.now,
                                      validators=[DataRequired(message='Вкажіть дату')])
    category = SelectField('Категорія', choices=CATEGORY_CHOICES, default='other')

    # ================= ЛР8 п.8: вибір автора =================
    # SelectField — випадний список. choices тут НЕ задаємо: вони заповнюються з БД у __init__.
    # coerce=int — браузер надсилає '2' (рядок), а нам потрібне число 2, як user.id.
    # Якщо надіслати id, якого немає в списку (наприклад 999), форма його відхилить.
    author_id = SelectField('Автор', coerce=int,
                            validators=[DataRequired(message='Оберіть автора')])

    # ================= ЛР8 п.11: вибір кількох тегів =================
    # SelectMultipleField — можна вибрати кілька тегів; form.tags.data -> [1, 3] (список id).
    # widget=ListWidget + option_widget=CheckboxInput — показуємо не список із Ctrl,
    # а набір галочок (кожен тег — окремий <input type="checkbox">).
    tags = SelectMultipleField('Теги', coerce=int,
                               widget=ListWidget(prefix_label=False), option_widget=CheckboxInput())
    submit = SubmitField('Зберегти')

    def __init__(self, *args, **kwargs):
        # ЛР8: __init__ виконується ЩОРАЗУ, коли створюється форма (на кожен запит),
        # тому новий користувач чи тег одразу з'являється у списку без перезапуску сервера.
        super().__init__(*args, **kwargs)   # спочатку звичайне створення форми FlaskForm
        # імпорт усередині функції — щоб уникнути циклічного імпорту між модулями
        from app.users.models import User
        from .models import Tag
        # SQLAlchemy 2.0: select() + scalars() замість застарілого User.query
        users = db.session.scalars(db.select(User).order_by(User.id)).all()   # усі користувачі
        tags = db.session.scalars(db.select(Tag).order_by(Tag.name)).all()    # усі теги за алфавітом
        # choices — список пар (значення, підпис): значення йде на сервер, підпис бачить людина
        self.author_id.choices = [(u.id, u.username) for u in users]   # [(1, 'olesia'), (2, 'andrii')]
        self.tags.choices = [(t.id, t.name) for t in tags]             # [(2, 'flask'), (1, 'python'), ...]


class DeleteForm(FlaskForm):
    """Порожня форма лише для CSRF-токена під час видалення."""
    submit = SubmitField('Так, видалити')
