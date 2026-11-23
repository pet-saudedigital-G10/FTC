from django.urls import path

from ftc.modules.fila.views import (
    AtualizacaoFilaView,
    CidadaoRegistroFilaListView,
    ConsultaPosicaoFilaAPIView,
    EspecialidadeCreateView,
    EspecialidadeListView,
    FilaOpcoesView,
    RegistroFilaComprovanteView,
    RegistroFilaHistoricoView,
    RegistroFilaListView,
)


urlpatterns = [
    path(
        'admin/filas/atualizar/',
        AtualizacaoFilaView.as_view(),
        name='admin-fila-atualizar',
    ),
    path(
        'admin/filas/especialidades/',
        EspecialidadeCreateView.as_view(),
        name='admin-fila-especialidade-create',
    ),
    path('cidadao/filas/', CidadaoRegistroFilaListView.as_view(), name='cidadao-filas'),
    path('filas/registros/', RegistroFilaListView.as_view(), name='fila-registro-list'),
    path(
        'filas/registros/<int:pk>/comprovante/',
        RegistroFilaComprovanteView.as_view(),
        name='fila-registro-comprovante',
    ),
    path(
        'filas/registros/<int:pk>/historico/',
        RegistroFilaHistoricoView.as_view(),
        name='fila-registro-historico',
    ),
    path(
        'filas/especialidades/',
        EspecialidadeListView.as_view(),
        name='fila-especialidade-list',
    ),
    path('filas/opcoes/', FilaOpcoesView.as_view(), name='fila-opcoes'),
    path(
        'filas/posicao/',
        ConsultaPosicaoFilaAPIView.as_view(),
        name='fila-posicao',
    ),
]
