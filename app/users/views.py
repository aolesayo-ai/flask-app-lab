import os

from flask import (Blueprint, current_app, flash, make_response, redirect, render_template, request,
                   session, url_for)
# ЛР9: з Flask-Login беремо:
#   current_user   — хто зараз на сайті (користувач або «анонім»)
#   login_required — декоратор-«охоронець» для сторінок лише для тих, хто увійшов
#   login_user     — «впустити» користувача (записати його id у сесію)
#   logout_user    — «випустити» (видалити id із сесії)
from flask_login import current_user, login_required, login_user, logout_user

from app import db

from app.utils.uploads import InvalidImageError, delete_file, save_image

from .forms import EditProfileForm, LoginForm, RegistrationForm   # ЛР9/ЛР10: форми
from .models import User

# Створюємо блюпринт для користувачів.
# ЛР10: static_folder — тут зберігаються аватарки (URL: /users/static/avatars/...)
users_bp = Blueprint('users', __name__, template_folder='templates', static_folder='static')


def avatar_folder():
    return current_app.config.get('AVATAR_UPLOAD_FOLDER') or os.path.join(users_bp.static_folder, 'avatars')


@users_bp.app_template_global()
def avatar_url(user):
    """URL аватарки або None (тоді шаблон показує кружечок з першою літерою імені)."""
    if user and user.avatar and os.path.isfile(os.path.join(avatar_folder(), user.avatar)):
        return url_for('users.static', filename=f'avatars/{user.avatar}')
    return None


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
        current_app.logger.info('Реєстрація: %s', user.username)   # ЛР10: журнал подій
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
            current_app.logger.info('Вхід: %s', user.username)   # ЛР10: журнал подій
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
    # ЛР10: список з пагінацією; загальну кількість дає pagination.total
    page = request.args.get('page', 1, type=int)
    pagination = db.paginate(db.select(User).order_by(User.id), page=page,
                             per_page=current_app.config['USERS_PER_PAGE'], error_out=False)
    return render_template('users/users.html', pagination=pagination, users=pagination.items,
                           title='Користувачі')


# ---------- Лабораторна 10: профілі та підписки ----------

@users_bp.route('/u/<username>')
def profile_page(username):
    """Публічний профіль: аватарка, інформація, статистика, кнопка «Підписатися», пости."""
    from app.posts.models import Post
    from app.posts.views import posts_query
    user = db.first_or_404(db.select(User).where(User.username == username))
    page = request.args.get('page', 1, type=int)
    stmt = posts_query().where(Post.user_id == user.id)
    pagination = db.paginate(stmt, page=page, per_page=current_app.config['POSTS_PER_PAGE'],
                             error_out=False)
    likes_received = db.session.scalar(
        db.select(db.func.count()).select_from(Post).join(Post.liked_by).where(Post.user_id == user.id))
    stats = {
        'posts': len(user.posts), 'followers': len(user.followers), 'following': len(user.following),
        'likes': likes_received or 0, 'comments': len(user.comments),
    }
    # ЛР10: налаштування приватності (1:1) — показувати email і вподобані пости чи ні
    settings = user.settings
    liked = []
    if settings is None or settings.show_liked_posts:
        liked = [p for p in user.liked_posts if p.is_active][-6:][::-1]
    return render_template('users/profile_page.html', user=user, pagination=pagination, stats=stats,
                           liked=liked, show_email=bool(settings and settings.show_email),
                           can_message=current_user.is_authenticated and user.can_receive_message_from(current_user),
                           title=user.display_name)


@users_bp.route('/u/<username>/<any(followers, following):kind>')
def follow_list(username, kind):
    """Списки «Підписники» та «Підписки»."""
    user = db.first_or_404(db.select(User).where(User.username == username))
    people = user.followers if kind == 'followers' else user.following
    return render_template('users/follow_list.html', user=user, people=people, kind=kind,
                           title='Підписники' if kind == 'followers' else 'Підписки')


@users_bp.route('/edit-profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    settings = current_user.get_settings()          # ЛР10: налаштування «один до одного»
    form = EditProfileForm(original_user=current_user, obj=current_user)
    if not form.is_submitted():
        # поля налаштувань беремо з окремого об'єкта UserSettings
        form.messages_from.data = settings.messages_from
        form.email_on_message.data = settings.email_on_message
        form.show_email.data = settings.show_email
        form.show_liked_posts.data = settings.show_liked_posts
    if form.validate_on_submit():
        current_user.username = form.username.data
        current_user.full_name = form.full_name.data or None
        current_user.location = form.location.data or None
        current_user.bio = form.bio.data or None
        current_user.email_notifications = form.email_notifications.data
        settings.messages_from = form.messages_from.data
        settings.email_on_message = form.email_on_message.data
        settings.show_email = form.show_email.data
        settings.show_liked_posts = form.show_liked_posts.data
        try:
            if form.remove_avatar.data and current_user.avatar:
                delete_file(avatar_folder(), current_user.avatar)
                current_user.avatar = None
            file = form.avatar.data
            if file and getattr(file, 'filename', ''):
                new_name = save_image(file, avatar_folder(), square=256)   # квадрат 256×256
                delete_file(avatar_folder(), current_user.avatar)
                current_user.avatar = new_name
        except InvalidImageError as exc:
            form.avatar.errors.append(str(exc))
        else:
            db.session.commit()
            session['username'] = current_user.username
            flash('Профіль оновлено.', 'success')
            return redirect(url_for('users.profile_page', username=current_user.username))
    return render_template('users/edit_profile.html', form=form, title='Редагування профілю')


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
