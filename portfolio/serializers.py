import json
import re
from rest_framework import serializers

from .models import (
    ActivityLog,
    Admin,
    ContactInquiry,
    GraphicDesign,
    GraphicDesignImage,
    SiteSettings,
    WebsiteProject,
)


def parse_string_list(value) -> list[str]:
    """Accepts JSON array, Python list, or comma/newline separated string."""
    if value is None or value == '':
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        raw = value.strip()
        if raw.startswith('['):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
        # Split by newline or comma
        sep = '\n' if '\n' in raw else ','
        return [part.strip() for part in raw.split(sep) if part.strip()]
    raise serializers.ValidationError('Expected a list of strings or comma-separated text.')


class StringListField(serializers.Field):
    """Accepts JSON arrays or comma/newline-separated strings (including multipart form-data)."""

    def to_representation(self, value):
        return list(value) if isinstance(value, list) else []

    def to_internal_value(self, data):
        return parse_string_list(data)


class AdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Admin
        fields = ['id', 'username', 'email', 'full_name', 'last_login', 'created_at']


class WebsiteProjectSerializer(serializers.ModelSerializer):
    technologies = StringListField(required=False, default=list)
    features = StringListField(required=False, default=list)

    class Meta:
        model = WebsiteProject
        fields = [
            'id',
            'title',
            'description',
            'technologies',
            'features',
            'thumbnail',
            'live_url',
            'github_url',
            'is_published',
            'display_order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_title(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError('Project title must be at least 2 characters.')
        return cleaned

    def validate_description(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise serializers.ValidationError('Project description must be at least 5 characters.')
        return cleaned


class GraphicDesignImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = GraphicDesignImage
        fields = ['id', 'design', 'image_path', 'caption', 'display_order', 'created_at']
        read_only_fields = ['id', 'design', 'created_at']


class GraphicDesignSerializer(serializers.ModelSerializer):
    gallery_images = GraphicDesignImageSerializer(many=True, read_only=True)
    image_count = serializers.SerializerMethodField()
    public_url = serializers.SerializerMethodField()

    class Meta:
        model = GraphicDesign
        fields = [
            'id',
            'title',
            'slug',
            'description',
            'seo_description',
            'alt_text',
            'category',
            'cover_image',
            'image_width',
            'image_height',
            'gallery_images',
            'image_count',
            'public_url',
            'is_published',
            'display_order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'gallery_images', 'image_count', 'public_url', 'created_at', 'updated_at']
        extra_kwargs = {
            'slug': {'required': False, 'allow_blank': True, 'validators': []},
            'seo_description': {'required': False, 'allow_blank': True},
            'alt_text': {'required': False, 'allow_blank': True},
            'image_width': {'required': False, 'allow_null': True},
            'image_height': {'required': False, 'allow_null': True},
        }

    def get_image_count(self, obj: GraphicDesign) -> int:
        count = obj.gallery_images.count()
        return count + (1 if obj.cover_image else 0)

    def get_public_url(self, obj: GraphicDesign) -> str:
        return f'/posters/{obj.slug}/' if obj.slug else '/posters/'

    def validate_title(self, value: str) -> str:
        return (value or '').strip()

    def validate_category(self, value: str) -> str:
        cleaned = (value or '').strip()
        return cleaned or 'Poster Design'

    def validate_seo_description(self, value: str) -> str:
        return (value or '').strip()[:320]

    def validate_alt_text(self, value: str) -> str:
        return (value or '').strip()[:300]


class ContactInquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactInquiry
        fields = ['id', 'full_name', 'subject', 'contact_number', 'is_read', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_full_name(self, value: str) -> str:
        cleaned = (value or '').strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError('Please enter your full name.')
        return cleaned

    def validate_subject(self, value: str) -> str:
        cleaned = (value or '').strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError('Please enter a subject.')
        return cleaned

    def validate_contact_number(self, value: str) -> str:
        cleaned = (value or '').strip()
        digits = re.sub(r'\D', '', cleaned)
        if not re.match(r'^[\d\s+\-()]{7,32}$', cleaned) or not (7 <= len(digits) <= 15):
            raise serializers.ValidationError('Please enter a valid contact phone number (7–15 digits).')
        return cleaned


class SiteSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SiteSettings
        fields = [
            'site_name',
            'tagline',
            'hero_bio',
            'contact_email',
            'location',
            'availability',
            'github_url',
            'linkedin_url',
            'instagram_url',
            'google_site_verification',
            'updated_at',
        ]
        read_only_fields = ['updated_at']

    def validate_google_site_verification(self, value: str) -> str:
        from .seo import sanitize_google_verification_token
        return sanitize_google_verification_token(value)


class ActivityLogSerializer(serializers.ModelSerializer):
    admin_username = serializers.CharField(source='admin.username', read_only=True, default='system')

    class Meta:
        model = ActivityLog
        fields = ['id', 'admin_username', 'action', 'entity_type', 'entity_title', 'details', 'created_at']
