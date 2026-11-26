from datetime import datetime

from sqlalchemy import ForeignKey                            # ЛР8: зовнішній ключ (посилання на іншу таблицю)
from sqlalchemy.orm import Mapped, mapped_column, relationship  # ЛР8: relationship — зв'язок між моделями в Python

from app import db

CATEGORIES = ('news', 'publication', 'tech', 'other')


class Post(db.Model):
    __tablename__ = 'posts'   # таблиця posts у базі; один об'єкт Post = один рядок

    # --- поля з лабораторної 6 (без змін) ---
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    content = db.Column(db.Text, nullable=False)
    posted = db.Column(db.DateTime, default=datetime.utcnow)
    category = db.Column(db.Enum(*CATEGORIES, name='post_category'), default='other')
    is_active = db.Column(db.Boolean, default=True, server_default=db.true())
    # (старе текстове поле author = 'Anonymous' ВИДАЛЕНО — тепер автор це справжній User)

    # ================= ЛР8: автор поста — зв'язок «ОДИН ДО БАГАТЬОХ» =================
    # Один користувач (User) може написати багато постів, а в кожного поста — один автор.
    #
    # user_id — СПРАВЖНЯ КОЛОНКА в таблиці posts. Тут лежить номер автора, наприклад 2.
    #   ForeignKey('users.id') — «це число є id з таблиці users»: база не дасть записати
    #   номер неіснуючого користувача.
    #   int | None — автор може бути порожнім (NULL): у таблиці вже були пости без автора,
    #   і обов'язкову колонку не можна було б додати до непорожньої таблиці.
    user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    #
    # user — НЕ колонка, а «ярлик» у Python. Через нього отримуємо самого автора:
    #   post.user           -> <User 'andrii'>
    #   post.user.username  -> 'andrii'
    #   SQLAlchemy сам знаходить користувача за user_id, SQL писати не треба.
    # back_populates='posts' — «з іншого боку (у класі User) цей зв'язок називається posts».
    #   Завдяки цьому зв'язок двосторонній: user.posts — список постів користувача.
    user: Mapped['User'] = relationship(back_populates='posts')

    # ================= ЛР8: теги поста — зв'язок «БАГАТО ДО БАГАТЬОХ» =================
    # У поста може бути багато тегів, і один тег може стояти в багатьох постах.
    # tags — список тегів поста: post.tags -> [<Tag python>, <Tag flask>]
    #   list['Tag']            — тегів БАГАТО, тому список
    #   secondary='post_tags'  — теги шукати через проміжну таблицю post_tags (див. нижче)
    #   back_populates='posts' — у класі Tag зворотний бік називається posts
    # Окремої колонки tags у таблиці posts НЕМАЄ — усі зв'язки лежать у post_tags.
    # Додати тег: post.tags.append(tag) — SQLAlchemy сам допише рядок у post_tags.
    tags: Mapped[list['Tag']] = relationship(secondary='post_tags', back_populates='posts')

    def __repr__(self):
        # як пост виглядає у flask shell: <Post id=1 title='...' category=tech>
        return f'<Post id={self.id} title={self.title!r} category={self.category}>'


# ================= ЛР8: асоціативна (проміжна) таблиця post_tags =================
# Зв'язок «багато до багатьох» неможливо зберегти одним зовнішнім ключем,
# тому потрібна окрема таблиця-«журнал» з парами (номер поста, номер тегу):
#
#   post_id | tag_id
#      1    |   1      <- пост 1 має тег 1
#      1    |   2      <- пост 1 має тег 2
#      3    |   1      <- пост 3 має тег 1
#
# Це db.Table, а НЕ клас-модель: самі пари як об'єкти нам не потрібні,
# вони лише «склеюють» пости з тегами.
post_tags = db.Table(
    'post_tags',
    # обидві колонки — зовнішні ключі (на posts і на tags)
    # primary_key=True на ОБОХ = складений первинний ключ: пара (post_id, tag_id)
    # не може повторитися, тобто один тег не можна двічі додати до того самого поста
    db.Column('post_id', db.Integer, db.ForeignKey('posts.id'), primary_key=True),
    db.Column('tag_id', db.Integer, db.ForeignKey('tags.id'), primary_key=True),
)


# ================= ЛР8: модель Tag =================
class Tag(db.Model):
    __tablename__ = 'tags'   # таблиця tags: номер і назва тегу

    id: Mapped[int] = mapped_column(primary_key=True)
    # unique=True — два теги з однаковою назвою існувати не можуть (тег 'python' лише один)
    name: Mapped[str] = mapped_column(db.String(50), unique=True, nullable=False)

    # «Дзеркало» поля Post.tags: tag.posts -> усі пости, в яких є цей тег.
    # Ходить через ту саму таблицю post_tags (secondary=post_tags).
    posts: Mapped[list['Post']] = relationship(secondary=post_tags, back_populates='tags')

    def __repr__(self):
        # як тег виглядає у flask shell: <Tag python>
        return f'<Tag {self.name}>'
