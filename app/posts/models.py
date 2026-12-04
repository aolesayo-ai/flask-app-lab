from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, func   # ЛР8: ForeignKey — зовнішній ключ
from sqlalchemy.orm import Mapped, mapped_column, relationship  # ЛР8: relationship — зв'язок у Python

from app import db
from app.utils.text import html_to_text

CATEGORIES = ('news', 'publication', 'tech', 'other')


# ================= ЛР10: лайки — «багато до багатьох» User <-> Post =================
# Пара (user_id, post_id) — складений первинний ключ: один користувач лайкає пост лише раз.
post_likes = db.Table(
    'post_likes',
    db.Column('user_id', db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
    db.Column('post_id', db.Integer, db.ForeignKey('posts.id', ondelete='CASCADE'), primary_key=True),
    db.Column('created_at', db.DateTime, server_default=func.now()),
)


class Post(db.Model):
    __tablename__ = 'posts'

    # --- поля з лабораторної 6 ---
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    # ЛР10: тепер тут HTML із візуального редактора CKEditor (очищений від небезпечних тегів)
    content = db.Column(db.Text, nullable=False)
    posted = db.Column(db.DateTime, default=datetime.utcnow)
    category = db.Column(db.Enum(*CATEGORIES, name='post_category'), default='other')
    is_active = db.Column(db.Boolean, default=True, server_default=db.true())
    # ЛР10: зображення до поста (шлях відносно posts/static), може бути порожнім
    image = db.Column(db.String(255))
    updated_at = db.Column(db.DateTime, onupdate=datetime.utcnow)

    # ================= ЛР8: автор — «ОДИН ДО БАГАТЬОХ» =================
    # user_id — колонка з номером автора; user — сам автор (post.user.username)
    user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    user: Mapped['User'] = relationship(back_populates='posts')

    # ================= ЛР8: теги — «БАГАТО ДО БАГАТЬОХ» через post_tags =================
    tags: Mapped[list['Tag']] = relationship(secondary='post_tags', back_populates='posts')

    # ================= ЛР10: коментарі й лайки =================
    # cascade='all, delete-orphan' — видалили пост -> видалились і його коментарі
    comments: Mapped[list['Comment']] = relationship(
        back_populates='post', cascade='all, delete-orphan', order_by='Comment.created_at')
    # хто лайкнув пост (через таблицю post_likes)
    liked_by: Mapped[list['User']] = relationship(secondary=post_likes, back_populates='liked_posts')
    # хто зберіг пост в обране (через таблицю bookmarks)
    saved_by: Mapped[list['User']] = relationship(secondary='bookmarks', back_populates='saved_posts')

    # ---------- допоміжне ----------
    @property
    def like_count(self) -> int:
        return len(self.liked_by)

    def is_liked_by(self, user) -> bool:
        return bool(user and user.is_authenticated and user in self.liked_by)

    def is_saved_by(self, user) -> bool:
        return bool(user and user.is_authenticated and user in self.saved_by)

    @property
    def excerpt(self) -> str:
        """Короткий текст для картки: HTML -> звичайний текст, перші 160 символів."""
        text = html_to_text(self.content)
        return text[:160] + ('…' if len(text) > 160 else '')

    def __repr__(self):
        return f'<Post id={self.id} title={self.title!r} category={self.category}>'

    def __str__(self):
        return self.title


# ================= ЛР8: асоціативна таблиця Post <-> Tag =================
post_tags = db.Table(
    'post_tags',
    db.Column('post_id', db.Integer, db.ForeignKey('posts.id'), primary_key=True),
    db.Column('tag_id', db.Integer, db.ForeignKey('tags.id'), primary_key=True),
)


class Tag(db.Model):
    __tablename__ = 'tags'

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(db.String(50), unique=True, nullable=False)
    posts: Mapped[list['Post']] = relationship(secondary=post_tags, back_populates='tags')

    def __repr__(self):
        return f'<Tag {self.name}>'

    def __str__(self):
        return self.name


# ================= ЛР10: коментарі з відповідями (вкладені коментарі) =================
class Comment(db.Model):
    __tablename__ = 'comments'

    id: Mapped[int] = mapped_column(primary_key=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, onupdate=func.now())

    # до якого поста і хто автор («один до багатьох» з обох боків)
    post_id: Mapped[int] = mapped_column(ForeignKey('posts.id', ondelete='CASCADE'), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    post: Mapped['Post'] = relationship(back_populates='comments')
    user: Mapped['User'] = relationship(back_populates='comments')

    # Відповіді: самопосилальний зв'язок «один до багатьох» Comment -> Comment.
    # parent_id — на який коментар це відповідь (None — коментар верхнього рівня).
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('comments.id', ondelete='CASCADE'))
    parent: Mapped['Comment | None'] = relationship(back_populates='replies', remote_side='Comment.id')
    replies: Mapped[list['Comment']] = relationship(
        back_populates='parent', cascade='all, delete-orphan', order_by='Comment.created_at')

    def __repr__(self):
        return f'<Comment {self.id} by user {self.user_id} on post {self.post_id}>'

    def __str__(self):
        return self.body[:50]
