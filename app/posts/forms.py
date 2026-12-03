from datetime import datetime

from flask_ckeditor import CKEditorField          # ЛР10: поле з візуальним редактором
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileSize
from wtforms import (BooleanField, HiddenField, SelectField, SelectMultipleField, StringField,
                     SubmitField, TextAreaField)
from wtforms.fields import DateTimeLocalField
from wtforms.validators import DataRequired, Length, Optional, ValidationError
from wtforms.widgets import CheckboxInput, ListWidget

from app import db
from app.utils.text import html_to_text

CATEGORY_CHOICES = [
    ('news', 'Новина'),
    ('publication', 'Публікація'),
    ('tech', 'Технології'),
    ('other', 'Інше'),
]
CATEGORY_LABELS = dict(CATEGORY_CHOICES)

IMAGE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'gif']
MAX_IMAGE_SIZE = 3 * 1024 * 1024   # 3 МБ


def not_empty_html(form, field):
    """CKEditor надсилає HTML: '<p>&nbsp;</p>' візуально порожній, хоча рядок не порожній."""
    if not html_to_text(field.data):
        raise ValidationError('Додайте текст поста')


class PostForm(FlaskForm):
    title = StringField('Заголовок', validators=[
        DataRequired(message='Вкажіть заголовок'),
        Length(min=3, max=150, message='Заголовок: від 3 до 150 символів'),
    ])
    # ЛР10: візуальний редактор — жирний, курсив, списки, посилання, цитати...
    content = CKEditorField('Текст поста', validators=[not_empty_html])
    category = SelectField('Категорія', choices=CATEGORY_CHOICES, default='other')
    publish_date = DateTimeLocalField('Дата публікації', format='%Y-%m-%dT%H:%M',
                                      default=datetime.now,
                                      validators=[DataRequired(message='Вкажіть дату')])
    # ЛР10: зображення до поста. FileAllowed — лише картинки, FileSize — до 3 МБ
    image = FileField('Зображення (необов\'язково)', validators=[
        FileAllowed(IMAGE_EXTENSIONS, 'Дозволені лише зображення: JPG, PNG, WEBP, GIF'),
        FileSize(max_size=MAX_IMAGE_SIZE, message='Файл більший за 3 МБ'),
    ])
    remove_image = BooleanField('Видалити поточне зображення')
    # ЛР8: теги галочками (SelectMultipleField + віджети)
    tags = SelectMultipleField('Теги', coerce=int,
                               widget=ListWidget(prefix_label=False), option_widget=CheckboxInput())
    # ЛР10: можна одразу створити нові теги через кому, наприклад: flask, python
    new_tags = StringField('Нові теги через кому', validators=[Optional(), Length(max=200)])
    enabled = BooleanField('Опублікувати (пост видно на сайті)', default=True)
    submit = SubmitField('Зберегти')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import Tag
        tags = db.session.scalars(db.select(Tag).order_by(Tag.name)).all()
        self.tags.choices = [(t.id, t.name) for t in tags]


class CommentForm(FlaskForm):
    """ЛР10: коментар або відповідь на коментар (parent_id)."""
    body = TextAreaField('Коментар', validators=[
        DataRequired(message='Коментар не може бути порожнім'),
        Length(max=2000, message='Коментар: до 2000 символів'),
    ], render_kw={'rows': 3, 'placeholder': 'Напишіть коментар…'})
    parent_id = HiddenField()
    submit = SubmitField('Надіслати')


class DeleteForm(FlaskForm):
    """Порожня форма лише для CSRF-токена під час видалення."""
    submit = SubmitField('Так, видалити')
