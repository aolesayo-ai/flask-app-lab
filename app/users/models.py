from datetime import datetime

from flask_login import UserMixin          # ЛР9: готові методи, які потрібні Flask-Login
from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import bcrypt, db, login_manager   # ЛР9: bcrypt і login_manager створені в app/__init__.py

ROLE_USER = 'user'
ROLE_ADMIN = 'admin'

# ================= ЛР10: підписки — зв'язок «багато до багатьох» User <-> User =================
# Самопосилальна (self-referential) асоціативна таблиця: обидві колонки посилаються на users.
#   follower_id — ХТО підписався, followed_id — НА КОГО підписався.
#   (3, 1) означає «користувач 3 читає користувача 1».
followers = db.Table(
    'followers',
    db.Column('follower_id', db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
    db.Column('followed_id', db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
    db.Column('created_at', db.DateTime, server_default=func.now()),
)


# ЛР9: User успадковує UserMixin. Він додає моделі властивості та методи, які вимагає Flask-Login:
#   is_authenticated, is_active, is_anonymous, get_id().
class User(UserMixin, db.Model):
    """Користувач сайту."""
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    # ЛР9: тут зберігається НЕ сам пароль, а його bcrypt-хеш
    password: Mapped[str] = mapped_column(String(255), nullable=False)

    # ================= ЛР10: розширений профіль =================
    full_name: Mapped[str | None] = mapped_column(String(100))
    bio: Mapped[str | None] = mapped_column(Text)                      # «про себе»
    location: Mapped[str | None] = mapped_column(String(100))
    avatar: Mapped[str | None] = mapped_column(String(255))            # шлях до файлу аватарки
    # роль для розмежування прав: 'user' або 'admin'
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=ROLE_USER,
                                      server_default=ROLE_USER)
    # чи надсилати листи на пошту про нові підписки й коментарі
    email_notifications: Mapped[bool] = mapped_column(nullable=False, default=True,
                                                      server_default=db.true())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    # ================= ЛР8: зв'язок з постами — «ОДИН ДО БАГАТЬОХ» =================
    posts: Mapped[list['Post']] = relationship(back_populates='user', cascade='all, delete-orphan')
    # ЛР10: коментарі користувача
    comments: Mapped[list['Comment']] = relationship(back_populates='user', cascade='all, delete-orphan')
    # ЛР10: пости, які користувач лайкнув (через таблицю post_likes)
    liked_posts: Mapped[list['Post']] = relationship(secondary='post_likes', back_populates='liked_by')

    # ================= ЛР10: підписки =================
    # following — на кого Я підписаний; followers — хто підписаний на МЕНЕ.
    # primaryjoin/secondaryjoin потрібні, бо обидві колонки таблиці followers ведуть у ту саму users:
    # треба явно сказати, яка колонка — «я», а яка — «інша людина».
    following: Mapped[list['User']] = relationship(
        'User', secondary=followers,
        primaryjoin=lambda: followers.c.follower_id == User.id,
        secondaryjoin=lambda: followers.c.followed_id == User.id,
        back_populates='followers',
    )
    followers: Mapped[list['User']] = relationship(
        'User', secondary=followers,
        primaryjoin=lambda: followers.c.followed_id == User.id,
        secondaryjoin=lambda: followers.c.follower_id == User.id,
        back_populates='following',
    )

    # ---------- паролі (ЛР9) ----------
    def set_password(self, raw_password: str) -> None:
        """Хешує пароль (bcrypt) і зберігає лише хеш."""
        self.password = bcrypt.generate_password_hash(raw_password).decode('utf-8')

    def check_password(self, raw_password: str) -> bool:
        """Порівнює введений пароль із хешем у БД."""
        try:
            return bcrypt.check_password_hash(self.password, raw_password)
        except ValueError:
            # у БД не bcrypt-хеш (старий пароль відкритим текстом) — вважаємо пароль невірним
            return False

    # ---------- ЛР10: ролі ----------
    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    def can_modify(self, obj) -> bool:
        """Чи може користувач редагувати/видаляти obj (пост чи коментар): автор або адміністратор."""
        return self.is_admin or getattr(obj, 'user_id', None) == self.id

    # ---------- ЛР10: підписки ----------
    def is_following(self, user: 'User') -> bool:
        return user in self.following

    def follow(self, user: 'User') -> bool:
        """Підписатися. Повертає True, якщо підписка нова."""
        if user.id == self.id or self.is_following(user):
            return False
        self.following.append(user)
        return True

    def unfollow(self, user: 'User') -> bool:
        if not self.is_following(user):
            return False
        self.following.remove(user)
        return True

    # ---------- допоміжне для шаблонів ----------
    @property
    def display_name(self) -> str:
        return self.full_name or self.username

    @property
    def initials(self) -> str:
        return (self.display_name[:1] or '?').upper()

    def __repr__(self) -> str:
        return f'<User {self.username!r} ({self.email})>'


# ЛР9: user_loader — через нього Flask-Login отримує current_user з id у сесії (рядком, тому int()).
@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))
