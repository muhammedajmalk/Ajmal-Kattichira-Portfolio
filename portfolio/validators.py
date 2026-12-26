import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from django.conf import settings
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.avif'}
ALLOWED_PILLOW_FORMATS = {'JPEG', 'PNG', 'WEBP', 'AVIF'}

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
    '.avif': 'image/avif',
}

ALLOWED_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/avif']


def _is_valid_avif_header(header_bytes: bytes) -> bool:
    """Validates ISO-BMFF AVIF container magic bytes when Pillow lacks an AVIF codec."""
    if len(header_bytes) < 12:
        return False
    if header_bytes[4:8] != b'ftyp':
        return False
    brands = header_bytes[8:64]
    return any(brand in brands for brand in (b'avif', b'avis', b'mif1', b'miaf'))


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
            f'Unsupported file type "{ext}". Allowed formats: JPG, JPEG, PNG, WEBP, AVIF.'
        )

    max_bytes = getattr(settings, 'MAX_UPLOAD_SIZE_BYTES', 25 * 1024 * 1024)
    if uploaded_file.size > max_bytes:
        max_mb = getattr(settings, 'MAX_UPLOAD_SIZE_MB', 25)
        raise ValidationError(f'File size exceeds maximum limit of {max_mb} MB.')

    # Verify genuine image content using Pillow (with ISO-BMFF fallback for AVIF)
    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            img_format = (img.format or '').upper()
            if img_format not in ALLOWED_PILLOW_FORMATS:
                raise ValidationError(
                    f'Invalid image format "{img_format}". Allowed: JPEG, PNG, WEBP, AVIF.'
                )
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, Exception):
        if ext == '.avif':
            uploaded_file.seek(0)
            header = uploaded_file.read(64)
            if not _is_valid_avif_header(header):
                raise ValidationError('Uploaded AVIF file is not a valid or readable image.')
        else:
            raise ValidationError('Uploaded file is not a valid or readable image.')
    finally:
        uploaded_file.seek(0)

    return ext


def create_upload_grant_token(
    admin,
    allowed_folders: list[str] | tuple[str, ...] | None = None,
    max_bytes: int | None = None,
    ttl_seconds: int = 600,
) -> str:
    """
    Creates a short-lived HMAC-SHA256 upload grant token for api/blob-upload.mjs.
    Signed strictly with settings.SECRET_KEY; never contains BLOB_READ_WRITE_TOKEN.
    """
    folders = [f for f in (allowed_folders or UPLOAD_FOLDERS.keys()) if f in UPLOAD_FOLDERS]
    if not folders:
        folders = list(UPLOAD_FOLDERS.keys())
    effective_max = int(max_bytes or getattr(settings, 'MAX_BLOB_UPLOAD_BYTES', 50 * 1024 * 1024))
    payload = {
        'scope': 'vercel_blob_upload',
        'admin_id': admin.id,
        'username': admin.username,
        'allowed_folders': folders,
        'max_bytes': effective_max,
        'exp': int(time.time()) + int(ttl_seconds),
    }
    raw_json = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
    payload_b64 = base64.urlsafe_b64encode(raw_json).decode('ascii').rstrip('=')
    sig_hex = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        payload_b64.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    return f'{payload_b64}.{sig_hex}'


def verify_upload_grant_token(token: str) -> dict | None:
    """Verifies an HMAC-SHA256 upload grant token issued by create_upload_grant_token()."""
    if not token or not isinstance(token, str):
        return None
    parts = token.strip().split('.')
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    payload_b64, provided_sig = parts
    if not re.match(r'^[a-fA-F0-9]{64}$', provided_sig):
        return None
    expected_sig = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        payload_b64.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(provided_sig.lower(), expected_sig.lower()):
        return None
    try:
        padded = payload_b64 + '=' * ((4 - len(payload_b64) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get('scope') != 'vercel_blob_upload':
        return None
    if not payload.get('admin_id') or not payload.get('username'):
        return None
    exp = payload.get('exp')
    if not isinstance(exp, (int, float)) or exp <= time.time():
        return None
    return payload


def validate_blob_upload_pathname(pathname: str, allowed_folders: list[str] | tuple[str, ...] | None = None) -> tuple[str, str]:
    """
    Validates a client-requested Vercel Blob upload pathname.
    Rejects traversal, disallowed folders, unsafe chars, and non-image extensions.
    Returns (folder_key, clean_pathname).
    """
    clean = str(pathname or '').strip()
    if (
        not clean
        or clean.startswith('/')
        or '..' in clean
        or '\\' in clean
        or '\x00' in clean
        or not re.match(r'^[a-zA-Z0-9._/-]+$', clean)
    ):
        raise ValidationError('Invalid upload path.')

    matched_folder = None
    rel_filename = ''
    for folder_key, rel_dir in UPLOAD_FOLDERS.items():
        prefix = f'{rel_dir}/'
        if clean.startswith(prefix):
            matched_folder = folder_key
            rel_filename = clean[len(prefix):]
            break

    if not matched_folder:
        raise ValidationError('Upload path is outside permitted portfolio upload folders.')
    if allowed_folders and matched_folder not in allowed_folders:
        raise ValidationError(f'Upload token is not authorized for folder "{matched_folder}".')
    if not rel_filename or '/' in rel_filename or rel_filename.startswith('.'):
        raise ValidationError('Upload filename must be a single safe file inside the target folder.')

    ext = Path(rel_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            f'Unsupported image format "{ext or "unknown"}". Allowed formats: JPG, JPEG, PNG, WebP, AVIF.'
        )

    return matched_folder, clean


def generate_vercel_blob_client_token(
    *,
    pathname: str,
    read_write_token: str,
    allowed_content_types: list[str] | None = None,
    maximum_size_in_bytes: int | None = None,
    add_random_suffix: bool = True,
    allow_overwrite: bool = False,
    cache_control_max_age: int = 31536000,
    valid_until_ms: int | None = None,
) -> str:
    """
    Generates a scoped Vercel Blob client token compatible with `@vercel/blob/client` `upload()`.
    Matches `@vercel/blob/client`'s `generateClientTokenFromReadWriteToken()` bit-for-bit.
    Keeps BLOB_READ_WRITE_TOKEN strictly server-side.
    """
    token = str(read_write_token or '').strip()
    parts = token.split('_')
    store_id = parts[3] if len(parts) >= 4 else ''
    if not store_id:
        raise ValidationError('Invalid server BLOB_READ_WRITE_TOKEN format.')

    valid_until = int(valid_until_ms if valid_until_ms is not None else (time.time() + 600) * 1000)
    payload_obj = {
        'allowedContentTypes': list(allowed_content_types or ALLOWED_MIME_TYPES),
        'maximumSizeInBytes': int(maximum_size_in_bytes or getattr(settings, 'MAX_BLOB_UPLOAD_BYTES', 50 * 1024 * 1024)),
        'addRandomSuffix': bool(add_random_suffix),
        'allowOverwrite': bool(allow_overwrite),
        'cacheControlMaxAge': int(cache_control_max_age),
        'pathname': pathname,
        'validUntil': valid_until,
    }
    payload_b64 = base64.b64encode(
        json.dumps(payload_obj, separators=(',', ':')).encode('utf-8')
    ).decode('ascii')
    secured_key = hmac.new(
        token.encode('utf-8'),
        payload_b64.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    wrapped = base64.b64encode(f'{secured_key}.{payload_b64}'.encode('utf-8')).decode('ascii')
    return f'vercel_blob_client_{store_id}_{wrapped}'


def validate_registered_blob_url(
    image_url: str,
    allowed_folders: list[str] | tuple[str, ...] | None = None,
) -> tuple[str, str]:
    """
    Validates a client-uploaded Vercel Blob (or Supabase Storage) URL before saving to DB.
    Ensures HTTPS, trusted storage host, permitted folder prefix, and allowed image extension.
    Returns (clean_url, pathname).
    """
    clean_url = str(image_url or '').strip()
    if not clean_url or not is_cloud_media_url(clean_url):
        raise ValidationError('Invalid upload URL. Only verified Vercel Blob or cloud storage URLs are permitted.')

    parsed = urllib.parse.urlparse(clean_url)
    raw_path = urllib.parse.unquote(parsed.path or '').lstrip('/')

    if is_supabase_storage_url(clean_url):
        extracted = _extract_supabase_object_path(clean_url)
        if not extracted:
            raise ValidationError('Invalid cloud storage object path.')
        _, pathname = extracted
    else:
        pathname = raw_path

    if not pathname or '..' in pathname or '\\' in pathname or '\x00' in pathname:
        raise ValidationError('Upload URL contains an invalid file path.')

    folders = [f for f in (allowed_folders or UPLOAD_FOLDERS.keys()) if f in UPLOAD_FOLDERS]
    if not any(pathname.startswith(f'{UPLOAD_FOLDERS[f]}/') for f in folders):
        raise ValidationError('Uploaded file path is outside the allowed portfolio folders.')

    ext = Path(pathname).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            f'Unsupported image extension "{ext}". Allowed formats: JPG, JPEG, PNG, WEBP, AVIF.'
        )

    return clean_url, pathname


def is_vercel_blob_url(url: str) -> bool:
    if not url or not url.startswith('https://'):
        return False
    parsed = urllib.parse.urlparse(url)
    return parsed.hostname is not None and parsed.hostname.endswith('.blob.vercel-storage.com')


def is_supabase_storage_url(url: str) -> bool:
    if not url or not url.startswith('https://'):
        return False
    supabase_url = getattr(settings, 'SUPABASE_URL', '').strip().rstrip('/')
    bucket = getattr(settings, 'SUPABASE_STORAGE_BUCKET', 'portfolio-media').strip() or 'portfolio-media'
    if supabase_url:
        prefix = f'{supabase_url}/storage/v1/object/public/{bucket}/'
        if url.startswith(prefix):
            return True
    parsed = urllib.parse.urlparse(url)
    return (
        parsed.hostname is not None
        and parsed.hostname.endswith('.supabase.co')
        and '/storage/v1/object/public/' in parsed.path
    )


def is_cloud_media_url(url: str) -> bool:
    return is_supabase_storage_url(url) or is_vercel_blob_url(url)


def _supabase_headers(secret_key: str, extra: dict | None = None) -> dict:
    # Works for both new sb_secret_* keys and legacy service_role JWTs per Supabase Gateway docs
    headers = {
        'apikey': secret_key,
        'Authorization': f'Bearer {secret_key}',
    }
    if extra:
        headers.update(extra)
    return headers


def _extract_supabase_object_path(image_url: str) -> tuple[str, str] | None:
    """Extracts (bucket, object_path) from a Supabase public Storage URL."""
    parsed = urllib.parse.urlparse(image_url)
    marker = '/storage/v1/object/public/'
    if marker not in parsed.path:
        return None
    remainder = parsed.path.split(marker, 1)[1].lstrip('/')
    if '/' not in remainder:
        return None
    bucket, obj_path = remainder.split('/', 1)
    return bucket, urllib.parse.unquote(obj_path)


def _upload_to_supabase_storage(file_bytes: bytes, pathname: str, content_type: str) -> str:
    """Uploads an image to a public Supabase Storage bucket using the server-side secret key."""
    supabase_url = getattr(settings, 'SUPABASE_URL', '').strip().rstrip('/')
    secret_key = getattr(settings, 'SUPABASE_SECRET_KEY', '').strip()
    bucket = getattr(settings, 'SUPABASE_STORAGE_BUCKET', 'portfolio-media').strip() or 'portfolio-media'
    if not supabase_url or not secret_key:
        raise ValidationError('Supabase Storage is not configured (missing SUPABASE_URL or SUPABASE_SECRET_KEY).')

    clean_path = pathname.lstrip('/')
    encoded_path = urllib.parse.quote(clean_path, safe='/')
    upload_url = f'{supabase_url}/storage/v1/object/{urllib.parse.quote(bucket, safe="")}/{encoded_path}'
    req = urllib.request.Request(
        upload_url,
        data=file_bytes,
        method='POST',
        headers=_supabase_headers(
            secret_key,
            {
                'Content-Type': content_type,
                'x-upsert': 'true',
                'cache-control': '31536000',
            },
        ),
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            resp.read()
        return f'{supabase_url}/storage/v1/object/public/{bucket}/{encoded_path}'
    except urllib.error.HTTPError as exc:
        err_body = ''
        try:
            err_body = exc.read().decode('utf-8', errors='ignore')[:220]
        except Exception:
            pass
        raise ValidationError(f'Supabase Storage upload failed ({exc.code}): {err_body}') from exc
    except Exception as exc:
        raise ValidationError(f'Supabase Storage upload failed: {exc}') from exc


def list_supabase_storage_files() -> list[dict]:
    """Lists all uploaded portfolio media files stored in Supabase Storage across upload folders."""
    supabase_url = getattr(settings, 'SUPABASE_URL', '').strip().rstrip('/')
    secret_key = getattr(settings, 'SUPABASE_SECRET_KEY', '').strip()
    bucket = getattr(settings, 'SUPABASE_STORAGE_BUCKET', 'portfolio-media').strip() or 'portfolio-media'
    if not supabase_url or not secret_key:
        return []

    list_url = f'{supabase_url}/storage/v1/object/list/{urllib.parse.quote(bucket, safe="")}'
    results: list[dict] = []

    for folder_key, rel_dir in UPLOAD_FOLDERS.items():
        body = json.dumps(
            {
                'prefix': f'{rel_dir}/',
                'limit': 1000,
                'offset': 0,
                'sortBy': {'column': 'updated_at', 'order': 'desc'},
            }
        ).encode('utf-8')
        req = urllib.request.Request(
            list_url,
            data=body,
            method='POST',
            headers=_supabase_headers(secret_key, {'Content-Type': 'application/json'}),
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            entries = json.loads(resp.read().decode('utf-8'))

        if not isinstance(entries, list):
            continue

        for entry in entries:
            name = (entry.get('name') or '').strip()
            if not name or name.startswith('.') or entry.get('id') is None:
                continue
            pathname = f'{rel_dir}/{name}'
            encoded_path = urllib.parse.quote(pathname, safe='/')
            meta = entry.get('metadata') or {}
            results.append(
                {
                    'name': name,
                    'pathname': pathname,
                    'url': f'{supabase_url}/storage/v1/object/public/{bucket}/{encoded_path}',
                    'folder': folder_key,
                    'size_bytes': int(meta.get('size') or 0),
                    'modified_at': entry.get('updated_at') or entry.get('created_at') or '',
                    'storage': 'supabase_storage',
                }
            )

    results.sort(key=lambda item: item.get('modified_at', ''), reverse=True)
    return results


def _delete_from_supabase_storage(image_url: str) -> bool:
    supabase_url = getattr(settings, 'SUPABASE_URL', '').strip().rstrip('/')
    secret_key = getattr(settings, 'SUPABASE_SECRET_KEY', '').strip()
    if not supabase_url or not secret_key:
        return False
    extracted = _extract_supabase_object_path(image_url)
    if not extracted:
        return False
    bucket, obj_path = extracted
    delete_url = f'{supabase_url}/storage/v1/object/{urllib.parse.quote(bucket, safe="")}'
    req = urllib.request.Request(
        delete_url,
        data=json.dumps({'prefixes': [obj_path]}).encode('utf-8'),
        method='DELETE',
        headers=_supabase_headers(secret_key, {'Content-Type': 'application/json'}),
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            return True
    except Exception:
        return False


def _upload_to_vercel_blob(file_bytes: bytes, pathname: str, content_type: str, token: str) -> str:
    """Uploads an image to Vercel Blob Storage using the official REST API."""
    encoded_path = urllib.parse.quote(pathname.lstrip('/'), safe='/')
    url = f'https://blob.vercel-storage.com/{encoded_path}'
    req = urllib.request.Request(
        url,
        data=file_bytes,
        method='PUT',
        headers={
            'Authorization': f'Bearer {token}',
            'x-api-version': '7',
            'x-content-type': content_type,
            'x-add-random-suffix': '0',
            'x-cache-control-max-age': '31536000',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
            blob_url = payload.get('url', '')
            if not blob_url:
                raise ValidationError('Vercel Blob upload did not return a public URL.')
            return blob_url
    except urllib.error.HTTPError as exc:
        err_body = ''
        try:
            err_body = exc.read().decode('utf-8', errors='ignore')[:200]
        except Exception:
            pass
        raise ValidationError(f'Cloud storage upload failed ({exc.code}): {err_body}') from exc
    except Exception as exc:
        raise ValidationError(f'Cloud storage upload failed: {exc}') from exc


def list_uploaded_blobs(prefix: str = 'uploads/') -> list[dict]:
    """Lists all uploaded media files stored in Vercel Blob Storage."""
    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if not blob_token:
        return []

    blobs: list[dict] = []
    cursor = None
    while True:
        params = {'prefix': prefix, 'limit': '1000'}
        if cursor:
            params['cursor'] = cursor
        url = f'https://blob.vercel-storage.com?{urllib.parse.urlencode(params)}'
        req = urllib.request.Request(
            url,
            method='GET',
            headers={
                'Authorization': f'Bearer {blob_token}',
                'x-api-version': '7',
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
        blobs.extend(payload.get('blobs', []))
        if not payload.get('hasMore') or not payload.get('cursor'):
            break
        cursor = payload['cursor']
    return blobs


def upload_local_file_to_cloud(local_path: Path, folder_key: str) -> str:
    """Uploads an existing local image file to Supabase Storage (or Vercel Blob) and returns its public URL."""
    if folder_key not in UPLOAD_FOLDERS:
        raise ValidationError(f'Invalid upload folder "{folder_key}".')
    ext = local_path.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f'Unsupported image extension "{ext}".')
    content_type = MIME_BY_EXT.get(ext, 'application/octet-stream')
    pathname = f'{UPLOAD_FOLDERS[folder_key]}/{local_path.name}'
    file_bytes = local_path.read_bytes()

    if getattr(settings, 'HAS_SUPABASE_STORAGE', False):
        return _upload_to_supabase_storage(file_bytes, pathname, content_type)

    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if blob_token:
        return _upload_to_vercel_blob(file_bytes, pathname, content_type, blob_token)

    raise ValidationError('No cloud storage configured (set SUPABASE_URL + SUPABASE_SECRET_KEY or BLOB_READ_WRITE_TOKEN).')


# Backward-compatible alias
upload_local_file_to_blob = upload_local_file_to_cloud


def save_uploaded_image(uploaded_file, folder_key: str) -> str:
    """
    Validates and saves an uploaded image.
    Priority:
      1. Supabase Storage (when SUPABASE_URL + SUPABASE_SECRET_KEY are configured)
      2. Vercel Blob (when BLOB_READ_WRITE_TOKEN is configured)
      3. Local organized media/uploads/ folder (localhost development)
    Returns the public URL path stored in the database (never stores binary in DB).
    """
    if folder_key not in UPLOAD_FOLDERS:
        raise ValidationError(f'Invalid upload folder "{folder_key}".')

    ext = validate_image_file(uploaded_file)
    relative_dir = UPLOAD_FOLDERS[folder_key]
    safe_name = f'{sanitize_stem(uploaded_file.name)}-{uuid.uuid4().hex[:8]}{ext}'
    pathname = f'{relative_dir}/{safe_name}'
    content_type = MIME_BY_EXT.get(ext, 'application/octet-stream')

    if getattr(settings, 'HAS_SUPABASE_STORAGE', False):
        uploaded_file.seek(0)
        return _upload_to_supabase_storage(uploaded_file.read(), pathname, content_type)

    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if blob_token:
        uploaded_file.seek(0)
        return _upload_to_vercel_blob(uploaded_file.read(), pathname, content_type, blob_token)

    target_dir = Path(settings.MEDIA_ROOT) / relative_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name

    with open(target_path, 'wb') as dest:
        for chunk in uploaded_file.chunks():
            dest.write(chunk)

    return f'/media/{pathname}'


def delete_uploaded_image(image_url_path: str) -> bool:
    """
    Safely deletes a file from Supabase Storage, Vercel Blob, or local media/uploads/.
    Never touches static /assets/ files or paths outside MEDIA_ROOT/uploads.
    """
    if not image_url_path:
        return False

    if getattr(settings, 'HAS_SUPABASE_STORAGE', False) and is_supabase_storage_url(image_url_path):
        return _delete_from_supabase_storage(image_url_path)

    blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
    if blob_token and is_vercel_blob_url(image_url_path):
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
