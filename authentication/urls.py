from django.urls import path
from .views import ProfileView
from .views_admin import AdminStatusView

urlpatterns = [
    # Only keep custom views not handled by Djoser
    path('custom-profile/', ProfileView.as_view(), name='custom-user-profile'),
    path('admin-status/', AdminStatusView.as_view(), name='admin-status'),
]
