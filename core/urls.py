from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include


urlpatterns = [
    path('admin/', admin.site.urls),
    path('auth/', include('djoser.urls')),           # Djoser user management endpoints
    path('auth/', include('djoser.urls.jwt')),       # Djoser JWT authentication endpoints
    path('api/auth/', include('authentication.urls')),  # Only for custom profile or other custom views
    path('api/service/', include('service.urls')),   # Keep existing service URLs
    path('api/admin/', include('service.api_admin_urls')),  # Admin API endpoints for React dashboard
]

# Serve media files during development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
