from django.urls import path

from ftc.modules.auth.views import (
    AdminLogoutView,
    AdminMeView,
    AdminTokenObtainPairView,
    AdminTokenRefreshView,
    AdminUserCreateView,
    CidadaoLogoutView,
    CidadaoMeView,
    CidadaoTokenObtainPairView,
    CidadaoTokenRefreshView,
    CidadaoUserCreateView,
)


urlpatterns = [
    path('admin/users/', AdminUserCreateView.as_view(), name='admin-user-create'),
    path('admin/auth/login/', AdminTokenObtainPairView.as_view(), name='admin-login'),
    path(
        'admin/auth/refresh/',
        AdminTokenRefreshView.as_view(),
        name='admin-token-refresh',
    ),
    path('admin/auth/logout/', AdminLogoutView.as_view(), name='admin-logout'),
    path('admin/auth/me/', AdminMeView.as_view(), name='admin-me'),
    path(
        'auth/cidadao/register/',
        CidadaoUserCreateView.as_view(),
        name='cidadao-register',
    ),
    path(
        'auth/cidadao/login/',
        CidadaoTokenObtainPairView.as_view(),
        name='cidadao-login',
    ),
    path(
        'auth/cidadao/refresh/',
        CidadaoTokenRefreshView.as_view(),
        name='cidadao-token-refresh',
    ),
    path(
        'auth/cidadao/logout/',
        CidadaoLogoutView.as_view(),
        name='cidadao-logout',
    ),
    path('auth/cidadao/me/', CidadaoMeView.as_view(), name='cidadao-me'),
]
