"""ЛР10: власні CLI-команди Flask.

  flask make-admin olesia   — призначити користувача адміністратором
  flask seed-demo           — наповнити сайт демонстраційними даними (профілі, підписки, коментарі, лайки)
"""
import click

from app import db


def register_cli(app):

    @app.cli.command('make-admin')
    @click.argument('username')
    def make_admin(username):
        """Призначає користувачу роль admin."""
        from app.users.models import ROLE_ADMIN, User
        user = db.session.scalar(db.select(User).where(User.username == username))
        if user is None:
            click.echo(f'Користувача {username} не знайдено.')
            return
        user.role = ROLE_ADMIN
        db.session.commit()
        click.echo(f'{username} тепер адміністратор.')

    @app.cli.command('seed-demo')
    def seed_demo():
        """Демо-дані для презентації. Безпечно запускати кілька разів: дублікати не створюються."""
        from app.posts.models import Comment, Post, Tag
        from app.users.models import ROLE_ADMIN, User

        def get_user(username, email, password, **profile):
            user = db.session.scalar(db.select(User).where(User.username == username))
            if user is None:
                user = User(username=username, email=email)
                user.set_password(password)
                db.session.add(user)
            for key, value in profile.items():
                if not getattr(user, key):
                    setattr(user, key, value)
            return user

        olesia = get_user('olesia', 'olesia@example.com', 'olesia123', full_name='Олеся Андрієнко',
                          location='Івано-Франківськ', bio='Студентка-програмістка. Пишу про Flask, Python і бази даних 💻')
        olesia.role = ROLE_ADMIN
        andrii = get_user('andrii', 'andrii@example.com', 'andrii123', full_name='Андрій Коваль',
                          location='Львів', bio='Бекенд-розробник. Люблю SQL та чистий код.')
        maria = get_user('maria', 'maria@example.com', 'maria123', full_name='Марія Шевчук',
                         location='Київ', bio='Вчуся веб-розробці, цікавлюсь UX і фронтендом.')
        tester = get_user('tester', 'tester@example.com', 'tester123', full_name='Тестувальник',
                          bio='Перевіряю, щоб усе працювало ✅')
        ivan = get_user('ivan', 'ivan@example.com', 'ivan1234', full_name='Іван Бондар',
                        location='Одеса', bio='DevOps, Docker і автоматизація.')
        db.session.flush()

        # підписки
        for follower, followed in [(olesia, andrii), (olesia, maria), (andrii, olesia), (maria, olesia),
                                   (tester, olesia), (ivan, olesia), (ivan, andrii), (maria, andrii)]:
            follower.follow(followed)

        def tag(name):
            return db.session.scalar(db.select(Tag).where(Tag.name == name)) or Tag(name=name)

        demo_posts = [
            (ivan, 'Docker для Flask-проєкту за 10 хвилин', 'tech',
             '<p>Розповідаю, як <strong>загорнути Flask-застосунок у Docker</strong>:</p>'
             '<ol><li>Пишемо <code>Dockerfile</code></li><li>Додаємо <code>gunicorn</code></li>'
             '<li>Запускаємо <code>docker compose up</code></li></ol>'
             '<blockquote>Контейнер — це однакове середовище на будь-якому комп\'ютері.</blockquote>',
             ['docker', 'flask', 'devops']),
            (maria, 'Чому важливий зручний інтерфейс', 'publication',
             '<p>Користувач не читає інструкцій. Він <em>очікує</em>, що кнопка «Зберегти» буде там, де завжди.</p>'
             '<ul><li>Послідовність</li><li>Зворотний зв\'язок</li><li>Адаптивність</li></ul>',
             ['ux', 'frontend']),
            (andrii, 'Пагінація в SQLAlchemy 2.0', 'tech',
             '<p>У Flask-SQLAlchemy 3 для пагінації використовуємо <code>db.paginate(select(...))</code>. '
             'Метод сам додає <strong>LIMIT</strong> та <strong>OFFSET</strong> і рахує загальну кількість.</p>',
             ['sqlalchemy', 'python']),
        ]
        for author, title, category, content, tag_names in demo_posts:
            if not db.session.scalar(db.select(Post).where(Post.title == title)):
                db.session.add(Post(title=title, content=content, category=category, user=author,
                                    tags=[tag(n) for n in tag_names]))
        db.session.flush()

        posts = db.session.scalars(db.select(Post).order_by(Post.id)).all()
        users = [olesia, andrii, maria, tester, ivan]
        # лайки: кожен лайкає частину постів
        for i, post in enumerate(posts):
            for j, user in enumerate(users):
                if (i + j) % 2 == 0 and user not in post.liked_by and user.id != post.user_id:
                    post.liked_by.append(user)

        # коментарі (і одна відповідь), лише якщо коментарів ще немає
        if not db.session.scalar(db.select(db.func.count(Comment.id))):
            remarks = ['Дуже корисно, дякую! 🙌', 'Збережу собі, класне пояснення.',
                       'А можна приклад з тестами?', 'Підтримую, сам так роблю.']
            for i, post in enumerate(posts[:6]):
                commenter = users[(i + 1) % len(users)]
                if commenter.id == post.user_id:
                    commenter = users[(i + 2) % len(users)]
                comment = Comment(body=remarks[i % len(remarks)], post=post, user=commenter)
                db.session.add(comment)
                if i == 0 and post.user:
                    db.session.add(Comment(body='Дякую! Так, приклад з тестами буде в наступному пості 😉',
                                           post=post, user=post.user, parent=comment))
        db.session.commit()
        # ---------- додаткові розширення ----------
        from app.messages.models import Message
        from app.moderation.models import Report

        # налаштування «один до одного» для кожного користувача
        for user in users:
            user.get_settings()
        maria.settings.show_email = True

        # закладки (обране)
        for post in posts[:3]:
            if post not in olesia.saved_posts and post.user_id != olesia.id:
                olesia.saved_posts.append(post)

        # особисте листування
        if not db.session.scalar(db.select(db.func.count(Message.id))):
            dialog = [
                (andrii, olesia, 'Привіт! Бачив твій пост про міграції — дуже допоміг 🙌'),
                (olesia, andrii, 'Дякую! Радий, що знадобилось 😊'),
                (andrii, olesia, 'Підкажеш, як ти зробила пагінацію у стрічці?'),
                (maria, olesia, 'Олесю, можна твій конспект з Flask-Login?'),
            ]
            for sender, recipient, body in dialog:
                db.session.add(Message(sender=sender, recipient=recipient, body=body,
                                       is_read=recipient is not olesia))

        # одна скарга для демонстрації модерації
        if not db.session.scalar(db.select(db.func.count(Report.id))) and posts:
            target = next((p for p in posts if p.user_id == ivan.id), posts[-1])
            db.session.add(Report(reporter=tester, post=target, reason='spam',
                                  details='Схоже на рекламу (демо-скарга)'))
        db.session.commit()
        click.echo(f'Готово: {len(users)} користувачів, {len(posts)} постів, підписки, лайки, коментарі, '
                   'повідомлення, закладки та демо-скарга.')
