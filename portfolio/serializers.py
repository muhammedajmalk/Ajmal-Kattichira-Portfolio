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

    class Meta:
        model = GraphicDesign
        fields = [
            'id',
            'title',
            'description',
            'category',
            'cover_image',
            'gallery_images',
            'image_count',
            'is_published',
            'display_order',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'gallery_images', 'image_count', 'created_at', 'updated_at']

    def get_image_count(self, obj: GraphicDesign) -> int:
        count = obj.gallery_images.count()
        return count + (1 if obj.cover_image else 0)

    def validate_title(self, value: str) -> str:
        cleaned = (value or '').strip()
        return cleaned or 'Poster'

    def validate_category(self, value: str) -> str:
        cleaned = (value or '').strip()
        return cleaned or 'Poster Design'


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
            'updated_at',
        ]
        read_only_fields = ['updated_at']


class ActivityLogSerializer(serializers.ModelSerializer):
    admin_username = serializers.CharField(source='admin.username', read_only=True, default='system')

    class Meta:
        model = ActivityLog
        fields = ['id', 'admin_username', 'action', 'entity_type', 'entity_title', 'details', 'created_at']
