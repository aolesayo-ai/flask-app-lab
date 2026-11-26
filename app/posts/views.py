from flask import flash, redirect, render_template, url_for
# ЛР8 п.13: стратегії «жадібного» (попереднього) завантаження зв'язків:
#   joinedload   — підтягує пов'язаний об'єкт у ТОМУ Ж запиті через JOIN (для «одного»: автор)
#   selectinload — підтягує пов'язані списки ОДНИМ додатковим запитом WHERE ... IN (...) (для «багатьох»: теги)
from sqlalchemy.orm import joinedload, selectinload

from app import db

from . import post_bp
from .forms import CATEGORY_LABELS, DeleteForm, PostForm
from .models import Post, Tag


@post_bp.app_template_filter('post_category')
def post_category_label(value):
    return CATEGORY_LABELS.get(value, value or '—')


def _fill_post(post, form):
    """Переносить дані з форми в пост.

    populate_obj() тут не підходить: він записав би в post.tags список id (чисел),
    а не об'єкти Tag. Тому поля переносимо вручну.
    """
    # Один помічник і для створення, і для редагування — код не дублюється.
    post.title = form.title.data
    post.content = form.content.data
    post.category = form.category.data
    post.is_active = form.enabled.data          # поле форми enabled  -> колонка is_active
    post.posted = form.publish_date.data        # поле форми publish_date -> колонка posted
    # ЛР8: автор — просто записуємо номер користувача у зовнішній ключ user_id
    post.user_id = form.author_id.data
    # ЛР8: теги. Форма повертає список id, наприклад [1, 3], а зв'язку post.tags
    # потрібні ОБ'ЄКТИ Tag. Тому одним запитом WHERE id IN (1, 3) отримуємо самі теги.
    selected = form.tags.data or []             # якщо нічого не вибрано — порожній список
    post.tags = db.session.scalars(db.select(Tag).where(Tag.id.in_(selected))).all() if selected else []
    # присвоєння нового списку post.tags = [...] змушує SQLAlchemy самостійно
    # видалити старі рядки з post_tags і додати нові


# ---------- Read ----------

@post_bp.route('')
def all_posts():
    # ЛР8 п.13: оптимізований запит.
    # Без .options() шаблон, виводячи автора й теги КОЖНОГО поста, робив би окремі запити
    # до бази (проблема N+1: 1 запит на пости + по запиту на автора й теги кожного поста).
    # З .options() усього 2 запити:
    #   1) SELECT пости LEFT OUTER JOIN users     — joinedload(Post.user)
    #   2) SELECT теги WHERE post_id IN (...)     — selectinload(Post.tags)
    stmt = (db.select(Post)
            .options(joinedload(Post.user), selectinload(Post.tags))  # без N+1 запитів
            .where(Post.is_active.is_(True))      # лише видимі пости
            .order_by(Post.posted.desc()))        # нові зверху
    posts = db.session.scalars(stmt).all()
    return render_template('posts/posts.html', posts=posts, title='Пости')


@post_bp.route('/<int:id>')
def detail_post(id):
    post = db.get_or_404(Post, id)
    return render_template('posts/detail_post.html', post=post, title=post.title)


# ---------- Create ----------

@post_bp.route('/create', methods=['GET', 'POST'])
def add_post():
    form = PostForm()
    if form.validate_on_submit():
        post = Post()
        _fill_post(post, form)
        db.session.add(post)
        db.session.commit()
        flash('Post added successfully', 'success')
        return redirect(url_for('posts.all_posts'))  # PRG

    if form.is_submitted():
        flash('Пост не збережено: виправте помилки у формі.', 'error')
    return render_template('posts/add_post.html', form=form, title='Новий пост', post=None)


# ---------- Update ----------

@post_bp.route('/<int:id>/update', methods=['GET', 'POST'])
def edit_post(id):
    post = db.get_or_404(Post, id)
    form = PostForm(obj=post)

    if form.validate_on_submit():
        _fill_post(post, form)
        db.session.commit()
        flash('Post updated successfully', 'success')
        return redirect(url_for('posts.detail_post', id=post.id))

    if not form.is_submitted():
        # поля з іншими назвами, ніж у моделі, ініціалізуємо вручну
        form.publish_date.data = post.posted
        form.enabled.data = post.is_active
        form.author_id.data = post.user_id               # ЛР8: у списку вибрано поточного автора
        form.tags.data = [tag.id for tag in post.tags]   # ЛР8: поточні теги поста позначені галочками
    else:
        flash('Зміни не збережено: виправте помилки у формі.', 'error')
    return render_template('posts/add_post.html', form=form, title='Редагування поста', post=post)


# ---------- Delete ----------

@post_bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    post = db.get_or_404(Post, id)
    form = DeleteForm()

    if form.validate_on_submit():
        # ЛР8: під час видалення поста SQLAlchemy сам прибирає його рядки з post_tags,
        # а самі теги (таблиця tags) лишаються — вони можуть належати іншим постам
        db.session.delete(post)
        db.session.commit()
        flash(f'Пост «{post.title}» видалено.', 'success')
        return redirect(url_for('posts.all_posts'))

    return render_template('posts/delete_confirm.html', post=post, form=form, title='Видалення поста')
