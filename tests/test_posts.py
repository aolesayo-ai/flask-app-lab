import unittest

from flask import g
from datetime import datetime

from app import create_app, db
from app.posts.models import Post, Tag
from app.users.models import ROLE_ADMIN, User


class PostCrudTestCase(unittest.TestCase):
    """CRUD постів (ЛР6-8) з урахуванням ЛР10: автор — той, хто увійшов; права доступу."""

    def setUp(self):
        self.app = create_app('testing')
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()
        # тестові дані: 2 користувачі, адміністратор і 2 теги
        self.user1 = User(username='olesia', email='olesia@example.com', password='x')
        self.user2 = User(username='andrii', email='andrii@example.com', password='x')
        self.admin = User(username='boss', email='boss@example.com', password='x', role=ROLE_ADMIN)
        self.tag_python = Tag(name='python')
        self.tag_flask = Tag(name='flask')
        db.session.add_all([self.user1, self.user2, self.admin, self.tag_python, self.tag_flask])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    # ---------- helpers ----------

    def login_as(self, user):
        """Входимо без форми: Flask-Login зберігає id користувача в сесії під ключем _user_id."""
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
        # Тест тримає один контекст застосунку на всі запити, а Flask-Login кешує користувача в g.
        # Скидаємо кеш, щоб наступний запит прочитав нового користувача із сесії.
        g.pop('_login_user', None)

    def post_data(self, **overrides):
        data = {
            'title': 'Перший пост',
            'content': '<p>Текст <strong>першого</strong> поста</p>',
            'category': 'news',
            'publish_date': '2026-11-07T12:30',
            'enabled': 'y',
        }
        data.update(overrides)
        return data

    def add(self, **kwargs):
        values = {'title': 'Пост', 'content': 'Контент', 'category': 'tech', 'user': self.user1}
        values.update(kwargs)
        post = Post(**values)
        db.session.add(post)
        db.session.commit()
        return post

    def text(self, response):
        return response.get_data(as_text=True)

    # ---------- Model ----------

    def test_model_defaults_and_relations(self):
        post = self.add(tags=[self.tag_python, self.tag_flask])
        self.assertTrue(post.is_active)
        self.assertIsInstance(post.posted, datetime)
        self.assertEqual(post.user.username, 'olesia')
        self.assertIn(post, self.user1.posts)                  # один до багатьох
        self.assertEqual({t.name for t in post.tags}, {'python', 'flask'})
        self.assertIn(post, self.tag_python.posts)             # багато до багатьох

    # ---------- Create ----------

    def test_create_requires_login(self):
        response = self.client.get('/post/create')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/users/login', response.location)

    def test_create_form_page(self):
        self.login_as(self.user1)
        response = self.client.get('/post/create')
        self.assertEqual(response.status_code, 200)
        html = self.text(response)
        for field in ('title', 'content', 'category', 'publish_date', 'image', 'tags', 'new_tags', 'enabled'):
            self.assertIn(f'name="{field}"', html)
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('ckeditor', html.lower())                # візуальний редактор
        self.assertIn('#python', html)                         # теги з БД

    def test_create_post_author_is_current_user(self):
        self.login_as(self.user2)
        response = self.client.post('/post/create', data=self.post_data())
        self.assertEqual(response.status_code, 302)            # PRG
        post = db.session.scalar(db.select(Post))
        self.assertEqual(post.title, 'Перший пост')
        self.assertEqual(post.user, self.user2)
        self.assertEqual(post.posted, datetime(2026, 11, 7, 12, 30))
        self.assertIn('<strong>першого</strong>', post.content)
        self.assertIn('Post added successfully', self.text(self.client.get(response.location)))

    def test_create_post_with_existing_and_new_tags(self):
        self.login_as(self.user1)
        data = self.post_data(new_tags='Django, #python, нове-тег')
        data['tags'] = [str(self.tag_flask.id)]
        self.client.post('/post/create', data=data)
        post = db.session.scalar(db.select(Post))
        self.assertEqual({t.name for t in post.tags}, {'flask', 'django', 'python', 'нове-тег'})
        self.assertEqual(db.session.scalar(db.select(db.func.count(Tag.id))), 4)  # python не продубльовано

    def test_create_post_validation(self):
        self.login_as(self.user1)
        response = self.client.post('/post/create', data=self.post_data(title='', content='<p>&nbsp;</p>'))
        self.assertEqual(response.status_code, 200)
        html = self.text(response)
        self.assertIn('Вкажіть заголовок', html)
        self.assertIn('Додайте текст поста', html)              # порожній HTML з редактора не проходить
        self.assertEqual(db.session.scalars(db.select(Post)).all(), [])

    # ---------- Read ----------

    def test_list_shows_only_active_posts_newest_first(self):
        self.add(title='Старий', posted=datetime(2025, 1, 1))
        self.add(title='Новий', posted=datetime(2026, 1, 1))
        self.add(title='Прихований', is_active=False)
        html = self.text(self.client.get('/post'))
        self.assertIn('Старий', html)
        self.assertNotIn('Прихований', html)
        self.assertLess(html.index('Новий'), html.index('Старий'))
        self.assertIn('img/tech.jpg', html)  # картинка відповідає категорії поста
        self.assertIn('Add Post', html)

    def test_list_truncates_content(self):
        self.add(content='a' * 160 + 'ХВІСТ')
        self.assertNotIn('ХВІСТ', self.text(self.client.get('/post')))

    def test_detail_post_shows_author_tags_and_owner_buttons(self):
        post = self.add(title='Деталі', content='Повний текст', user=self.user2, tags=[self.tag_flask])
        html = self.text(self.client.get(f'/post/{post.id}'))
        for text in ('Деталі', 'Повний текст', 'andrii', 'Технології', '#flask'):
            self.assertIn(text, html)
        self.assertNotIn('>Edit<', html)                       # гість не бачить кнопок керування
        self.login_as(self.user2)
        self.assertIn('>Edit<', self.text(self.client.get(f'/post/{post.id}')))

    def test_detail_not_found(self):
        response = self.client.get('/post/999')
        self.assertEqual(response.status_code, 404)
        self.assertIn('Сторінку не знайдено', self.text(response))

    def test_hidden_post_visible_only_to_author(self):
        post = self.add(is_active=False)
        self.assertEqual(self.client.get(f'/post/{post.id}').status_code, 404)
        self.login_as(self.user1)
        self.assertEqual(self.client.get(f'/post/{post.id}').status_code, 200)

    # ---------- Update ----------

    def test_edit_form_prefilled(self):
        post = self.add(title='Старий заголовок', posted=datetime(2026, 5, 1, 9, 15), tags=[self.tag_python])
        self.login_as(self.user1)
        html = self.text(self.client.get(f'/post/{post.id}/update'))
        self.assertIn('value="Старий заголовок"', html)
        self.assertIn('value="2026-05-01T09:15"', html)
        self.assertRegex(html, rf'<input checked[^>]*name="tags"[^>]*value="{self.tag_python.id}"')

    def test_update_post_by_author(self):
        post = self.add(tags=[self.tag_python])
        self.login_as(self.user1)
        data = self.post_data(title='Оновлено', category='other', publish_date='2026-01-02T03:04')
        data['tags'] = [str(self.tag_flask.id)]
        response = self.client.post(f'/post/{post.id}/update', data=data)
        self.assertEqual(response.status_code, 302)
        db.session.refresh(post)
        self.assertEqual(post.title, 'Оновлено')
        self.assertEqual(post.posted, datetime(2026, 1, 2, 3, 4))
        self.assertEqual(post.user, self.user1)                # автор не змінюється
        self.assertEqual([t.name for t in post.tags], ['flask'])

    def test_update_can_hide_post(self):
        post = self.add()
        self.login_as(self.user1)
        self.client.post(f'/post/{post.id}/update', data=self.post_data(enabled=''))
        db.session.refresh(post)
        self.assertFalse(post.is_active)

    def test_other_user_cannot_edit_or_delete(self):
        post = self.add()                                      # автор user1
        self.login_as(self.user2)
        self.assertEqual(self.client.get(f'/post/{post.id}/update').status_code, 403)
        self.assertEqual(self.client.post(f'/post/{post.id}/delete').status_code, 403)
        self.assertIsNotNone(db.session.get(Post, post.id))

    def test_admin_can_edit_any_post(self):
        post = self.add()
        self.login_as(self.admin)
        response = self.client.post(f'/post/{post.id}/update', data=self.post_data(title='Модерація'))
        self.assertEqual(response.status_code, 302)
        db.session.refresh(post)
        self.assertEqual(post.title, 'Модерація')

    def test_update_not_found(self):
        self.login_as(self.user1)
        self.assertEqual(self.client.get('/post/42/update').status_code, 404)

    # ---------- Delete ----------

    def test_delete_confirm_page(self):
        post = self.add(title='На видалення')
        self.login_as(self.user1)
        response = self.client.get(f'/post/{post.id}/delete')
        self.assertEqual(response.status_code, 200)
        self.assertIn('На видалення', self.text(response))
        self.assertIsNotNone(db.session.get(Post, post.id))    # GET нічого не видаляє

    def test_delete_post_keeps_tags(self):
        post = self.add(tags=[self.tag_python])
        post_id = post.id
        self.login_as(self.user1)
        response = self.client.post(f'/post/{post_id}/delete')
        self.assertEqual(response.status_code, 302)
        db.session.expire_all()
        self.assertIsNone(db.session.get(Post, post_id))
        self.assertIsNotNone(db.session.get(Tag, self.tag_python.id))  # тег лишається
        self.assertIn('видалено', self.text(self.client.get('/post')))

    def test_delete_not_found(self):
        self.login_as(self.user1)
        self.assertEqual(self.client.post('/post/7/delete').status_code, 404)


if __name__ == '__main__':
    unittest.main()
