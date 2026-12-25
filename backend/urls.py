from django.contrib import admin as django_admin
from django.urls import include, path, re_path

from portfolio import views as portfolio_views

urlpatterns = [
    # REST API
    path('api/', include('portfolio.urls')),

    # Custom Portfolio Admin Dashboard SPA (/admin)
    path('admin', portfolio_views.admin_panel_view, name='admin-dashboard'),
    path('admin/', portfolio_views.admin_panel_view, name='admin-dashboard-slash'),
    path('admin-assets/<str:filename>', portfolio_views.admin_asset_view, name='admin-assets'),
    re_path(r'^admin/(?P<subpath>.*)$', portfolio_views.admin_panel_view, name='admin-dashboard-subpath'),

    # Optional Django Built-in Admin (moved to /django-admin/)
    path('django-admin/', django_admin.site.urls),

    # Uploaded Media & Static Portfolio Assets
    re_path(r'^media/(?P<filepath>.+)$', portfolio_views.media_file_view, name='media-serve'),
    re_path(r'^assets/(?P<filepath>.+)$', portfolio_views.portfolio_asset_view, name='assets-serve'),

    # Dynamic Automated XML + Google Image Sitemap
    path('sitemap.xml', portfolio_views.dynamic_sitemap_view, name='dynamic-sitemap'),

    # Public Crawl-Friendly Graphic Design Gallery & Individual Poster SEO Pages
    path('posters', portfolio_views.poster_gallery_page_view, name='poster-gallery-no-slash'),
    path('posters/', portfolio_views.poster_gallery_page_view, name='poster-gallery'),
    re_path(r'^posters/(?P<slug>[a-z0-9-]+)/?$', portfolio_views.poster_detail_page_view, name='poster-detail'),

    # Root Portfolio Static Files (styles.css, main.js, favicon.ico, favicon.svg, og-image.jpg, robots.txt, site.webmanifest)
    re_path(
        r'^(?P<filename>styles\.css|main\.js|favicon\.ico|favicon\.svg|og-image\.jpg|robots\.txt|site\.webmanifest)$',
        portfolio_views.root_static_file_view,
        name='root-static-file',
    ),

    # Dedicated Local SEO Service Pages
    re_path(r'^services/(?P<slug>[a-z0-9-]+)/?$', portfolio_views.service_page_view, name='service-page'),

    # Main Public Portfolio Homepage
    path('', portfolio_views.portfolio_home_view, name='portfolio-home'),
]
