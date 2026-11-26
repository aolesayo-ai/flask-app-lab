from flask import (Blueprint, flash, make_response, redirect, render_template, request, session,
                   url_for)
# ЛР9: з Flask-Login беремо:
#   current_user   — хто зараз на сайті (користувач або «анонім»)
#   login_required — декоратор-«охоронець» для сторінок лише для тих, хто увійшов
#   login_user     — «впустити» користувача (записати його id у сесію)
#   logout_user    — «випустити» (видалити id із сесії)
from flask_login import current_user, login_required, login_user, logout_user

from app import db

from .forms import LoginForm, RegistrationForm   # ЛР9: форми реєстрації та входу
from .models import User

# Створюємо блюпринт для користувачів
users_bp = Blueprint('users', __name__, template_folder='templates')


# ---------- Лабораторна 9: реєстрація, вхід, вихід ----------

@users_bp.route('/register', methods=['GET', 'POST'])
def register():
    # ЛР9 п.7: той, хто вже увійшов, реєструватися не повинен — одразу на профіль
    if current_user.is_authenticated:
        return redirect(url_for('users.account'))

    form = RegistrationForm()
    # validate_on_submit() = «це POST-запит і всі валідатори пройшли»
    # (зокрема validate_username / validate_email з перевіркою унікальності в БД)
    if form.validate_on_submit():
        # email зберігаємо в нижньому регістрі, щоб потім легко знаходити користувача
        user = User(username=form.username.data, email=form.email.data.lower())
        user.set_password(form.password.data)  # у БД потрапляє лише bcrypt-хеш, не сам пароль
        db.session.add(user)                   # додаємо в сесію БД
        db.session.commit()                    # зберігаємо в таблицю users
        flash(f'Акаунт {user.username} створено! Тепер можна увійти.', 'success')
        return redirect(url_for('users.login'))   # PRG: після POST — редирект на вхід

    # форму відправили, але є помилки — показуємо загальне червоне повідомлення
    if form.is_submitted():
        flash('Реєстрацію не завершено: виправте помилки у формі.', 'error')
    return render_template('users/register.html', form=form, title='Реєстрація')


@users_bp.route('/login', methods=['GET', 'POST'])
def login():
    # ЛР9 п.7: якщо вже увійшли — сторінка входу не потрібна
    if current_user.is_authenticated:
        return redirect(url_for('users.account'))

    form = LoginForm()
    if form.validate_on_submit():
        # шукаємо користувача за email (SQLAlchemy 2.0)
        user = db.session.scalar(db.select(User).where(User.email == form.email.data.lower()))
        # перевіряємо: користувач існує І хеш введеного пароля збігається з хешем у БД
        if user and user.check_password(form.password.data):
            # login_user() записує id користувача в сесію (рядком) — тепер він «увійшов»;
            # remember=True додає довготривалу кукі «Запам'ятати мене»
            login_user(user, remember=form.remember.data)
            session['username'] = user.username   # ім'я в сесії (за завданням п.4)
            flash('Успішний вхід до системи!', 'success')
            # next — адреса сторінки, яку гість хотів відкрити до входу (/users/login?next=/users/all).
            # Перевіряємо, що це внутрішня адреса сайту ('/...'), а не чужий сайт ('//evil.com').
            next_page = request.args.get('next')
            if next_page and next_page.startswith('/') and not next_page.startswith('//'):
                return redirect(next_page)
            return redirect(url_for('users.account'))
        # однакове повідомлення і для неіснуючого email, і для неправильного пароля —
        # так зловмисник не дізнається, які email зареєстровані
        flash('Невірний email або пароль.', 'error')

    return render_template('users/login.html', form=form, title='Вхід')


@users_bp.route('/logout')
def logout():
    logout_user()                  # ЛР9: Flask-Login видаляє id користувача із сесії
    session.pop('username', None)  # прибираємо і наше ім'я із сесії
    flash('Ви вийшли з системи.', 'success')
    return redirect(url_for('users.login'))


@users_bp.route('/account')
@login_required   # ЛР9: гостя перекине на users.login (login_manager.login_view) з ?next=/users/account
def account():
    # дані користувача шаблон бере з current_user, тому нічого не передаємо
    return render_template('users/account.html', title='Мій акаунт')


@users_bp.route('/all')
@login_required   # ЛР9 п.5, п.7: список користувачів бачать лише авторизовані
def users_list():
    # усі користувачі за порядком id; кількість рахує шаблон через |length
    users = db.session.scalars(db.select(User).order_by(User.id)).all()
    return render_template('users/users.html', users=users, title='Користувачі')


# ---------- Лабораторна 4: кукі та тема (доступно лише після входу) ----------

@users_bp.route('/profile', methods=['GET', 'POST'])
@login_required   # ЛР9: раніше перевіряли session['username'] вручну, тепер — декоратор
def profile():
    if request.method == 'POST':
        action = request.form.get('action')
        resp = make_response(redirect(url_for('users.profile')))

        if action == 'add_cookie':
            key = request.form.get('cookie_key')
            value = request.form.get('cookie_value')
            max_age = request.form.get('cookie_max_age', type=int)
            if key and value:
                resp.set_cookie(key, value, max_age=max_age if max_age else None)
                flash(f'Кукі "{key}" успішно додано!', 'success')
            else:
                flash('Введіть ключ та значення кукі.', 'error')

        elif action == 'delete_cookie':
            key = request.form.get('delete_key')
            if key in request.cookies:
                resp.delete_cookie(key)
                flash(f'Кукі "{key}" успішно видалено!', 'success')
            else:
                flash('Такий ключ кукі не знайдено.', 'error')

        elif action == 'delete_all_cookies':
            for cookie_name in request.cookies:
                resp.delete_cookie(cookie_name)
            flash('Усі кукі успішно видалено!', 'success')

        return resp

    # ЛР9: ім'я беремо з current_user (раніше — з session['username'])
    return render_template('users/profile.html', username=current_user.username,
                           cookies=request.cookies)


@users_bp.route('/set-theme/<theme_name>')
def set_theme(theme_name):
    resp = make_response(redirect(url_for('users.profile')))
    if theme_name in ['light', 'dark']:
        resp.set_cookie('theme', theme_name, max_age=60 * 60 * 24 * 30)
        flash(f'Колірну схему змінено на {theme_name}', 'success')
    return resp


# Маршрути з лабораторної №3
@users_bp.route("/hi/<string:name>")
def greetings(name):
    name = name.upper()
    age = request.args.get("age", None, int)
    return render_template("users/hi.html", name=name, age=age)


@users_bp.route("/admin")
def admin():
    to_url = url_for("users.greetings", name="administrator", age=45, _external=True)
    return redirect(to_url)
