# Ajmal Kattichira — Portfolio Website, Backend API & Admin Dashboard

Personal portfolio website for **Muhammed Ajmal Kattichira** (Software Engineer & Graphic Designer) featuring a full **Django + Django REST Framework** backend, SQLite (local) / PostgreSQL (production) database, organized image upload storage, and a custom dark-mode **Admin Dashboard** at `/admin`.

---

## Key Features

- **Preserved Frontend Portfolio (`/`)**: Dark glassmorphic UI with Hero, About Me, Skills & Expertise, Dynamic Portfolio Showcase, Services, and Contact sections.
- **Two Separate Project Categories**:
  - **Website Development**: Dedicated database model (`WebsiteProject`), REST API, thumbnail uploads, live & GitHub URLs, technologies, features, publish/unpublish control, and display ordering.
  - **Graphic Design**: Dedicated database model (`GraphicDesign` + `GraphicDesignImage`), cover uploads, multiple gallery/poster image uploads, design categories, interactive frontend lightbox viewer, publish/unpublish control, and display ordering.
- **Secure Admin Dashboard (`/admin`)**:
  - Separate login page with salted PBKDF2 password hashing and `HttpOnly` server-side session cookies.
  - Dashboard overview with real-time counts and recent activity log.
  - Dedicated management pages: **Dashboard**, **Website Development**, **Graphic Design**, **Media Library**, **Site Settings**, and **Logout**.
- **Validated Media Storage**: Supports `JPG`, `JPEG`, `PNG`, and `WEBP`, verifies image integrity with Pillow, enforces file size limits, and stores only relative paths in the database (never binary blobs).

---

## Project Structure

```text
Portfolio-web/
├── index.html                   # Public portfolio homepage
├── styles.css                   # Portfolio design system
├── main.js                      # Dynamic API loader, category tabs & lightbox
├── assets/                      # Static portfolio assets & favicons
├── admin_panel/                 # Custom dark-mode Admin Dashboard SPA (/admin)
│   ├── index.html
│   ├── admin.css
│   └── admin.js
├── backend/                     # Django 6 settings & URL configuration
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── portfolio/                   # Models, migrations, auth, validators, DRF API & CLI commands
│   ├── models.py
│   ├── auth.py
│   ├── validators.py
│   ├── serializers.py
│   ├── views.py
│   ├── urls.py
│   └── management/commands/
│       ├── create_admin.py
│       └── seed_portfolio.py
├── media/uploads/               # Local uploaded images (gitignored)
├── api/index.py                 # Vercel Python serverless WSGI entrypoint
├── vercel.json                  # Vercel routing for /admin and /api/*
├── manage.py
├── requirements.txt
└── .env.example
```

---

## Local Development Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your local secret key and initial admin credentials (`.env` is gitignored and must never be committed):
```bash
copy .env.example .env
```

### 3. Run Database Migrations
```bash
python manage.py migrate
```

### 4. Create an Admin Account
Using values from `.env`:
```bash
python manage.py create_admin --non-interactive
```
Or interactively (prompts securely for username and password):
```bash
python manage.py create_admin
```

### 5. Seed Initial Portfolio Content
```bash
python manage.py seed_portfolio
```

### 6. Start the Local Server
```bash
python manage.py runserver 8000
```

- **Public Portfolio**: http://localhost:8000/
- **Admin Dashboard**: http://localhost:8000/admin
- **REST API Base**: http://localhost:8000/api/

---

## REST API Reference

| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/admin/status/` | Public | Check authentication & one-time initial setup status |
| `POST` | `/api/admin/setup/` | Public (once) | Create initial admin account when zero admins exist (returns `403` afterwards) |
| `POST` | `/api/admin/login/` | Public | Authenticate admin & set HttpOnly session cookie |
| `POST` | `/api/admin/logout/` | Public | Revoke session & clear cookie |
| `GET` | `/api/admin/me/` | Admin | Verify active admin session |
| `GET` | `/api/admin/dashboard/` | Admin | Dashboard stats & recent activities |
| `GET` | `/api/website-projects/` | Public / Admin | Published projects (or all with `?scope=admin` when authenticated) |
| `POST` | `/api/website-projects/` | Admin | Create website project (supports `multipart/form-data`) |
| `GET` | `/api/website-projects/<id>/` | Public / Admin | Fetch single website project |
| `PUT/PATCH` | `/api/website-projects/<id>/` | Admin | Update website project / publish status / thumbnail |
| `DELETE` | `/api/website-projects/<id>/` | Admin | Delete website project & uploaded thumbnail |
| `POST` | `/api/website-projects/reorder/` | Admin | Update website project display order |
| `GET` | `/api/graphic-designs/` | Public / Admin | Published graphic designs & galleries (or all with `?scope=admin`) |
| `POST` | `/api/graphic-designs/` | Admin | Create graphic design with cover + multiple gallery images |
| `GET` | `/api/graphic-designs/<id>/` | Public / Admin | Fetch single graphic design |
| `PUT/PATCH` | `/api/graphic-designs/<id>/` | Admin | Update graphic design / cover / append gallery images |
| `DELETE` | `/api/graphic-designs/<id>/` | Admin | Delete graphic design & uploaded images |
| `POST` | `/api/graphic-designs/<id>/images/` | Admin | Upload additional gallery images |
| `DELETE` | `/api/graphic-designs/<id>/images/<image_id>/` | Admin | Remove a specific gallery image |
| `POST` | `/api/graphic-designs/reorder/` | Admin | Update graphic design display order |
| `GET/POST/DELETE` | `/api/admin/media/` | Admin | Browse, upload, and delete files in Media Library |
| `GET` | `/api/site-settings/` | Public | Fetch site settings |
| `PUT/PATCH` | `/api/site-settings/` | Admin | Update site settings |

---

## Vercel Production Deployment (Supabase PostgreSQL + Storage)

`vercel.json` serves the static portfolio assets directly from the CDN and routes `/admin`, `/admin/*`, `/admin-assets/*`, `/api/*`, and `/media/*` to the Django WSGI entrypoint in `api/index.py`.

1. Run `supabase/migrations/001_portfolio_schema_rls_and_storage.sql` in your **Supabase SQL Editor** to configure Row Level Security (RLS), indexes, and the public `portfolio-media` Storage bucket.
2. Configure these environment variables in your Vercel Project Settings (`Production` & `Preview`):
   - **`DATABASE_URL`**: Supabase PostgreSQL Transaction Pooler URI (port `6543`, from Supabase → *Connect* → *Transaction pooler*).
   - **`SUPABASE_URL`**: Your Supabase project URL (e.g., `https://wxycgwyykxpvzhnrwokl.supabase.co`).
   - **`SUPABASE_SECRET_KEY`**: Your Supabase server-side secret key (`sb_secret_...` or `service_role`, from Supabase → *Settings* → *API Keys*) for permanent poster & thumbnail uploads in the `portfolio-media` bucket. *(Alternatively, connect Vercel Blob via `BLOB_READ_WRITE_TOKEN`.)*
   - **`SUPABASE_STORAGE_BUCKET`**: `portfolio-media`
   - **`DJANGO_SECRET_KEY`**: Long random secret string for Django cryptographic signing.
   - **`ADMIN_INIT_USERNAME`** & **`ADMIN_INIT_PASSWORD`**: Initial admin credentials provisioned automatically on cold start (passwords are hashed in PostgreSQL and never stored in source code).
3. Redeploy on Vercel. Once `DATABASE_URL` and cloud media storage are active, the Temporary Serverless Storage banner disappears automatically and all edits, projects, settings, and uploaded posters persist across deployments.
