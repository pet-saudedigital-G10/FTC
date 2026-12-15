from django.urls import path

from .views import (
    SisregConfiguracaoView,
    SisregFilaView,
    SisregGruposView,
    SisregImportacaoView,
    SisregStatusView,
    SisregTesteConexaoView,
)

urlpatterns = [
    path(
        'admin/sisreg/status/',
        SisregStatusView.as_view(),
        name='admin-sisreg-status',
    ),
    path(
        'admin/sisreg/configuracao/',
        SisregConfiguracaoView.as_view(),
        name='admin-sisreg-configuracao',
    ),
    path(
        'admin/sisreg/configuracao/testar/',
        SisregTesteConexaoView.as_view(),
        name='admin-sisreg-testar',
    ),
    path(
        'admin/sisreg/grupos/',
        SisregGruposView.as_view(),
        name='admin-sisreg-grupos',
    ),
    path('admin/sisreg/fila/', SisregFilaView.as_view(), name='admin-sisreg-fila'),
    path(
        'admin/sisreg/importar/',
        SisregImportacaoView.as_view(),
        name='admin-sisreg-importar',
    ),
]
