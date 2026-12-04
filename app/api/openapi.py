"""ЛР10: опис REST API у форматі OpenAPI 3 (для Swagger UI на сторінці /api/docs).

Специфікація — це звичайний словник Python, який віддається як JSON за адресою /api/v1/openapi.json.
Swagger UI читає її і будує інтерактивну документацію: кожен запит можна виконати кнопкою «Try it out».
"""


def _error(description):
    return {'description': description,
            'content': {'application/json': {'schema': {'$ref': '#/components/schemas/Error'}}}}


def _id_param(name='id', description='Ідентифікатор поста'):
    return {'name': name, 'in': 'path', 'required': True, 'description': description,
            'schema': {'type': 'integer'}}


USERNAME = {'name': 'username', 'in': 'path', 'required': True, 'description': "Ім'я користувача",
            'schema': {'type': 'string', 'example': 'andrii'}}


def json_body(schema_ref, example):
    return {'required': True, 'content': {'application/json': {
        'schema': {'$ref': schema_ref}, 'example': example}}}


def ok(schema_ref=None, description='Успішно', example=None):
    content = {'application/json': {}}
    if schema_ref:
        content['application/json']['schema'] = {'$ref': schema_ref}
    if example is not None:
        content['application/json']['example'] = example
    return {'description': description, 'content': content}


def build_spec():
    return {
        'openapi': '3.0.3',
        'info': {
            'title': 'Пітон-Соцмережа REST API',
            'version': '1.0.0',
            'description': (
                'REST API соціальної мережі (лабораторна робота №10).\n\n'
                '**Автентифікація:** сесія Flask-Login — спершу увійдіть на сайті в цьому ж браузері.\n\n'
                '**CSRF:** запити, що змінюють дані (POST, PUT, DELETE), мають містити заголовок '
                '`X-CSRFToken`. На цій сторінці він додається автоматично.'
            ),
        },
        'servers': [{'url': '/api/v1'}],
        'tags': [
            {'name': 'Пости'}, {'name': 'Лайки та обране'}, {'name': 'Коментарі'},
            {'name': 'Користувачі'}, {'name': 'Повідомлення'}, {'name': 'Сповіщення'},
        ],
        'paths': {
            '/posts': {
                'get': {'tags': ['Пости'], 'summary': 'Список постів з пагінацією',
                        'parameters': [{'name': 'page', 'in': 'query', 'schema': {'type': 'integer', 'default': 1}},
                                       {'name': 'per_page', 'in': 'query', 'schema': {'type': 'integer', 'maximum': 50}}],
                        'responses': {'200': ok('#/components/schemas/PostPage')}},
                'post': {'tags': ['Пости'], 'summary': 'Створити пост',
                         'requestBody': json_body('#/components/schemas/PostInput',
                                                  {'title': 'Пост через API', 'content': '<p>Привіт!</p>', 'category': 'tech'}),
                         'responses': {'201': ok('#/components/schemas/Post', 'Створено'),
                                       '400': _error('Помилка валідації'), '401': _error('Потрібен вхід')}},
            },
            '/posts/{id}': {
                'parameters': [_id_param()],
                'get': {'tags': ['Пости'], 'summary': 'Один пост',
                        'responses': {'200': ok('#/components/schemas/Post'), '404': _error('Не знайдено')}},
                'put': {'tags': ['Пости'], 'summary': 'Змінити пост (автор або адмін)',
                        'requestBody': json_body('#/components/schemas/PostInput', {'title': 'Новий заголовок'}),
                        'responses': {'200': ok('#/components/schemas/Post'), '400': _error('Помилка валідації'),
                                      '403': _error('Немає прав'), '404': _error('Не знайдено')}},
                'delete': {'tags': ['Пости'], 'summary': 'Видалити пост (автор або адмін)',
                           'responses': {'204': {'description': 'Видалено'}, '403': _error('Немає прав')}},
            },
            '/posts/{id}/like': {
                'parameters': [_id_param()],
                'post': {'tags': ['Лайки та обране'], 'summary': 'Поставити лайк',
                         'responses': {'200': ok(example={'liked': True, 'likes': 3}), '401': _error('Потрібен вхід')}},
                'delete': {'tags': ['Лайки та обране'], 'summary': 'Прибрати лайк',
                           'responses': {'200': ok(example={'liked': False, 'likes': 2})}},
            },
            '/posts/{id}/bookmark': {
                'parameters': [_id_param()],
                'post': {'tags': ['Лайки та обране'], 'summary': 'Зберегти в обране',
                         'responses': {'200': ok(example={'saved': True})}},
                'delete': {'tags': ['Лайки та обране'], 'summary': 'Прибрати з обраного',
                           'responses': {'200': ok(example={'saved': False})}},
            },
            '/posts/{id}/comments': {
                'parameters': [_id_param()],
                'get': {'tags': ['Коментарі'], 'summary': 'Коментарі поста',
                        'responses': {'200': ok(example={'items': [{'id': 1, 'body': 'Класно!', 'author': 'maria'}]})}},
                'post': {'tags': ['Коментарі'], 'summary': 'Додати коментар',
                         'requestBody': json_body('#/components/schemas/TextInput', {'body': 'Дуже корисно!'}),
                         'responses': {'201': ok(description='Створено'), '400': _error('Порожній коментар')}},
            },
            '/users/{username}': {
                'parameters': [USERNAME],
                'get': {'tags': ['Користувачі'], 'summary': 'Профіль користувача',
                        'responses': {'200': ok('#/components/schemas/User'), '404': _error('Не знайдено')}},
            },
            '/users/{username}/follow': {
                'parameters': [USERNAME],
                'post': {'tags': ['Користувачі'], 'summary': 'Підписатися',
                         'responses': {'200': ok(example={'following': True, 'followers': 4}),
                                       '400': _error('Не можна підписатися на себе')}},
                'delete': {'tags': ['Користувачі'], 'summary': 'Відписатися',
                           'responses': {'200': ok(example={'following': False, 'followers': 3})}},
            },
            '/messages/{username}': {
                'parameters': [USERNAME],
                'get': {'tags': ['Повідомлення'], 'summary': 'Історія діалогу',
                        'responses': {'200': ok(example={'items': [{'id': 1, 'body': 'Привіт!', 'sender': 'olesia'}]})}},
                'post': {'tags': ['Повідомлення'], 'summary': 'Надіслати особисте повідомлення (доставляється в реальному часі)',
                         'requestBody': json_body('#/components/schemas/TextInput', {'body': 'Привіт! Як справи?'}),
                         'responses': {'201': ok(description='Надіслано'), '400': _error('Порожнє повідомлення'),
                                       '403': _error('Користувач обмежив повідомлення')}},
            },
            '/notifications': {
                'get': {'tags': ['Сповіщення'], 'summary': 'Останні сповіщення',
                        'parameters': [{'name': 'unread', 'in': 'query', 'description': '1 — лише непрочитані',
                                        'schema': {'type': 'string', 'enum': ['0', '1']}}],
                        'responses': {'200': ok(example={'items': [{'id': 1, 'kind': 'like', 'message': '...'}]})}},
            },
            '/notifications/read': {
                'post': {'tags': ['Сповіщення'], 'summary': 'Позначити всі прочитаними',
                         'responses': {'200': ok(example={'unread': 0})}},
            },
        },
        'components': {
            'schemas': {
                'Error': {'type': 'object', 'properties': {'error': {'type': 'object', 'properties': {
                    'status': {'type': 'integer', 'example': 404},
                    'message': {'type': 'string', 'example': 'Ресурс не знайдено.'}}}}},
                'PostInput': {'type': 'object', 'properties': {
                    'title': {'type': 'string', 'minLength': 3, 'maxLength': 150},
                    'content': {'type': 'string', 'description': 'HTML (очищується від XSS)'},
                    'category': {'type': 'string', 'enum': ['news', 'publication', 'tech', 'other']}}},
                'TextInput': {'type': 'object', 'required': ['body'], 'properties': {
                    'body': {'type': 'string', 'maxLength': 2000}}},
                'Post': {'type': 'object', 'properties': {
                    'id': {'type': 'integer'}, 'title': {'type': 'string'}, 'category': {'type': 'string'},
                    'excerpt': {'type': 'string'}, 'content': {'type': 'string'}, 'author': {'type': 'string'},
                    'posted': {'type': 'string', 'format': 'date-time'},
                    'tags': {'type': 'array', 'items': {'type': 'string'}},
                    'likes': {'type': 'integer'}, 'liked': {'type': 'boolean'}, 'saved': {'type': 'boolean'},
                    'comments': {'type': 'integer'}, 'image': {'type': 'string', 'nullable': True},
                    'url': {'type': 'string'}}},
                'PostPage': {'type': 'object', 'properties': {
                    'items': {'type': 'array', 'items': {'$ref': '#/components/schemas/Post'}},
                    'page': {'type': 'integer'}, 'pages': {'type': 'integer'}, 'total': {'type': 'integer'},
                    'has_next': {'type': 'boolean'}, 'has_prev': {'type': 'boolean'}}},
                'User': {'type': 'object', 'properties': {
                    'id': {'type': 'integer'}, 'username': {'type': 'string'}, 'full_name': {'type': 'string'},
                    'bio': {'type': 'string'}, 'location': {'type': 'string'}, 'avatar': {'type': 'string'},
                    'followers': {'type': 'integer'}, 'following': {'type': 'integer'}, 'posts': {'type': 'integer'}}},
            },
        },
    }
