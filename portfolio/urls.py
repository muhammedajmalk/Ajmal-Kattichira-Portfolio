from django.urls import path

from . import views

urlpatterns = [
    # Health & Database Verification
    path('health/', views.HealthCheckView.as_view(), name='api-health'),

    # Admin Auth & Dashboard
    path('admin/status/', views.AdminStatusView.as_view(), name='api-admin-status'),
    path('admin/setup/', views.AdminInitialSetupView.as_view(), name='api-admin-setup'),
    path('admin/login/', views.AdminLoginView.as_view(), name='api-admin-login'),
    path('admin/logout/', views.AdminLogoutView.as_view(), name='api-admin-logout'),
    path('admin/me/', views.AdminMeView.as_view(), name='api-admin-me'),
    path('admin/dashboard/', views.AdminDashboardStatsView.as_view(), name='api-admin-dashboard'),
    path('admin/blob-upload-auth/', views.AdminBlobUploadAuthView.as_view(), name='api-admin-blob-upload-auth'),
    path('blob-upload', views.BlobClientUploadView.as_view(), name='api-blob-upload-no-slash'),
    path('blob-upload/', views.BlobClientUploadView.as_view(), name='api-blob-upload'),
    path('admin/media/', views.AdminMediaLibraryView.as_view(), name='api-admin-media'),
    path('admin/media/register-blob/', views.AdminMediaRegisterBlobView.as_view(), name='api-admin-media-register-blob'),
    path('admin/inquiries/', views.AdminContactInquiryListView.as_view(), name='api-admin-inquiries'),
    path('admin/inquiries/<int:pk>/', views.AdminContactInquiryDetailView.as_view(), name='api-admin-inquiry-detail'),

    # Public 3-Field Contact Inquiry Submission
    path('contact/', views.ContactInquiryCreateView.as_view(), name='api-contact-create'),

    # Website Development Projects
    path('website-projects/', views.WebsiteProjectListCreateView.as_view(), name='api-website-list'),
    path('website-projects/reorder/', views.WebsiteProjectReorderView.as_view(), name='api-website-reorder'),
    path('website-projects/<int:pk>/', views.WebsiteProjectDetailView.as_view(), name='api-website-detail'),

    # Graphic Design & Posters
    path('graphic-designs/', views.GraphicDesignListCreateView.as_view(), name='api-graphic-list'),
    path('graphic-designs/bulk-upload/', views.GraphicDesignBulkUploadView.as_view(), name='api-graphic-bulk-upload'),
    path('graphic-designs/register-blob/', views.GraphicDesignRegisterBlobView.as_view(), name='api-graphic-register-blob'),
    path('graphic-designs/reorder/', views.GraphicDesignReorderView.as_view(), name='api-graphic-reorder'),
    path('graphic-designs/<int:pk>/', views.GraphicDesignDetailView.as_view(), name='api-graphic-detail'),
    path('graphic-designs/<int:pk>/images/', views.GraphicDesignGalleryUploadView.as_view(), name='api-graphic-gallery-upload'),
    path('graphic-designs/<int:pk>/images/<int:image_id>/', views.GraphicDesignGalleryDeleteView.as_view(), name='api-graphic-gallery-delete'),

    # Site Settings
    path('site-settings/', views.SiteSettingsView.as_view(), name='api-site-settings'),
]
