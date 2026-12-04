"""ЛР10: тести функцій соціальної мережі."""
import io
import json
import shutil
import tempfile
import unittest

from flask import g

from PIL import Image

from app import create_app, db, mail
from app.notifications.models import Notification
from app.posts.models import Comment, Post
from app.users.models import ROLE_ADMIN, User


def png_bytes(size=(40, 30), color=(200, 30, 30)):
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, 'PNG')
    buffer.seek(0)
    return buffer


class SocialTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app('testing')
        self.tmp = tempfile.mkdtemp()
        self.app.config.update(POST_UPLOAD_FOLDER=self.tmp, AVATAR_UPLOAD_FOLDER=self.tmp)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()
        self.olesia = self.make_user('olesia')
        self.andrii = self.make_user('andrii')
        self.maria = self.make_user('maria')
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- helpers ----------

    def make_user(self, name, **kwargs):
        user = User(username=name, email=f'{name}@example.com', **kwargs)
        user.set_password('secret123')
        db.session.add(user)
        return user

    def login_as(self, user):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
        # Тест тримає один контекст застосунку на всі запити, а Flask-Login кешує користувача в g.
        # Скидаємо кеш, щоб наступний запит прочитав нового користувача із сесії.
        g.pop('_login_user', None)

    def add_post(self, user, title='Пост', **kwargs):
        post = Post(title=title, content=kwargs.pop('content', '<p>Текст</p>'), category='tech', user=user, **kwargs)
        db.session.add(post)
        db.session.commit()
        return post

    def text(self, response):
        return response.get_data(as_text=True)

    # ---------- підписки та стрічка ----------

    def test_follow_and_unfollow_via_api(self):
        self.login_as(self.olesia)
        with mail.record_messages() as outbox:
            response = self.client.post('/api/v1/users/andrii/follow')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {'following': True, 'followers': 1})
        self.assertTrue(self.olesia.is_following(self.andrii))
        # сповіщення на сайті + електронний лист новому «підписаному»
        note = db.session.scalar(db.select(Notification))
        self.assertEqual((note.recipient, note.kind), (self.andrii, 'follow'))
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox[0].recipients, ['andrii@example.com'])
        self.assertIn('підписався', outbox[0].subject)

        response = self.client.delete('/api/v1/users/andrii/follow')
        self.assertEqual(response.get_json()['following'], False)
        self.assertFalse(self.olesia.is_following(self.andrii))

    def test_cannot_follow_yourself(self):
        self.login_as(self.olesia)
        response = self.client.post('/api/v1/users/olesia/follow')
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_feed_shows_followed_and_own_posts_only(self):
        self.add_post(self.andrii, 'Пост Андрія')
        self.add_post(self.maria, 'Пост Марії')
        self.add_post(self.olesia, 'Мій пост')
        self.olesia.follow(self.andrii)
        db.session.commit()
        self.login_as(self.olesia)
        html = self.text(self.client.get('/post/feed'))
        main_column = html[:html.index('Кого почитати')]   # бічний блок «Популярне» може містити інші пости
        self.assertIn('Пост Андрія', main_column)
        self.assertIn('Мій пост', main_column)
        self.assertNotIn('Пост Марії', main_column)

    def test_feed_requires_login(self):
        self.assertEqual(self.client.get('/post/feed').status_code, 302)

    # ---------- лайки ----------

    def test_like_and_unlike(self):
        post = self.add_post(self.andrii)
        self.login_as(self.olesia)
        self.assertEqual(self.client.post(f'/api/v1/posts/{post.id}/like').get_json(), {'liked': True, 'likes': 1})
        # повторний лайк нічого не змінює (ідемпотентність)
        self.assertEqual(self.client.post(f'/api/v1/posts/{post.id}/like').get_json()['likes'], 1)
        self.assertEqual(db.session.scalar(db.select(Notification.kind)), 'like')
        self.assertEqual(self.client.delete(f'/api/v1/posts/{post.id}/like').get_json(), {'liked': False, 'likes': 0})

    def test_like_requires_login_json_401(self):
        post = self.add_post(self.andrii)
        response = self.client.post(f'/api/v1/posts/{post.id}/like')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()['error']['status'], 401)

    # ---------- коментарі ----------

    def test_add_comment_and_reply_with_notifications(self):
        post = self.add_post(self.andrii)
        self.login_as(self.olesia)
        with mail.record_messages() as outbox:
            response = self.client.post(f'/post/{post.id}/comment', data={'body': 'Класний пост!'})
        self.assertEqual(response.status_code, 302)
        comment = db.session.scalar(db.select(Comment))
        self.assertEqual((comment.user, comment.post, comment.body), (self.olesia, post, 'Класний пост!'))
        self.assertEqual(len(outbox), 1)                          # лист автору поста
        self.assertIn('коментар', outbox[0].html)

        # відповідь (вкладений коментар) від maria
        self.login_as(self.maria)
        self.client.post(f'/post/{post.id}/comment', data={'body': 'Згодна!', 'parent_id': str(comment.id)})
        db.session.refresh(comment)
        self.assertEqual([r.body for r in comment.replies], ['Згодна!'])
        kinds = sorted(n.kind for n in db.session.scalars(db.select(Notification)).all())
        self.assertEqual(kinds, ['comment', 'comment', 'reply'])  # 2 автору поста + 1 відповідь
        html = self.text(self.client.get(f'/post/{post.id}'))
        self.assertIn('Класний пост!', html)
        self.assertIn('Згодна!', html)
        self.assertIn('comment-replies', html)

    def test_empty_comment_rejected(self):
        post = self.add_post(self.andrii)
        self.login_as(self.olesia)
        self.client.post(f'/post/{post.id}/comment', data={'body': ''})
        self.assertEqual(db.session.scalars(db.select(Comment)).all(), [])

    def test_comment_edit_and_delete_permissions(self):
        post = self.add_post(self.andrii)
        comment = Comment(body='Оригінал', post=post, user=self.olesia)
        db.session.add(comment)
        db.session.commit()
        # чужий коментар — 403
        self.login_as(self.maria)
        self.assertEqual(self.client.get(f'/post/comment/{comment.id}/edit').status_code, 403)
        self.assertEqual(self.client.post(f'/post/comment/{comment.id}/delete').status_code, 403)
        # автор може змінити
        self.login_as(self.olesia)
        self.client.post(f'/post/comment/{comment.id}/edit', data={'body': 'Виправлено'})
        db.session.refresh(comment)
        self.assertEqual(comment.body, 'Виправлено')
        # адміністратор може видалити
        admin = self.make_user('boss', role=ROLE_ADMIN)
        db.session.commit()
        self.login_as(admin)
        self.client.post(f'/post/comment/{comment.id}/delete')
        db.session.expire_all()
        self.assertIsNone(db.session.get(Comment, comment.id))

    def test_deleting_post_deletes_comments_and_likes(self):
        post = self.add_post(self.olesia)
        post.liked_by.append(self.andrii)
        db.session.add(Comment(body='x', post=post, user=self.andrii))
        db.session.commit()
        self.login_as(self.olesia)
        self.client.post(f'/post/{post.id}/delete')
        self.assertEqual(db.session.scalar(db.select(db.func.count(Comment.id))), 0)

    # ---------- пошук і пагінація ----------

    def test_search_posts_users_and_tags(self):
        self.add_post(self.andrii, 'Пагінація в SQLAlchemy')
        self.add_post(self.andrii, 'Щось інше')
        self.maria.bio = 'Люблю SQLAlchemy'
        db.session.commit()
        html = self.text(self.client.get('/search/?q=sqlalchemy'))
        self.assertIn('Пагінація в SQLAlchemy', html)
        self.assertNotIn('Щось інше', html)
        html = self.text(self.client.get('/search/?q=sqlalchemy&type=users'))
        self.assertIn('@maria', html)

    def test_search_is_safe_from_sql_injection(self):
        self.add_post(self.andrii, 'Безпечний пост')
        response = self.client.get("/search/?q=' OR 1=1 --")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Безпечний пост', self.text(response))   # рядок трактується як текст, а не SQL

    def test_pagination_of_posts(self):
        for i in range(7):                                       # POSTS_PER_PAGE = 3 у тестах
            self.add_post(self.andrii, f'Пост номер {i}')
        page1 = self.text(self.client.get('/post'))
        page3 = self.text(self.client.get('/post?page=3'))
        self.assertIn('Сторінка 1 з 3', page1)
        self.assertIn('Сторінка 3 з 3', page3)
        self.assertEqual(page3.count('sn-post-card'), 1)

    # ---------- безпека: XSS і файли ----------

    def test_xss_is_removed_from_post_content(self):
        self.login_as(self.olesia)
        evil = '<p onclick="steal()">Привіт</p><script>alert(1)</script><a href="javascript:alert(1)">тиць</a>'
        self.client.post('/post/create', data={'title': 'XSS', 'content': evil, 'category': 'tech',
                                               'publish_date': '2026-11-07T12:30', 'enabled': 'y'})
        post = db.session.scalar(db.select(Post))
        self.assertNotIn('<script', post.content)
        self.assertNotIn('onclick', post.content)
        self.assertNotIn('javascript:', post.content)
        self.assertIn('Привіт', post.content)
        html = self.text(self.client.get(f'/post/{post.id}'))
        self.assertNotIn('<script>alert(1)</script>', html)

    def test_upload_post_image(self):
        self.login_as(self.olesia)
        data = {'title': 'З картинкою', 'content': '<p>Фото</p>', 'category': 'tech',
                'publish_date': '2026-11-07T12:30', 'enabled': 'y', 'image': (png_bytes(), 'photo.png')}
        self.client.post('/post/create', data=data, content_type='multipart/form-data')
        post = db.session.scalar(db.select(Post))
        self.assertTrue(post.image.endswith('.jpg'))             # пересохранено як JPEG з випадковим іменем
        self.assertNotIn('photo', post.image)

    def test_fake_image_is_rejected(self):
        self.login_as(self.olesia)
        data = {'title': 'Підробка', 'content': '<p>x</p>', 'category': 'tech',
                'publish_date': '2026-11-07T12:30', 'enabled': 'y',
                'image': (io.BytesIO(b'<script>alert(1)</script>'), 'evil.png')}
        response = self.client.post('/post/create', data=data, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 200)
        self.assertIn('не є коректним зображенням', self.text(response))
        self.assertEqual(db.session.scalars(db.select(Post)).all(), [])

    # ---------- профіль ----------

    def test_profile_page_and_edit_profile_with_avatar(self):
        self.login_as(self.olesia)
        response = self.client.post('/users/edit-profile', data={
            'username': 'olesia', 'full_name': 'Олеся Андрієнко', 'location': 'Франківськ',
            'bio': 'Пишу на Flask', 'email_notifications': 'y', 'messages_from': 'everyone',
            'avatar': (png_bytes((400, 300)), 'me.png'),
        }, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.olesia)
        self.assertEqual(self.olesia.full_name, 'Олеся Андрієнко')
        with Image.open(f'{self.tmp}/{self.olesia.avatar}') as avatar:
            self.assertEqual(avatar.size, (256, 256))            # аватарку обрізано до квадрата
        html = self.text(self.client.get('/users/u/olesia'))
        for text in ('Олеся Андрієнко', 'Франківськ', 'Пишу на Flask', 'підписників'):
            self.assertIn(text, html)

    # ---------- адміністрування ----------

    def test_admin_panel_access(self):
        self.assertEqual(self.client.get('/admin/').status_code, 302)           # гість -> вхід
        self.login_as(self.maria)
        self.assertEqual(self.client.get('/admin/').status_code, 403)           # звичайний користувач
        self.maria.role = ROLE_ADMIN
        db.session.commit()
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Статистика активності', self.text(response))
        for url in ('/admin/admin_users/', '/admin/admin_posts/', '/admin/admin_comments/'):
            self.assertEqual(self.client.get(url).status_code, 200)

    # ---------- REST API ----------

    def test_api_posts_list_and_detail(self):
        post = self.add_post(self.andrii, 'API пост')
        data = self.client.get('/api/v1/posts').get_json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['title'], 'API пост')
        self.assertEqual(self.client.get(f'/api/v1/posts/{post.id}').get_json()['author'], 'andrii')
        missing = self.client.get('/api/v1/posts/999')
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.get_json()['error']['status'], 404)

    def test_api_create_update_delete_post(self):
        self.login_as(self.olesia)
        response = self.client.post('/api/v1/posts', data=json.dumps(
            {'title': 'Через API', 'content': '<p>ok</p><script>x</script>', 'category': 'news'}),
            content_type='application/json')
        self.assertEqual(response.status_code, 201)
        post_id = response.get_json()['id']
        self.assertNotIn('<script>', response.get_json()['content'])
        # валідація
        bad = self.client.post('/api/v1/posts', data=json.dumps({'title': 'x'}), content_type='application/json')
        self.assertEqual(bad.status_code, 400)
        # чужий пост змінити не можна
        self.login_as(self.maria)
        self.assertEqual(self.client.put(f'/api/v1/posts/{post_id}', data=json.dumps({'title': 'Злам'}),
                                         content_type='application/json').status_code, 403)
        # автор змінює й видаляє
        self.login_as(self.olesia)
        self.assertEqual(self.client.put(f'/api/v1/posts/{post_id}', data=json.dumps({'title': 'Оновлено'}),
                                         content_type='application/json').get_json()['title'], 'Оновлено')
        self.assertEqual(self.client.delete(f'/api/v1/posts/{post_id}').status_code, 204)

    def test_notifications_page_and_mark_read(self):
        self.olesia.follow(self.andrii)
        db.session.add(Notification(recipient=self.andrii, actor=self.olesia, kind='follow', message='Тест-сповіщення'))
        db.session.commit()
        self.login_as(self.andrii)
        html = self.text(self.client.get('/notifications/'))
        self.assertIn('Тест-сповіщення', html)
        self.assertIn('notif-badge', html)                      # дзвіночок з лічильником
        self.assertEqual(self.client.post('/api/v1/notifications/read').get_json(), {'unread': 0})
        self.assertNotIn('notif-badge', self.text(self.client.get('/notifications/')))


if __name__ == '__main__':
    unittest.main()
