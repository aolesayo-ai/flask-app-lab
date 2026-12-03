"""ЛР10: безпечне завантаження й обробка зображень (Pillow).

Захист від небезпечних файлів:
  1) перевіряємо розширення (лише jpg/jpeg/png/webp/gif) — це робить форма (FileAllowed);
  2) відкриваємо файл через Pillow і перевіряємо, що це справді зображення
     (перейменований .exe чи .html з розширенням .jpg тут не пройде);
  3) не використовуємо ім'я файлу від користувача — генеруємо випадкове (uuid);
  4) пересохраняємо картинку заново: зменшуємо до потрібного розміру і прибираємо метадані.
"""
import os
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError


class InvalidImageError(ValueError):
    """Файл не є коректним зображенням."""


def _open_image(file_storage) -> Image.Image:
    try:
        image = Image.open(file_storage.stream)
        image.verify()                      # перевірка цілісності файлу
        file_storage.stream.seek(0)
        image = Image.open(file_storage.stream)
        image = ImageOps.exif_transpose(image)  # повертаємо фото з телефона правильною стороною
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise InvalidImageError('Файл не є коректним зображенням.') from exc
    return image.convert('RGB')


def save_image(file_storage, folder: str, max_size=(1200, 1200), square: int | None = None) -> str:
    """Зберігає зображення у folder (абсолютний шлях) і повертає ім'я нового файлу.

    max_size — найбільший розмір (пропорції зберігаються);
    square   — якщо задано, обрізає до квадрата square×square (для аватарок).
    """
    image = _open_image(file_storage)
    if square:
        image = ImageOps.fit(image, (square, square), Image.LANCZOS)
    else:
        image.thumbnail(max_size, Image.LANCZOS)

    os.makedirs(folder, exist_ok=True)
    filename = f'{uuid.uuid4().hex}.jpg'
    image.save(os.path.join(folder, filename), 'JPEG', quality=85, optimize=True)
    current_app.logger.info('Збережено зображення %s у %s', filename, folder)
    return filename


def delete_file(folder: str, filename: str | None) -> None:
    """Видаляє файл, якщо він існує (наприклад, стару аватарку чи картинку поста)."""
    if not filename:
        return
    path = os.path.join(folder, os.path.basename(filename))
    if os.path.isfile(path):
        os.remove(path)
