import json
import os
import re
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from django.conf import settings
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_PILLOW_FORMATS = {'JPEG', 'PNG', 'WEBP'}

UPLOAD_FOLDERS = {
    'website_projects': 'uploads/website_projects',
    'graphic_covers': 'uploads/graphic_designs/covers',
    'graphic_gallery': 'uploads/graphic_designs/gallery',
}

MIME_BY_EXT = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
}


def sanitize_stem(filename: str) -> str:
    stem = Path(filename).stem.lower()
    stem = re.sub(r'[^a-z0-9]+', '-', stem).strip('-')
    return (stem or 'image')[:50]


def validate_image_file(uploaded_file) -> str:
    """
    Validates uploaded file extension, size limit, and real image integrity via Pillow.
    Returns normalized lowercase extension (e.g. '.webp').
    """
    if not uploaded_file:
        raise ValidationError('No image file provided.')

    ext = Path(uploaded_file.name or '').suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            f'Unsupported file type "{ext}". Allowed formats: JPG, JPEG, PNG, WEBP.'
        )

    max_bytes = getattr(settings, 'MAX_UPLOAD_SIZE_BYTES', 10 * 1024 * 1024)
    if uploaded_file.size > max_bytes:
        max_mb = getattr(settings, 'MAX_UPLOAD_SIZE_MB', 10)
        raise ValidationError(f'File size exceeds maximum limit of {max_mb} MB.')

    # Verify genuine image content using Pillow (reject spoofed/corrupted files)
    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            img_format = (img.format or '').upper()
            if img_format not in ALLOWED_PILLOW_FORMATS:
                raise ValidationError(
                    f'Invalid image format "{img_format}". Allowed: JPEG, PNG, WEBP.'
                )
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, Exception):
        raise ValidationError('Uploaded file is not a valid or readable image.')
    finally:
        uploaded_file.seek(0)

    return ext


def _upload_to_vercel_blob(file_bytes: bytes, pathname: str, content_type: str, token: str) -> str:
    """Uploads an image to Vercel Blob Storage using the official REST API."""
    url = f'https://blob.vercel-storage.com/{pathname}'
    req = urllib.request.Request(
        url,
        data=file_bytes,
        method='PUT',
        headers={
            'Authorization': f'Bearer {token}',
            'x-api-version': '7',
            'x-content-type': content_type,
            'x-add-random-suffix': 'false',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
            blob_url = payload.get('url', '')
            if not blob_url:
                raise ValidationError('Vercel Blob upload did not return a public URL.')
            return blob_url
    except urllib.error.HTTPError as exc:
        raise ValidationError(f'Cloud storage upload failed ({exc.code}).') from exc
    except Exception as exc:
        raise ValidationError('Cloud storage upload failed. Please try again.') from exc


def save_uploaded_image(uploaded_file, folder_key: str) -> str:
    """
    Validates and saves an uploaded image.
    - If BLOB_READ_WRITE_TOKEN is set (production Vercel Blob), uploads to cloud storage.
    - Otherwise saves to organized local media/uploads/ folder.
    Returns the public URL path stored in the database (never stores binary in DB).
    """
    if folder_key not in UPLOAD_FOLDERS:
        raise ValidationError(f'Invalid upload folder "{folder_key}".')

    ext = validate_image_file(uploaded_file)
    relative_dir = UPLOAD_FOLDERS[folder_key]
    safe_name = f'{sanitize_stem(uploaded_file.name)}-{uuid.uuid4().hex[:8]}{ext}'

    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if blob_token:
        uploaded_file.seek(0)
        file_bytes = uploaded_file.read()
        content_type = MIME_BY_EXT.get(ext, 'application/octet-stream')
        return _upload_to_vercel_blob(file_bytes, f'{relative_dir}/{safe_name}', content_type, blob_token)

    target_dir = Path(settings.MEDIA_ROOT) / relative_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name

    with open(target_path, 'wb') as dest:
        for chunk in uploaded_file.chunks():
            dest.write(chunk)

    return f'/media/{relative_dir}/{safe_name}'


def delete_uploaded_image(image_url_path: str) -> bool:
    """
    Safely deletes a file inside media/uploads/ if it exists (or Vercel Blob if configured).
    Never touches static /assets/ files or paths outside MEDIA_ROOT/uploads.
    """
    if not image_url_path:
        return False

    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if blob_token and image_url_path.startswith('https://') and '.blob.vercel-storage.com/' in image_url_path:
        try:
            req = urllib.request.Request(
                'https://blob.vercel-storage.com/delete',
                data=json.dumps({'urls': [image_url_path]}).encode('utf-8'),
                method='POST',
                headers={
                    'Authorization': f'Bearer {blob_token}',
                    'Content-Type': 'application/json',
                    'x-api-version': '7',
                },
            )
            with urllib.request.urlopen(req, timeout=15):
                return True
        except Exception:
            return False

    if not image_url_path.startswith('/media/uploads/'):
        return False

    rel_path = image_url_path[len('/media/'):]
    uploads_root = (Path(settings.MEDIA_ROOT) / 'uploads').resolve()
    candidate = (Path(settings.MEDIA_ROOT) / rel_path).resolve()

    try:
        candidate.relative_to(uploads_root)
    except ValueError:
        return False

    if candidate.is_file():
        os.remove(candidate)
        return True
    return False
