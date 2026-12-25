"""
Server-rendered SEO pages & dynamic Google Image Sitemap generator for
Ajmal Kattichira Portfolio (Retro Organic Green & Cream Theme).

Ensures Googlebot and Google Images can directly crawl:
  - /sitemap.xml       (Dynamic XML Sitemap + Google Image Sitemap extension)
  - /posters/          (Public Graphic Design Gallery with ImageGallery JSON-LD)
  - /posters/<slug>/   (Individual Poster SEO page with ImageObject JSON-LD & OG tags)
"""
import json
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from django.conf import settings
from django.utils import timezone
from django.utils.html import escape as html_escape

from .models import GraphicDesign, WebsiteProject
from .seo import (
    BRAND_CREATOR,
    BRAND_STUDIO,
    get_active_google_verification,
    get_site_origin,
    to_absolute_url,
)

STATIC_SERVICE_PAGES = [
    ('/services/website-development/', 'monthly', '0.9'),
    ('/services/graphic-design/', 'monthly', '0.9'),
    ('/services/social-media-design/', 'monthly', '0.9'),
    ('/services/ecommerce-development/', 'monthly', '0.9'),
]


def _fmt_lastmod(dt: datetime | None) -> str:
    if not dt:
        return timezone.now().strftime('%Y-%m-%d')
    return dt.strftime('%Y-%m-%d')


def _google_head_tags() -> str:
    snippets = []
    gsc = get_active_google_verification()
    if gsc:
        snippets.append(f'  <meta name="google-site-verification" content="{html_escape(gsc)}">')

    ga4 = getattr(settings, 'GA4_MEASUREMENT_ID', '').strip()
    if ga4:
        safe_ga4 = html_escape(ga4)
        snippets.append(
            f'  <script async src="https://www.googletagmanager.com/gtag/js?id={safe_ga4}"></script>\n'
            f'  <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}'
            f'gtag("js",new Date());gtag("config","{safe_ga4}");</script>'
        )
    return '\n'.join(snippets)


def _xml_image_block(loc: str, title: str = '', caption: str = '') -> str:
    abs_loc = to_absolute_url(loc)
    if not abs_loc:
        return ''
    lines = ['    <image:image>', f'      <image:loc>{xml_escape(abs_loc)}</image:loc>']
    if title:
        lines.append(f'      <image:title>{xml_escape(title[:200])}</image:title>')
    if caption:
        lines.append(f'      <image:caption>{xml_escape(caption[:300])}</image:caption>')
    lines.append('    </image:image>')
    return '\n'.join(lines)


def build_dynamic_sitemap_xml() -> str:
    """
    Generates an up-to-date Google XML Sitemap with the Google Image Sitemap
    extension (xmlns:image) reflecting all published Website Projects and Graphic
    Design Posters stored in the database.
    """
    origin = get_site_origin()
    published_projects = list(WebsiteProject.objects.filter(is_published=True))
    published_posters = list(
        GraphicDesign.objects.filter(is_published=True).prefetch_related('gallery_images')
    )

    latest_dates = [
        *(p.updated_at for p in published_projects if p.updated_at),
        *(d.updated_at for d in published_posters if d.updated_at),
    ]
    home_lastmod = _fmt_lastmod(max(latest_dates) if latest_dates else None)
    poster_dates = [d.updated_at for d in published_posters if d.updated_at]
    gallery_lastmod = _fmt_lastmod(max(poster_dates) if poster_dates else None)

    url_entries: list[str] = []

    # 1. Homepage (includes hero portrait, OG preview, and published website project images)
    home_images = [
        _xml_image_block(
            '/assets/My_Photo_Potriet.jpg',
            'Muhammed Ajmal Kattichira — Software Engineer & Graphic Designer',
            'Official portrait of Ajmal Kattichira, Website Developer and Graphic Designer at ZYNEX Advertising in Nilambur, Kerala.',
        ),
        _xml_image_block(
            '/og-image.jpg',
            'Ajmal Kattichira Portfolio Website Preview',
            'Portfolio of Ajmal Kattichira — Website Development, Graphic Design, and Digital Solutions.',
        ),
    ]
    seen_home_imgs = {to_absolute_url('/assets/My_Photo_Potriet.jpg'), to_absolute_url('/og-image.jpg')}
    for proj in published_projects:
        if proj.thumbnail:
            abs_thumb = to_absolute_url(proj.thumbnail)
            if abs_thumb and abs_thumb not in seen_home_imgs:
                seen_home_imgs.add(abs_thumb)
                home_images.append(
                    _xml_image_block(
                        abs_thumb,
                        proj.title,
                        f'{proj.title} — Website Development project by {BRAND_CREATOR}.',
                    )
                )

    url_entries.append(
        '\n'.join(
            [
                '  <url>',
                f'    <loc>{xml_escape(origin + "/")}</loc>',
                f'    <lastmod>{home_lastmod}</lastmod>',
                '    <changefreq>weekly</changefreq>',
                '    <priority>1.0</priority>',
                *[blk for blk in home_images if blk],
                '  </url>',
            ]
        )
    )

    # 2. Public Graphic Design Gallery page (/posters/) with all published poster images
    gallery_images_xml: list[str] = []
    seen_gallery_imgs: set[str] = set()
    for poster in published_posters:
        if poster.cover_image:
            abs_cover = to_absolute_url(poster.cover_image)
            if abs_cover and abs_cover not in seen_gallery_imgs:
                seen_gallery_imgs.add(abs_cover)
                gallery_images_xml.append(
                    _xml_image_block(abs_cover, poster.title, poster.alt_text or poster.seo_description)
                )
        for img in poster.gallery_images.all():
            abs_img = to_absolute_url(img.image_path)
            if abs_img and abs_img not in seen_gallery_imgs:
                seen_gallery_imgs.add(abs_img)
                gallery_images_xml.append(
                    _xml_image_block(abs_img, poster.title, img.caption or poster.alt_text)
                )

    url_entries.append(
        '\n'.join(
            [
                '  <url>',
                f'    <loc>{xml_escape(origin + "/posters/")}</loc>',
                f'    <lastmod>{gallery_lastmod}</lastmod>',
                '    <changefreq>weekly</changefreq>',
                '    <priority>0.9</priority>',
                *[blk for blk in gallery_images_xml if blk],
                '  </url>',
            ]
        )
    )

    # 3. Dedicated Local SEO Service Pages
    for path, freq, prio in STATIC_SERVICE_PAGES:
        extra_imgs = gallery_images_xml[:10] if path == '/services/graphic-design/' else []
        url_entries.append(
            '\n'.join(
                [
                    '  <url>',
                    f'    <loc>{xml_escape(origin + path)}</loc>',
                    f'    <lastmod>{gallery_lastmod if path == "/services/graphic-design/" else home_lastmod}</lastmod>',
                    f'    <changefreq>{freq}</changefreq>',
                    f'    <priority>{prio}</priority>',
                    *[blk for blk in extra_imgs if blk],
                    '  </url>',
                ]
            )
        )

    # 4. Individual Public Poster Pages (/posters/<slug>/) with Image Sitemap tags
    for poster in published_posters:
        if not poster.slug:
            continue
        poster_imgs: list[str] = []
        seen_p: set[str] = set()
        if poster.cover_image:
            abs_cover = to_absolute_url(poster.cover_image)
            if abs_cover:
                seen_p.add(abs_cover)
                poster_imgs.append(
                    _xml_image_block(abs_cover, poster.title, poster.alt_text or poster.seo_description)
                )
        for gimg in poster.gallery_images.all():
            abs_g = to_absolute_url(gimg.image_path)
            if abs_g and abs_g not in seen_p:
                seen_p.add(abs_g)
                poster_imgs.append(
                    _xml_image_block(abs_g, poster.title, gimg.caption or poster.alt_text)
                )

        url_entries.append(
            '\n'.join(
                [
                    '  <url>',
                    f'    <loc>{xml_escape(f"{origin}/posters/{poster.slug}/")}</loc>',
                    f'    <lastmod>{_fmt_lastmod(poster.updated_at)}</lastmod>',
                    '    <changefreq>monthly</changefreq>',
                    '    <priority>0.8</priority>',
                    *[blk for blk in poster_imgs if blk],
                    '  </url>',
                ]
            )
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        + '\n'.join(url_entries)
        + '\n</urlset>\n'
    )


def _shared_head_assets() -> str:
    return (
        '  <link rel="icon" type="image/svg+xml" href="/favicon.svg?v=3">\n'
        '  <link rel="icon" href="/favicon.ico?v=3" sizes="any">\n'
        '  <link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32x32.png?v=3">\n'
        '  <link rel="icon" type="image/png" sizes="48x48" href="/assets/favicon-48x48.png?v=3">\n'
        '  <link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png?v=3">\n'
        '  <link rel="preconnect" href="https://fonts.googleapis.com">\n'
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
        '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=Fira+Code:wght@400;600&family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap">\n'
        '  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">\n'
        '  <link rel="stylesheet" href="/styles.css?v=14">'
    )


def _shared_navbar(active: str = 'posters') -> str:
    return f"""  <header class="navbar">
    <div class="container">
      <a href="/" class="logo"><span class="logo-badge">&lt;/&gt;</span> Ajmal Kattichira</a>
      <nav class="nav-menu" aria-label="Primary Navigation">
        <a href="/" class="nav-link">Home</a>
        <a href="/#projects" class="nav-link">Projects</a>
        <a href="/posters/" class="nav-link{' active' if active == 'posters' else ''}">Poster Gallery</a>
        <a href="/services/graphic-design/" class="nav-link">Graphic Design</a>
        <a href="/services/website-development/" class="nav-link">Website Dev</a>
        <a href="/#contact" class="btn btn-primary nav-btn">Contact</a>
      </nav>
    </div>
  </header>"""


def _shared_footer() -> str:
    wa_url = (
        'https://wa.me/919747380130?text=Hello%20Ajmal%2C%20I%20visited%20your%20portfolio%20'
        'website%20and%20would%20like%20to%20discuss%20a%20project.'
    )
    return f"""  <footer class="footer">
    <div class="container">
      <div class="footer-content">
        <a href="/" class="logo"><span class="logo-badge">&lt;/&gt;</span> Ajmal Kattichira</a>
        <div class="footer-links">
          <a href="/">Portfolio Home</a>
          <a href="/posters/">Graphic Design Gallery</a>
          <a href="/services/graphic-design/">Graphic Design Services</a>
          <a href="/services/website-development/">Website Development</a>
          <a href="{wa_url}" target="_blank" rel="noopener noreferrer"><i class="fa-brands fa-whatsapp"></i> +91 9747380130</a>
        </div>
        <p class="footer-text">&copy; 2026 Ajmal Kattichira &bull; ZYNEX Advertising.</p>
      </div>
    </div>
  </footer>
  <a href="{wa_url}" target="_blank" rel="noopener noreferrer" class="whatsapp-float" aria-label="Chat on WhatsApp (+91 9747380130)">
    <i class="fa-brands fa-whatsapp"></i><span class="whatsapp-float-label">WhatsApp</span>
  </a>"""


def render_poster_gallery_html(posters: list[GraphicDesign]) -> str:
    """Renders the crawlable, server-side Graphic Design Poster Gallery at /posters/."""
    origin = get_site_origin()
    canonical = f'{origin}/posters/'
    count = len(posters)
    categories = sorted({p.category for p in posters if p.category})
    cat_summary = ', '.join(categories[:4]) if categories else 'Poster Design, Branding, Social Media Design'

    page_title = f'Graphic Design & Poster Gallery ({count}) | {BRAND_CREATOR} — {BRAND_STUDIO}' if count else f'Graphic Design & Poster Gallery | {BRAND_CREATOR} — {BRAND_STUDIO}'
    meta_desc = (
        f'Browse {count} original graphic design posters and visual works ({cat_summary}) '
        f'created by {BRAND_CREATOR} ({BRAND_STUDIO}) in Nilambur, Malappuram, Kerala.'
    )[:160]

    lead_image = to_absolute_url(posters[0].cover_image) if posters and posters[0].cover_image else f'{origin}/og-image.jpg'
    lead_alt = posters[0].alt_text if posters and posters[0].alt_text else f'Graphic Design Poster Gallery by {BRAND_CREATOR}'

    associated_media = []
    for p in posters:
        if not p.cover_image:
            continue
        item = {
            '@type': 'ImageObject',
            'contentUrl': to_absolute_url(p.cover_image),
            'url': f'{origin}/posters/{p.slug}/',
            'name': p.title,
            'caption': p.alt_text or p.title,
            'description': p.seo_description or p.alt_text,
            'creator': {'@type': 'Person', 'name': BRAND_CREATOR},
        }
        if p.image_width:
            item['width'] = p.image_width
        if p.image_height:
            item['height'] = p.image_height
        associated_media.append(item)

    schema = {
        '@context': 'https://schema.org',
        '@graph': [
            {
                '@type': 'CollectionPage',
                '@id': f'{canonical}#collection',
                'url': canonical,
                'name': page_title,
                'description': meta_desc,
                'mainEntity': {
                    '@type': 'ImageGallery',
                    'name': f'Graphic Design Poster Gallery — {BRAND_CREATOR}',
                    'description': meta_desc,
                    'associatedMedia': associated_media,
                },
            },
            {
                '@type': 'BreadcrumbList',
                'itemListElement': [
                    {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': f'{origin}/'},
                    {'@type': 'ListItem', 'position': 2, 'name': 'Graphic Design Gallery', 'item': canonical},
                ],
            },
        ],
    }

    if posters:
        tiles_html = '\n'.join(
            f'''        <figure class="poster-seo-card">
          <a href="/posters/{html_escape(p.slug)}/" class="poster-seo-link" title="{html_escape(p.title)}">
            <img src="{html_escape(p.cover_image)}"
                 alt="{html_escape(p.alt_text or p.title)}"
                 {f'width="{p.image_width}" height="{p.image_height}"' if p.image_width and p.image_height else ''}
                 loading="lazy" decoding="async" class="poster-tile-img">
          </a>
          <figcaption class="sr-only">{html_escape(p.title)} — {html_escape(p.category)}</figcaption>
        </figure>'''
            for p in posters
            if p.cover_image
        )
    else:
        tiles_html = '<div class="portfolio-empty-state"><p>No published Graphic Design posters yet.</p></div>'

    google_tags = _google_head_tags()

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="theme-color" content="#092714">
  <title>{html_escape(page_title)}</title>
  <meta name="description" content="{html_escape(meta_desc)}">
  <meta name="author" content="Muhammed Ajmal Kattichira">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <link rel="canonical" href="{html_escape(canonical)}">

  <meta property="og:type" content="website">
  <meta property="og:locale" content="en_IN">
  <meta property="og:url" content="{html_escape(canonical)}">
  <meta property="og:site_name" content="Ajmal Kattichira — ZYNEX Advertising">
  <meta property="og:title" content="{html_escape(page_title)}">
  <meta property="og:description" content="{html_escape(meta_desc)}">
  <meta property="og:image" content="{html_escape(lead_image)}">
  <meta property="og:image:alt" content="{html_escape(lead_alt)}">

  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html_escape(page_title)}">
  <meta name="twitter:description" content="{html_escape(meta_desc)}">
  <meta name="twitter:image" content="{html_escape(lead_image)}">
  <meta name="twitter:image:alt" content="{html_escape(lead_alt)}">

  <script type="application/ld+json">
{json.dumps(schema, ensure_ascii=False, indent=2)}
  </script>

{_shared_head_assets()}
{google_tags}
</head>
<body>
{_shared_navbar(active='posters')}

  <main>
    <section class="service-page-hero">
      <div class="container">
        <nav class="breadcrumb-nav" aria-label="Breadcrumb">
          <a href="/">Home</a><span>/</span><span>Graphic Design Gallery</span>
        </nav>
        <h1>Graphic Design &amp; <span>Poster Gallery</span></h1>
        <p class="service-hero-lead">
          Explore original posters, brand visuals, and promotional graphic designs crafted by Ajmal Kattichira (ZYNEX Advertising) in Nilambur, Malappuram, Kerala. Select any poster to view full-resolution artwork details.
        </p>
      </div>
    </section>

    <section class="section">
      <div class="container">
        <div class="graphic-designs-grid">
{tiles_html}
        </div>
      </div>
    </section>
  </main>

{_shared_footer()}
</body>
</html>
"""


def render_poster_detail_html(poster: GraphicDesign, related_posters: list[GraphicDesign]) -> str:
    """Renders an individual Google-indexable SEO page for a published poster at /posters/<slug>/."""
    origin = get_site_origin()
    canonical = f'{origin}/posters/{poster.slug}/'
    abs_image = to_absolute_url(poster.cover_image) or f'{origin}/og-image.jpg'

    page_title = f'{poster.title} | {poster.category} — {BRAND_CREATOR}'
    meta_desc = (poster.seo_description or poster.description or poster.alt_text)[:160]
    alt_text = poster.alt_text or f'{poster.title} — {poster.category} by {BRAND_CREATOR}'

    image_obj = {
        '@type': 'ImageObject',
        '@id': f'{canonical}#image',
        'contentUrl': abs_image,
        'url': canonical,
        'name': poster.title,
        'caption': alt_text,
        'description': poster.seo_description or alt_text,
        'creator': {
            '@type': 'Person',
            'name': 'Muhammed Ajmal Kattichira',
            'url': f'{origin}/',
        },
        'creditText': f'{BRAND_CREATOR} — {BRAND_STUDIO}',
        'acquireLicensePage': f'{origin}/#contact',
        'datePublished': poster.created_at.strftime('%Y-%m-%d') if poster.created_at else _fmt_lastmod(None),
        'dateModified': _fmt_lastmod(poster.updated_at),
    }
    if poster.image_width:
        image_obj['width'] = poster.image_width
    if poster.image_height:
        image_obj['height'] = poster.image_height

    schema = {
        '@context': 'https://schema.org',
        '@graph': [
            image_obj,
            {
                '@type': 'CreativeWork',
                '@id': f'{canonical}#artwork',
                'name': poster.title,
                'genre': poster.category,
                'description': poster.seo_description or alt_text,
                'url': canonical,
                'image': {'@id': f'{canonical}#image'},
                'author': {
                    '@type': 'Person',
                    'name': 'Muhammed Ajmal Kattichira',
                    'url': f'{origin}/',
                },
                'publisher': {
                    '@type': 'ProfessionalService',
                    'name': BRAND_STUDIO,
                    'url': f'{origin}/',
                },
            },
            {
                '@type': 'BreadcrumbList',
                'itemListElement': [
                    {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': f'{origin}/'},
                    {'@type': 'ListItem', 'position': 2, 'name': 'Graphic Design Gallery', 'item': f'{origin}/posters/'},
                    {'@type': 'ListItem', 'position': 3, 'name': poster.title, 'item': canonical},
                ],
            },
        ],
    }

    og_dim_tags = ''
    if poster.image_width and poster.image_height:
        og_dim_tags = (
            f'  <meta property="og:image:width" content="{poster.image_width}">\n'
            f'  <meta property="og:image:height" content="{poster.image_height}">\n'
        )

    extra_gallery = list(poster.gallery_images.all())
    extra_gallery_html = ''
    if extra_gallery:
        extra_items = '\n'.join(
            f'''          <figure class="poster-seo-card">
            <img src="{html_escape(g.image_path)}"
                 alt="{html_escape(g.caption or alt_text)}"
                 loading="lazy" decoding="async" class="poster-tile-img">
          </figure>'''
            for g in extra_gallery
            if g.image_path
        )
        if extra_items:
            extra_gallery_html = f'''
        <div style="margin-top: 2.5rem;">
          <h2 class="section-title" style="font-size: 1.5rem; margin-bottom: 1.25rem;">Additional <span>Views</span></h2>
          <div class="graphic-designs-grid">
{extra_items}
          </div>
        </div>'''

    related_html = ''
    if related_posters:
        rel_cards = '\n'.join(
            f'''          <figure class="poster-seo-card">
            <a href="/posters/{html_escape(rp.slug)}/" class="poster-seo-link" title="{html_escape(rp.title)}">
              <img src="{html_escape(rp.cover_image)}"
                   alt="{html_escape(rp.alt_text or rp.title)}"
                   {f'width="{rp.image_width}" height="{rp.image_height}"' if rp.image_width and rp.image_height else ''}
                   loading="lazy" decoding="async" class="poster-tile-img">
            </a>
          </figure>'''
            for rp in related_posters
            if rp.cover_image
        )
        if rel_cards:
            related_html = f'''
    <section class="section" style="padding-top: 1rem;">
      <div class="container">
        <div class="section-header" style="margin-bottom: 2rem;">
          <span class="section-subtitle">More Graphic Designs</span>
          <h2 class="section-title">Related <span>Posters</span></h2>
        </div>
        <div class="graphic-designs-grid">
{rel_cards}
        </div>
      </div>
    </section>'''

    wa_url = (
        'https://wa.me/919747380130?text=Hello%20Ajmal%2C%20I%20saw%20your%20poster%20design%20'
        f'({html_escape(poster.title)})%20and%20would%20like%20to%20discuss%20a%20similar%20project.'
    )
    google_tags = _google_head_tags()

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="theme-color" content="#092714">
  <title>{html_escape(page_title)}</title>
  <meta name="description" content="{html_escape(meta_desc)}">
  <meta name="author" content="Muhammed Ajmal Kattichira">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <link rel="canonical" href="{html_escape(canonical)}">

  <meta property="og:type" content="article">
  <meta property="og:locale" content="en_IN">
  <meta property="og:url" content="{html_escape(canonical)}">
  <meta property="og:site_name" content="Ajmal Kattichira — ZYNEX Advertising">
  <meta property="og:title" content="{html_escape(page_title)}">
  <meta property="og:description" content="{html_escape(meta_desc)}">
  <meta property="og:image" content="{html_escape(abs_image)}">
  <meta property="og:image:alt" content="{html_escape(alt_text)}">
{og_dim_tags}
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html_escape(page_title)}">
  <meta name="twitter:description" content="{html_escape(meta_desc)}">
  <meta name="twitter:image" content="{html_escape(abs_image)}">
  <meta name="twitter:image:alt" content="{html_escape(alt_text)}">

  <script type="application/ld+json">
{json.dumps(schema, ensure_ascii=False, indent=2)}
  </script>

{_shared_head_assets()}
{google_tags}
</head>
<body>
{_shared_navbar(active='posters')}

  <main>
    <section class="service-page-hero poster-detail-hero">
      <div class="container">
        <nav class="breadcrumb-nav" aria-label="Breadcrumb">
          <a href="/">Home</a><span>/</span><a href="/posters/">Graphic Design Gallery</a><span>/</span><span>{html_escape(poster.title)}</span>
        </nav>
        <div class="poster-detail-header">
          <span class="area-pill" style="margin-bottom: 0.75rem; display: inline-block;">{html_escape(poster.category)}</span>
          <h1>{html_escape(poster.title)}</h1>
          <p class="service-hero-lead">{html_escape(poster.seo_description or alt_text)}</p>
        </div>

        <figure class="poster-detail-stage">
          <img src="{html_escape(poster.cover_image)}"
               alt="{html_escape(alt_text)}"
               {f'width="{poster.image_width}" height="{poster.image_height}"' if poster.image_width and poster.image_height else ''}
               decoding="async" fetchpriority="high" class="poster-detail-img">
          <figcaption class="poster-detail-caption">
            <span><strong>Designed by:</strong> {BRAND_CREATOR} ({BRAND_STUDIO})</span>
            <span><strong>Category:</strong> {html_escape(poster.category)}</span>
          </figcaption>
        </figure>

        <div class="hero-actions" style="margin-top: 2rem; margin-bottom: 0;">
          <a href="{wa_url}" target="_blank" rel="noopener noreferrer" class="btn btn-primary">
            <i class="fa-brands fa-whatsapp"></i> Request a Similar Design
          </a>
          <a href="/posters/" class="btn btn-outline">
            <i class="fa-solid fa-images"></i> View All Posters
          </a>
          <a href="/services/graphic-design/" class="btn btn-outline">
            Graphic Design Services
          </a>
        </div>
{extra_gallery_html}
      </div>
    </section>
{related_html}
  </main>

{_shared_footer()}
</body>
</html>
"""
