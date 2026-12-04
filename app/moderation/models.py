from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import db

REASONS = [
    ('spam', 'Спам або реклама'),
    ('abuse', 'Образи чи цькування'),
    ('fake', 'Неправдива інформація'),
    ('nsfw', 'Неприйнятний вміст'),
    ('other', 'Інше'),
]
REASON_LABELS = dict(REASONS)

STATUS_NEW = 'new'
STATUS_RESOLVED = 'resolved'      # скаргу задоволено, контент приховано/видалено
STATUS_REJECTED = 'rejected'      # скаргу відхилено, порушення немає
STATUS_LABELS = {STATUS_NEW: 'Нова', STATUS_RESOLVED: 'Задоволена', STATUS_REJECTED: 'Відхилена'}

AUTO_HIDE_THRESHOLD = 3           # стільки скарг від різних людей — і пост ховається до перевірки


class Report(db.Model):
    """ЛР10: скарга на пост або коментар (заповнюється рівно одне з полів post_id / comment_id)."""
    __tablename__ = 'reports'

    id: Mapped[int] = mapped_column(primary_key=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    post_id: Mapped[int | None] = mapped_column(ForeignKey('posts.id', ondelete='CASCADE'))
    comment_id: Mapped[int | None] = mapped_column(ForeignKey('comments.id', ondelete='CASCADE'))
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_NEW,
                                        server_default=STATUS_NEW, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(),
                                                 default=datetime.utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))

    reporter: Mapped['User'] = relationship(foreign_keys=[reporter_id])
    resolved_by: Mapped['User | None'] = relationship(foreign_keys=[resolved_by_id])
    post: Mapped['Post | None'] = relationship()
    comment: Mapped['Comment | None'] = relationship()

    @property
    def target_label(self) -> str:
        if self.post is not None:
            return f'Пост «{self.post.title}»'
        if self.comment is not None:
            return f'Коментар: «{self.comment.body[:60]}»'
        return '(контент видалено)'

    @property
    def reason_label(self) -> str:
        return REASON_LABELS.get(self.reason, self.reason)

    def __repr__(self):
        return f'<Report {self.id} {self.reason} {self.status}>'
