from flask_wtf import FlaskForm   # базова форма з CSRF-захистом (прихований токен)
from wtforms import BooleanField, PasswordField, StringField, SubmitField
# ЛР9: валідатори для реєстрації та входу:
#   DataRequired — поле не може бути порожнім
#   Email        — перевіряє формат пошти (потрібен пакет email-validator)
#   EqualTo      — значення має збігатися з іншим полем (підтвердження пароля)
#   Length       — обмеження довжини
#   Regexp       — перевірка регулярним виразом
#   ValidationError — виняток, яким власні перевірки повідомляють про помилку
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp, ValidationError

from app import db

from .models import User


# ---------------- ЛР9: форма реєстрації ----------------
class RegistrationForm(FlaskForm):
    username = StringField('Ім\'я користувача', validators=[
        DataRequired(message="Це поле обов'язкове"),
        Length(min=4, max=14, message='Ім\'я має бути довжиною від 4 до 14 символів'),
        # ^[A-Za-z]      — перший символ: латинська літера
        # [A-Za-z0-9_.]*$ — далі лише літери, цифри, '_' або '.'
        Regexp(r'^[A-Za-z][A-Za-z0-9_.]*$',
               message='Ім\'я починається з літери й містить лише латинські літери, цифри, крапки або _'),
    ])
    email = StringField('Email', validators=[
        DataRequired(message="Це поле обов'язкове"),
        Email(message='Введіть коректну email-адресу'),
    ])
    # PasswordField показує крапки замість символів і не повертає пароль назад у форму
    password = PasswordField('Пароль', validators=[
        DataRequired(message="Це поле обов'язкове"),
        Length(min=6, message='Пароль має бути не коротшим за 6 символів'),
    ])
    confirm_password = PasswordField('Підтвердження пароля', validators=[
        DataRequired(message="Це поле обов'язкове"),
        EqualTo('password', message='Паролі не збігаються'),   # порівнює з полем password
    ])
    submit = SubmitField('Зареєструватися')

    # ЛР9: перевірка унікальності у БД.
    # Метод з назвою validate_<назва_поля> WTForms викликає АВТОМАТИЧНО
    # під час form.validate_on_submit(), окремо викликати його не треба.
    def validate_username(self, field):
        # шукаємо користувача з таким самим іменем (SQLAlchemy 2.0: select + scalar)
        if db.session.scalar(db.select(User).where(User.username == field.data)):
            raise ValidationError('Користувач із таким іменем вже існує.')   # помилка під полем

    def validate_email(self, field):
        # email порівнюємо в нижньому регістрі, щоб Olesia@... і olesia@... вважались однаковими
        if db.session.scalar(db.select(User).where(User.email == field.data.lower())):
            raise ValidationError('Цей email вже зареєстровано.')


# ---------------- ЛР9: форма входу ----------------
class LoginForm(FlaskForm):
    email = StringField('Email', validators=[
        DataRequired(message="Це поле обов'язкове"),
        Email(message='Введіть коректну email-адресу'),
    ])
    password = PasswordField('Пароль', validators=[DataRequired(message="Це поле обов'язкове")])
    # «Запам'ятати мене»: якщо True, Flask-Login ставить довготривалу кукі remember_token,
    # і користувач лишається в системі навіть після закриття браузера
    remember = BooleanField("Запам'ятати мене")
    submit = SubmitField('Увійти')
