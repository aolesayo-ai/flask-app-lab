from flask import abort, current_app, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import RadioField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional

from app import db
from app.notifications.models import notify
from app.posts.models import Comment, Post
from app.users.models import ROLE_ADMIN, User

from . import moderation_bp
from .models import AUTO_HIDE_THRESHOLD, REASONS, STATUS_NEW, Report


class ReportForm(FlaskForm):
    reason = RadioField('Причина скарги', choices=REASONS,
                        validators=[DataRequired(message='Оберіть причину')])
    details = TextAreaField('Подробиці (необов\'язково)', validators=[Optional(), Length(max=1000)],
                            render_kw={'rows': 3})
    submit = SubmitField('Надіслати скаргу')


def _notify_admins(message, link):
    admins = db.session.scalars(db.select(User).where(User.role == ROLE_ADMIN)).all()
    for admin in admins:
        notify(admin, current_user, 'report', message, link=link)


def _handle_report(form, post=None, comment=None):
    target_post = post or comment.post
    back = url_for('posts.detail_post', id=target_post.id) + (f'#comment-{comment.id}' if comment else '')

    # одна людина — одна скарга на той самий контент
    target_filter = (Report.post_id == post.id) if post is not None else (Report.comment_id == comment.id)
    duplicate = db.session.scalar(db.select(Report).where(Report.reporter_id == current_user.id, target_filter))
    if duplicate:
        flash('Ви вже надіслали скаргу на цей контент. Модератор її розгляне.', 'info')
        return redirect(back)

    if form.validate_on_submit():
        report = Report(reporter=current_user, post=post, comment=comment,
                        reason=form.reason.data, details=form.details.data or None)
        db.session.add(report)
        db.session.flush()
        _notify_admins(f'Нова скарга: {report.target_label} ({report.reason_label})',
                       url_for('admin_reports.index_view'))

        # автоматична модерація: багато скарг на пост -> ховаємо його до перевірки
        if post is not None:
            open_reports = db.session.scalar(db.select(db.func.count(Report.id)).where(
                Report.post_id == post.id, Report.status == STATUS_NEW))
            if open_reports >= AUTO_HIDE_THRESHOLD and post.is_active:
                post.is_active = False
                current_app.logger.warning('Пост #%s автоматично приховано: %s скарг', post.id, open_reports)
        db.session.commit()
        current_app.logger.info('%s поскаржився на %s', current_user.username, report.target_label)
        flash('Дякуємо! Скаргу надіслано модераторам.', 'success')
        return redirect(back)

    return render_template('moderation/report.html', form=form, post=post, comment=comment, back=back,
                           title='Скарга')


@moderation_bp.route('/post/<int:id>', methods=['GET', 'POST'])
@login_required
def report_post(id):
    post = db.get_or_404(Post, id)
    if post.user_id == current_user.id:
        abort(400)          # на власний пост скаржитись не можна
    return _handle_report(ReportForm(), post=post)


@moderation_bp.route('/comment/<int:id>', methods=['GET', 'POST'])
@login_required
def report_comment(id):
    comment = db.get_or_404(Comment, id)
    if comment.user_id == current_user.id:
        abort(400)
    return _handle_report(ReportForm(), comment=comment)
