import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils import timezone


class Admin(models.Model):
    """Dedicated administrator account table with salted PBKDF2 password hashing."""

    username = models.CharField(max_length=80, unique=True, db_index=True)
    email = models.EmailField(max_length=254, blank=True, default='')
    full_name = models.CharField(max_length=120, blank=True, default='Administrator')
    password_hash = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    last_login = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'portfolio_admin'
        ordering = ['username']

    def __str__(self) -> str:
        return self.username

    @property
    def is_authenticated(self) -> bool:
        return True

    def set_password(self, raw_password: str) -> None:
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password(raw_password, self.password_hash)


class AdminSession(models.Model):
    """Server-side cryptographic session token for admin authentication."""

    admin = models.ForeignKey(Admin, on_delete=models.CASCADE, related_name='sessions')
    token = models.CharField(max_length=128, unique=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default='')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'portfolio_admin_session'
        ordering = ['-created_at']

    @classmethod
    def create_for_admin(cls, admin: Admin, request=None) -> 'AdminSession':
        hours = getattr(settings, 'ADMIN_SESSION_HOURS', 24)
        token = secrets.token_urlsafe(48)
        ip = None
        ua = ''
        if request is not None:
            forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
            ip = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')
            ua = (request.META.get('HTTP_USER_AGENT') or '')[:300]
        return cls.objects.create(
            admin=admin,
            token=token,
            ip_address=ip,
            user_agent=ua,
            expires_at=timezone.now() + timedelta(hours=hours),
        )

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at


class WebsiteProject(models.Model):
    """Website Development portfolio projects (strictly separate from Graphic Design)."""

    title = models.CharField(max_length=200)
    description = models.TextField()
    technologies = models.JSONField(default=list, blank=True)
    features = models.JSONField(default=list, blank=True)
    thumbnail = models.CharField(max_length=500, blank=True, default='')
    live_url = models.URLField(max_length=500, blank=True, default='')
    github_url = models.URLField(max_length=500, blank=True, default='')
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.IntegerField(default=0, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'portfolio_website_project'
        ordering = ['display_order', '-created_at']

    def __str__(self) -> str:
        return self.title


class GraphicDesign(models.Model):
    """Graphic Design & Poster works (strictly separate from Website Development)."""

    title = models.CharField(max_length=200, blank=True, default='Poster')
    slug = models.SlugField(max_length=220, unique=True, blank=True, db_index=True)
    description = models.TextField(blank=True, default='')
    seo_description = models.TextField(blank=True, default='')
    alt_text = models.CharField(max_length=300, blank=True, default='')
    category = models.CharField(max_length=100, default='Poster Design')
    cover_image = models.CharField(max_length=500, blank=True, default='')
    image_width = models.PositiveIntegerField(null=True, blank=True)
    image_height = models.PositiveIntegerField(null=True, blank=True)
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.IntegerField(default=0, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'portfolio_graphic_design'
        ordering = ['display_order', '-created_at']

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        from .seo import build_poster_seo_defaults, generate_unique_slug

        defaults = build_poster_seo_defaults(
            title=self.title,
            category=self.category,
            seo_description=self.seo_description or self.description,
            alt_text=self.alt_text,
            filename=self.cover_image,
        )
        self.title = defaults['title']
        self.category = defaults['category']
        self.alt_text = defaults['alt_text']
        self.seo_description = defaults['seo_description']

        desired_slug = (self.slug or '').strip()
        if not desired_slug:
            self.slug = generate_unique_slug(GraphicDesign, self.title, exclude_pk=self.pk)
        else:
            # Ensure manually supplied slug is normalized and unique
            self.slug = generate_unique_slug(GraphicDesign, desired_slug, exclude_pk=self.pk)

        super().save(*args, **kwargs)


class GraphicDesignImage(models.Model):
    """Multiple gallery images / posters attached to a GraphicDesign entry."""

    design = models.ForeignKey(
        GraphicDesign,
        on_delete=models.CASCADE,
        related_name='gallery_images',
    )
    image_path = models.CharField(max_length=500)
    caption = models.CharField(max_length=255, blank=True, default='')
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'portfolio_graphic_design_image'
        ordering = ['display_order', 'created_at']

    def __str__(self) -> str:
        return f'{self.design.title} — {self.image_path}'


class SiteSettings(models.Model):
    """Dynamic portfolio site settings managed from the Admin Dashboard."""

    site_name = models.CharField(max_length=150, default='Ajmal Kattichira')
    tagline = models.CharField(max_length=200, default='Welcome to my official portfolio')
    hero_bio = models.TextField(
        default=(
            'A passionate, self-taught Software Engineer and technology enthusiast. '
            'I craft high-performance backend systems, scalable REST APIs, and modern '
            'web applications with Python & Django.'
        )
    )
    contact_email = models.EmailField(max_length=254, default='ajmalkattichira543@gmail.com')
    location = models.CharField(max_length=200, default='Nilambur, Malappuram, Kerala, India')
    availability = models.CharField(max_length=200, default='Open for Remote & Full-Time Roles')
    github_url = models.URLField(max_length=500, default='https://github.com/muhammedajmalk')
    linkedin_url = models.URLField(
        max_length=500,
        default='https://www.linkedin.com/in/muhammed-ajmal-k-4b5822240/',
    )
    instagram_url = models.URLField(
        max_length=500,
        default='https://www.instagram.com/ajmal__kattichira/?hl=en',
    )
    google_site_verification = models.CharField(max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'portfolio_site_settings'
        verbose_name_plural = 'Site Settings'

    @classmethod
    def get_solo(cls) -> 'SiteSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ActivityLog(models.Model):
    """Tracks recent admin actions for the Dashboard Overview feed."""

    admin = models.ForeignKey(Admin, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=50)
    entity_type = models.CharField(max_length=50)
    entity_title = models.CharField(max_length=200)
    details = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'portfolio_activity_log'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.action} {self.entity_type}: {self.entity_title}'


class ContactInquiry(models.Model):
    """Simplified 3-field Contact Form submissions (Full Name, Subject, Contact Number)."""

    full_name = models.CharField(max_length=150)
    subject = models.CharField(max_length=200)
    contact_number = models.CharField(max_length=32)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'portfolio_contact_inquiry'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.full_name} — {self.subject} ({self.contact_number})'
