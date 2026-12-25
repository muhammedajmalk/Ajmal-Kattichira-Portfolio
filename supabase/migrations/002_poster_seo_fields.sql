-- =============================================================================
-- Migration 002: Automatic Poster SEO, Google Image Indexing & GSC Verification
-- Safe, idempotent migration for Supabase PostgreSQL (matches Django 0003)
-- =============================================================================

ALTER TABLE public.portfolio_graphic_design
  ADD COLUMN IF NOT EXISTS slug varchar(220) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS seo_description text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS alt_text varchar(300) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS image_width integer NULL,
  ADD COLUMN IF NOT EXISTS image_height integer NULL;

-- Backfill unique slugs for any existing rows before adding unique index
UPDATE public.portfolio_graphic_design
SET slug = COALESCE(
  NULLIF(regexp_replace(lower(trim(title)), '[^a-z0-9]+', '-', 'g'), ''),
  'poster'
) || '-' || id::text
WHERE slug = '';

CREATE UNIQUE INDEX IF NOT EXISTS portfolio_graphic_design_slug_uniq
  ON public.portfolio_graphic_design (slug);

ALTER TABLE public.portfolio_site_settings
  ADD COLUMN IF NOT EXISTS google_site_verification varchar(255) NOT NULL DEFAULT '';
