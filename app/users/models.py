from flask_login import UserMixin          # ЛР9: готові методи, які потрібні Flask-Login
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import bcrypt, db, login_manager   # ЛР9: bcrypt і login_manager створені в app/__init__.py


# ЛР9: User успадковує UserMixin. Він додає моделі властивості та методи, які вимагає Flask-Login:
#   is_authenticated — True, якщо користувач увійшов;
#   is_active        — True, якщо акаунт активний;
#   is_anonymous     — False для справжнього користувача;
#   get_id()         — повертає id користувача рядком (саме він зберігається в сесії).
class User(UserMixin, db.Model):
    """Користувач сайту. UserMixin додає is_authenticated, is_active, get_id() тощо."""
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)   # номер користувача (на нього посилається posts.user_id)
    # unique=True — у двох користувачів не може бути однакового імені чи email
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    # ЛР9: тут зберігається НЕ сам пароль, а його bcrypt-хеш, наприклад '$2b$12$Rtb...'
    # (String(255), бо хеш довгий — 60 символів)
    password: Mapped[str] = mapped_column(String(255), nullable=False)

    # ================= ЛР8 п.3: зв'язок з постами — «ОДИН ДО БАГАТЬОХ» =================
    # posts — список усіх постів цього користувача: user.posts -> [<Post 1>, <Post 4>]
    #   Колонки posts у таблиці users НЕМАЄ: SQLAlchemy шукає пости, у яких user_id = id цього користувача.
    #   back_populates='user'           — у класі Post зворотний бік називається user (post.user)
    #   cascade='all, delete-orphan'    — видалили користувача -> видаляються і його пости
    posts: Mapped[list['Post']] = relationship(back_populates='user', cascade='all, delete-orphan')

    def set_password(self, raw_password: str) -> None:
        """ЛР9: хешує пароль (bcrypt) і зберігає лише хеш."""
        # generate_password_hash() додає випадкову «сіль» і хешує пароль 2^12 разів,
        # тому навіть однакові паролі дають різні хеші. Результат — bytes,
        # .decode('utf-8') перетворює його на звичайний рядок для збереження в БД.
        self.password = bcrypt.generate_password_hash(raw_password).decode('utf-8')

    def check_password(self, raw_password: str) -> bool:
        """ЛР9: порівнює введений пароль із хешем у БД."""
        try:
            # check_password_hash() бере сіль із хешу, хешує введений пароль тим самим
            # способом і порівнює результати. Пароль ніколи не «розшифровується».
            return bcrypt.check_password_hash(self.password, raw_password)
        except ValueError:
            # Якщо в БД лежить не bcrypt-хеш (наприклад, старий пароль відкритим текстом
            # з лабораторної 8), bcrypt кидає ValueError «Invalid salt».
            # Замість падіння сайту просто кажемо «пароль невірний».
            return False

    def __repr__(self) -> str:
        # як користувач виглядає у flask shell: <User 'olesia' (olesia@example.com)>
        return f'<User {self.username!r} ({self.email})>'


# ЛР9: user_loader — функція, через яку Flask-Login знаходить користувача.
# Після login_user() у сесії (кукі) лежить лише id користувача, причому РЯДКОМ, наприклад "4".
# На кожному запиті Flask-Login викликає цю функцію з цим id, і результат стає current_user.
@login_manager.user_loader
def load_user(user_id: str):
    """Flask-Login зберігає в сесії id як рядок, тому перетворюємо на int."""
    return db.session.get(User, int(user_id))   # None, якщо такого користувача вже немає
