"""ЛР10: тести додаткових розширень — повідомлення, реальний час, обране, рекомендації,
скарги й модерація, налаштування «один до одного», Swagger/OpenAPI."""
import json
import unittest

from flask import g

from app import create_app, db, mail, socketio
from app.messages.models import Message
from app.moderation.models import AUTO_HIDE_THRESHOLD, STATUS_NEW, STATUS_RESOLVED, Report
from app.notifications.models import Notification
from app.posts.models import Comment, Post, Tag
from app.users.models import ROLE_ADMIN, User, UserSettings


class ExtrasTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app('testing')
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
        g.pop('_login_user', None)

    def add_post(self, user, title='Пост', **kwargs):
        post = Post(title=title, content='<p>Текст</p>', category=kwargs.pop('category', 'tech'), user=user, **kwargs)
        db.session.add(post)
        db.session.commit()
        return post

    def socket_for(self, user):
        """WebSocket-клієнт від імені користувача (використовує кукі сесії HTTP-клієнта)."""
        self.login_as(user)
        socket = socketio.test_client(self.app, flask_test_client=self.client)
        g.pop('_login_user', None)
        return socket

    def text(self, response):
        return response.get_data(as_text=True)

    @staticmethod
    def payload(event):
        """Дані події з тестового клієнта Socket.IO (args буває списком або одразу словником)."""
        args = event['args']
        return args[0] if isinstance(args, list) else args

    # ---------- зв'язок «один до одного»: налаштування ----------

    def test_user_settings_one_to_one(self):
        settings = self.olesia.get_settings()
        db.session.commit()
        self.assertIsInstance(self.olesia.settings, UserSettings)         # один об'єкт, а не список
        self.assertIs(settings.user, self.olesia)
        self.assertEqual(settings.messages_from, 'everyone')
        self.assertIs(self.olesia.get_settings(), settings)               # другий рядок не створюється
        self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(UserSettings)), 1)

    def test_edit_privacy_settings(self):
        self.login_as(self.olesia)
        self.client.post('/users/edit-profile', data={
            'username': 'olesia', 'messages_from': 'nobody', 'show_email': 'y', 'email_notifications': 'y'})
        settings = db.session.get(UserSettings, self.olesia.id)
        self.assertEqual(settings.messages_from, 'nobody')
        self.assertTrue(settings.show_email)
        self.assertFalse(settings.email_on_message)                        # галочку не поставили
        self.assertIn('olesia@example.com', self.text(self.client.get('/users/u/olesia')))

    # ---------- особисті повідомлення ----------

    def test_send_message_via_form_and_read(self):
        self.login_as(self.olesia)
        with mail.record_messages() as outbox:
            response = self.client.post('/messages/andrii', data={'body': 'Привіт, Андрію!'})
        self.assertEqual(response.status_code, 302)
        message = db.session.scalar(db.select(Message))
        self.assertEqual((message.sender, message.recipient, message.is_read), (self.olesia, self.andrii, False))
        self.assertEqual(len(outbox), 1)                                   # лист отримувачу
        # отримувач бачить значок непрочитаного, відкриває чат — повідомлення стає прочитаним
        self.login_as(self.andrii)
        self.assertIn('Привіт, Андрію!', self.text(self.client.get('/messages/')))
        self.assertIn('Привіт, Андрію!', self.text(self.client.get('/messages/olesia')))
        db.session.refresh(message)
        self.assertTrue(message.is_read)

    def test_send_message_via_api_and_privacy(self):
        self.login_as(self.olesia)
        response = self.client.post('/api/v1/messages/andrii', data=json.dumps({'body': 'Через API'}),
                                    content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()['body'], 'Через API')
        history = self.client.get('/api/v1/messages/andrii').get_json()['items']
        self.assertEqual([m['body'] for m in history], ['Через API'])
        # andrii приймає повідомлення лише від тих, на кого підписаний
        self.andrii.get_settings().messages_from = 'following'
        db.session.commit()
        blocked = self.client.post('/api/v1/messages/andrii', data=json.dumps({'body': 'x'}),
                                   content_type='application/json')
        self.assertEqual(blocked.status_code, 403)
        self.andrii.follow(self.olesia)
        db.session.commit()
        allowed = self.client.post('/api/v1/messages/andrii', data=json.dumps({'body': 'Тепер можна'}),
                                   content_type='application/json')
        self.assertEqual(allowed.status_code, 201)

    def test_cannot_message_yourself_or_empty(self):
        self.login_as(self.olesia)
        self.assertEqual(self.client.post('/api/v1/messages/olesia', data=json.dumps({'body': 'я'}),
                                          content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post('/api/v1/messages/andrii', data=json.dumps({'body': '  '}),
                                          content_type='application/json').status_code, 400)

    # ---------- реальний час (WebSocket) ----------

    def test_guest_cannot_connect_to_socket(self):
        socket = socketio.test_client(self.app, flask_test_client=self.client)
        self.assertFalse(socket.is_connected())

    def test_message_is_delivered_in_real_time(self):
        andrii_socket = self.socket_for(self.andrii)
        self.assertTrue(andrii_socket.is_connected())
        self.login_as(self.olesia)
        self.client.post('/api/v1/messages/andrii', data=json.dumps({'body': 'Миттєво!'}),
                         content_type='application/json')
        events = [e for e in andrii_socket.get_received() if e['name'] == 'message']
        self.assertEqual(len(events), 1)
        payload = self.payload(events[0])
        self.assertEqual((payload['body'], payload['sender'], payload['unread']), ('Миттєво!', 'olesia', 1))

    def test_notification_is_pushed_in_real_time(self):
        post = self.add_post(self.andrii)
        andrii_socket = self.socket_for(self.andrii)
        self.login_as(self.olesia)
        self.client.post(f'/api/v1/posts/{post.id}/like')
        events = [e for e in andrii_socket.get_received() if e['name'] == 'notification']
        self.assertEqual(len(events), 1)
        self.assertEqual(self.payload(events[0])['kind'], 'like')
        self.assertEqual(self.payload(events[0])['unread'], 1)

    def test_typing_indicator_event(self):
        andrii_socket = self.socket_for(self.andrii)
        olesia_socket = self.socket_for(self.olesia)
        olesia_socket.emit('typing', {'to': self.andrii.id})
        events = [e for e in andrii_socket.get_received() if e['name'] == 'typing']
        self.assertEqual(self.payload(events[0]), {'from': 'olesia'})

    # ---------- обране ----------

    def test_bookmark_and_saved_page(self):
        post = self.add_post(self.andrii, 'Цікава стаття')
        self.add_post(self.andrii, 'Інший пост')
        self.login_as(self.olesia)
        self.assertEqual(self.client.post(f'/api/v1/posts/{post.id}/bookmark').get_json(), {'saved': True})
        self.assertTrue(self.olesia.has_saved(post))
        html = self.text(self.client.get('/post/saved'))
        self.assertIn('Цікава стаття', html)
        self.assertNotIn('Інший пост', html)
        self.assertEqual(self.client.delete(f'/api/v1/posts/{post.id}/bookmark').get_json(), {'saved': False})
        self.assertIn('Тут поки порожньо', self.text(self.client.get('/post/saved')))

    def test_saved_requires_login(self):
        self.assertEqual(self.client.get('/post/saved').status_code, 302)
        post = self.add_post(self.andrii)
        self.assertEqual(self.client.post(f'/api/v1/posts/{post.id}/bookmark').status_code, 401)

    # ---------- рекомендації ----------

    def test_popular_posts_in_feed(self):
        hit = self.add_post(self.andrii, 'Хіт тижня')
        hit.liked_by.extend([self.maria, self.andrii])
        self.add_post(self.maria, 'Тихий пост')
        mine = self.add_post(self.olesia, 'Мій власний')
        mine.liked_by.append(self.andrii)
        db.session.commit()
        self.login_as(self.olesia)
        html = self.text(self.client.get('/post/feed'))
        popular_block = html[html.index('Популярне'):]
        self.assertIn('Хіт тижня', popular_block)
        self.assertNotIn('Мій власний', popular_block)                      # власні пости не рекомендуємо
        self.assertLess(popular_block.index('Хіт тижня'), popular_block.index('Тихий пост'))

    def test_related_posts_by_tags(self):
        flask_tag, sql_tag = Tag(name='flask'), Tag(name='sql')
        main = self.add_post(self.andrii, 'Основний', tags=[flask_tag])
        self.add_post(self.maria, 'Теж про flask', tags=[flask_tag])
        self.add_post(self.maria, 'Про SQL', tags=[sql_tag], category='news')
        html = self.text(self.client.get(f'/post/{main.id}'))
        related = html[html.index('Схожі пости'):]
        self.assertLess(related.index('Теж про flask'), related.index('Про SQL'))

    # ---------- скарги та модерація ----------

    def test_report_post_and_duplicate(self):
        post = self.add_post(self.andrii)
        admin = self.make_user('boss', role=ROLE_ADMIN)
        db.session.commit()
        self.login_as(self.olesia)
        self.assertEqual(self.client.get(f'/report/post/{post.id}').status_code, 200)
        self.client.post(f'/report/post/{post.id}', data={'reason': 'spam', 'details': 'Реклама'})
        report = db.session.scalar(db.select(Report))
        self.assertEqual((report.reporter, report.post, report.reason, report.status),
                         (self.olesia, post, 'spam', STATUS_NEW))
        # адміністратор отримав внутрішнє сповіщення
        self.assertEqual(db.session.scalar(db.select(Notification.recipient_id).where(
            Notification.kind == 'report')), admin.id)
        # повторна скарга від тієї ж людини не створюється
        self.client.post(f'/report/post/{post.id}', data={'reason': 'abuse'})
        self.assertEqual(db.session.scalar(db.select(db.func.count(Report.id))), 1)

    def test_cannot_report_own_post(self):
        post = self.add_post(self.olesia)
        self.login_as(self.olesia)
        self.assertEqual(self.client.get(f'/report/post/{post.id}').status_code, 400)

    def test_post_auto_hidden_after_many_reports(self):
        post = self.add_post(self.andrii)
        reporters = [self.olesia, self.maria, self.make_user('ivan')]
        db.session.commit()
        self.assertEqual(len(reporters), AUTO_HIDE_THRESHOLD)
        for user in reporters:
            self.login_as(user)
            self.client.post(f'/report/post/{post.id}', data={'reason': 'abuse'})
        db.session.refresh(post)
        self.assertFalse(post.is_active)                                   # пост приховано до перевірки
        self.login_as(self.olesia)
        self.assertEqual(self.client.get(f'/post/{post.id}').status_code, 404)

    def test_report_comment_and_admin_resolves(self):
        post = self.add_post(self.andrii)
        comment = Comment(body='Образливий коментар', post=post, user=self.maria)
        admin = self.make_user('boss', role=ROLE_ADMIN)
        db.session.add(comment)
        db.session.commit()
        self.login_as(self.olesia)
        self.client.post(f'/report/comment/{comment.id}', data={'reason': 'abuse'})
        report = db.session.scalar(db.select(Report))
        # адміністратор у Flask-Admin застосовує дію «Приховати контент»
        self.login_as(admin)
        self.assertEqual(self.client.get('/admin/admin_reports/').status_code, 200)
        self.client.post('/admin/admin_reports/action/', data={'action': 'hide', 'rowid': str(report.id)})
        db.session.expire_all()
        report = db.session.get(Report, report.id)
        self.assertEqual(report.status, STATUS_RESOLVED)
        self.assertEqual(report.resolved_by_id, admin.id)
        self.assertIsNone(db.session.get(Comment, comment.id))              # коментар видалено

    # ---------- Swagger / OpenAPI ----------

    def test_openapi_spec_and_swagger_page(self):
        spec = self.client.get('/api/v1/openapi.json').get_json()
        self.assertEqual(spec['openapi'], '3.0.3')
        for path in ('/posts', '/posts/{id}', '/posts/{id}/like', '/posts/{id}/bookmark',
                     '/messages/{username}', '/users/{username}/follow', '/notifications'):
            self.assertIn(path, spec['paths'])
        html = self.text(self.client.get('/api/docs'))
        self.assertIn('swagger-ui', html)
        self.assertIn('/api/v1/openapi.json', html)


if __name__ == '__main__':
    unittest.main()
