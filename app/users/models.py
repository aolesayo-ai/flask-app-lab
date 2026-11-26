from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import db


# ================= ЛР8 п.1: модель користувача =================
# Таблиця users. Тепер автор поста — це не рядок 'Anonymous', а запис із цієї таблиці.
class User(db.Model):
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)   # номер користувача (на нього посилається posts.user_id)
    # unique=True — у двох користувачів не може бути однакового імені чи email
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    password: Mapped[str] = mapped_column(String(255), nullable=False)

    # ================= ЛР8 п.3: зв'язок з постами — «ОДИН ДО БАГАТЬОХ» =================
    # posts — список усіх постів цього користувача: user.posts -> [<Post 1>, <Post 4>]
    #   Колонки posts у таблиці users НЕМАЄ: SQLAlchemy шукає пости, у яких user_id = id цього користувача.
    #   back_populates='user'           — у класі Post зворотний бік називається user (post.user)
    #   cascade='all, delete-orphan'    — пости «належать» користувачу:
    #       видалили користувача -> видаляються і його пости;
    #       прибрали пост зі списку user.posts -> пост теж видаляється.
    posts: Mapped[list['Post']] = relationship(back_populates='user', cascade='all, delete-orphan')

    def __repr__(self) -> str:
        # як користувач виглядає у flask shell: <User 'olesia' (olesia@example.com)>
        return f'<User {self.username!r} ({self.email})>'
