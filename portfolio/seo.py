"""
SEO & Google Image Indexing helpers for Ajmal Kattichira Portfolio.
Generates descriptive default titles, SEO meta descriptions, image alt text,
unique URL slugs, canonical URLs, and XML/Image Sitemap payloads automatically.
"""
import re
from pathlib import Path

from django.conf import settings
from django.utils.text import slugify

BRAND_CREATOR = 'Ajmal Kattichira'
BRAND_STUDIO = 'ZYNEX Advertising'
BRAND_LOCATION = 'Nilambur, Malappuram, Kerala'

DEFAULT_POSTER_CATEGORY = 'Poster Design'


def get_site_origin() -> str:
    raw = getattr(settings, 'SITE_CANONICAL_URL', 'https://ajmalkattichira.in') or 'https://ajmalkattichira.in'
    return str(raw).strip().rstrip('/')


def to_absolute_url(path_or_url: str) -> str:
    """Converts relative /assets/... or /media/... URLs into canonical HTTPS URLs."""
    clean = str(path_or_url or '').strip()
    if not clean:
        return ''
    if clean.startswith('https://') or clean.startswith('http://'):
        return clean
    origin = get_site_origin()
    if not clean.startswith('/'):
        clean = '/' + clean
    return f'{origin}{clean}'


def humanize_filename(filename_or_path: str) -> str:
    """Converts a filename like 'ramadan-offer_2026-a1b2c3d4.webp' into 'Ramadan Offer 2026'."""
    raw = str(filename_or_path or '').strip()
    if not raw:
        return ''
    stem = Path(raw).stem
    # Strip trailing 8-char random hex suffixes added during storage uploads
    stem = re.sub(r'-[a-f0-9]{8}$', '', stem, flags=re.IGNORECASE)
    stem = re.sub(r'[_-]+', ' ', stem)
    stem = re.sub(r'\s+', ' ', stem).strip()
    if not stem:
        return ''
    # Title-case words while preserving ALL-CAPS acronyms (e.g. UI, UX, QR)
    words = [w if (w.isupper() and len(w) <= 4) else w.capitalize() for w in stem.split(' ')]
    return ' '.join(words)[:160]


def build_poster_seo_defaults(
    *,
    title: str = '',
    category: str = '',
    seo_description: str = '',
    alt_text: str = '',
    filename: str = '',
) -> dict[str, str]:
    """
    Fills in sensible, natural, keyword-clean default SEO fields whenever the admin
    leaves optional Poster Title, Category, SEO Description, or Image Alt Text blank.
    """
    clean_title = str(title or '').strip()
    if not clean_title or clean_title.lower() == 'poster':
        inferred = humanize_filename(filename)
        clean_title = inferred or clean_title or 'Graphic Design Poster'
    clean_title = clean_title[:200]

    clean_category = str(category or '').strip() or DEFAULT_POSTER_CATEGORY
    clean_category = clean_category[:100]

    clean_alt = str(alt_text or '').strip()
    if not clean_alt:
        clean_alt = f'{clean_title} — {clean_category} by {BRAND_CREATOR} ({BRAND_STUDIO}, Nilambur)'
    clean_alt = clean_alt[:300]

    clean_desc = str(seo_description or '').strip()
    if not clean_desc:
        clean_desc = (
            f'Explore "{clean_title}", a custom {clean_category.lower()} created by '
            f'{BRAND_CREATOR} ({BRAND_STUDIO}) in {BRAND_LOCATION}. '
            f'View high-resolution graphic design portfolio artwork.'
        )
    clean_desc = clean_desc[:320]

    return {
        'title': clean_title,
        'category': clean_category,
        'alt_text': clean_alt,
        'seo_description': clean_desc,
    }


def generate_unique_slug(model_cls, title: str, exclude_pk=None, fallback_prefix: str = 'poster') -> str:
    """Generates a unique, clean kebab-case slug for a GraphicDesign poster page."""
    base = slugify(str(title or '').strip())[:180]
    if not base:
        base = fallback_prefix

    candidate = base
    suffix = 2
    while True:
        qs = model_cls.objects.filter(slug=candidate)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if not qs.exists():
            return candidate
        candidate = f'{base[:170]}-{suffix}'
        suffix += 1


def sanitize_google_verification_token(raw_value: str) -> str:
    """
    Accepts either a raw Google Search Console verification token or a pasted
    <meta name="google-site-verification" content="..."> tag and extracts just the token.
    Never invents or hardcodes a fake verification token.
    """
    raw = str(raw_value or '').strip()
    if not raw:
        return ''
    match = re.search(r'content\s*=\s*["\']([^"\']+)["\']', raw, flags=re.IGNORECASE)
    if match:
        raw = match.group(1).strip()
    # Restrict to safe token characters
    cleaned = re.sub(r'[^A-Za-z0-9._-]', '', raw)
    return cleaned[:200]


def get_active_google_verification() -> str:
    """
    Resolves Google Search Console verification token from:
      1. Environment variable GOOGLE_SITE_VERIFICATION (highest priority)
      2. Admin SiteSettings.google_site_verification (DB-backed)
    Returns '' if neither is configured.
    """
    env_token = sanitize_google_verification_token(getattr(settings, 'GOOGLE_SITE_VERIFICATION', ''))
    if env_token:
        return env_token
    try:
        from .models import SiteSettings
        site = SiteSettings.objects.first()
        if site and site.google_site_verification:
            return sanitize_google_verification_token(site.google_site_verification)
    except Exception:
        pass
    return ''
