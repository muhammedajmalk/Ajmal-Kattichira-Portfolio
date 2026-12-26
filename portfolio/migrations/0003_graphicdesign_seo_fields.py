# Generated manually for safe non-breaking SEO backfill on existing SQLite & PostgreSQL databases

from django.db import migrations, models
from django.utils.text import slugify


def backfill_poster_seo(apps, schema_editor):
    GraphicDesign = apps.get_model('portfolio', 'GraphicDesign')
    used_slugs = set()

    for design in GraphicDesign.objects.all().order_by('id'):
        title = (design.title or '').strip() or 'Graphic Design Poster'
        category = (design.category or '').strip() or 'Poster Design'

        base_slug = slugify(title)[:180] or f'poster-{design.pk}'
        candidate = base_slug
        suffix = 2
        while candidate in used_slugs:
            candidate = f'{base_slug[:170]}-{suffix}'
            suffix += 1
        used_slugs.add(candidate)

        design.slug = candidate
        if not (design.alt_text or '').strip():
            design.alt_text = f'{title} — {category} by Ajmal Kattichira (ZYNEX Advertising, Nilambur)'[:300]
        if not (design.seo_description or '').strip():
            fallback = (design.description or '').strip()
            design.seo_description = (
                fallback
                or f'Explore "{title}", a custom {category.lower()} created by Ajmal Kattichira (ZYNEX Advertising) in Nilambur, Malappuram, Kerala. View high-resolution graphic design portfolio artwork.'
            )[:320]
        design.save(update_fields=['slug', 'alt_text', 'seo_description'])


class Migration(migrations.Migration):
    # Required on PostgreSQL: mixing ADD COLUMN + UPDATE (RunPython) + ADD UNIQUE CONSTRAINT
    # inside a single atomic transaction triggers "cannot ALTER TABLE ... because it has pending trigger events".
    atomic = False

    dependencies = [
        ('portfolio', '0002_contactinquiry_alter_graphicdesign_title'),
    ]

    operations = [
        migrations.AddField(
            model_name='graphicdesign',
            name='slug',
            field=models.SlugField(blank=True, default='', max_length=220),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='graphicdesign',
            name='seo_description',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='graphicdesign',
            name='alt_text',
            field=models.CharField(blank=True, default='', max_length=300),
        ),
        migrations.AddField(
            model_name='graphicdesign',
            name='image_width',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='graphicdesign',
            name='image_height',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='sitesettings',
            name='google_site_verification',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.RunPython(backfill_poster_seo, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='graphicdesign',
            name='slug',
            field=models.SlugField(blank=True, db_index=True, max_length=220, unique=True),
        ),
    ]
