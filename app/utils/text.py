"""ЛР10: робота з HTML-вмістом, який створюється у візуальному редакторі CKEditor.

Захист від XSS: користувач може вставити в редактор <script> чи onclick="...".
Тому перед збереженням HTML «очищаємо» бібліотекою bleach і лишаємо тільки безпечні теги
та атрибути зі «білого списку». Усе інше видаляється.
"""
import bleach

# теги, які дозволено в тексті поста (форматування, списки, посилання, цитати, код)
ALLOWED_TAGS = [
    'p', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'strike', 'sub', 'sup',
    'h2', 'h3', 'h4', 'blockquote', 'code', 'pre', 'hr',
    'ul', 'ol', 'li', 'a', 'span', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
]
# дозволені атрибути для конкретних тегів (жодних onclick, style з expression тощо)
ALLOWED_ATTRIBUTES = {
    'a': ['href', 'title', 'target', 'rel'],
    'span': ['class'],
    'code': ['class'],
}
# дозволені протоколи посилань: javascript:... буде відкинуто
ALLOWED_PROTOCOLS = ['http', 'https', 'mailto']


def sanitize_html(html: str | None) -> str:
    """Очищає HTML від небезпечного вмісту і робить посилання безпечними (rel="nofollow")."""
    cleaned = bleach.clean(html or '', tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES,
                           protocols=ALLOWED_PROTOCOLS, strip=True)
    return bleach.linkify(cleaned, callbacks=[bleach.callbacks.nofollow, bleach.callbacks.target_blank])


def html_to_text(html: str | None) -> str:
    """Перетворює HTML на звичайний текст (для коротких анонсів і пошуку)."""
    text = bleach.clean(html or '', tags=[], strip=True)
    return ' '.join(text.replace('&nbsp;', ' ').split())
