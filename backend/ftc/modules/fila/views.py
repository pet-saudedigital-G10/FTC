import unicodedata

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from ftc.models import Especialidade, Paciente, PublicacaoFila, RegistroFila
from ftc.modules.auth.permissions import IsCitizen
from ftc.modules.fila.selectors import (
    consultar_registros_fila_publicada,
    get_posicoes_paciente_ativas,
    get_registros_elegiveis_historico_paciente,
    listar_registros_fila_publicada,
    normalizar,
    resolver_choice,
)
from ftc.modules.fila.serializers import (
    AtualizacaoFilaRespostaSerializer,
    AtualizacaoFilaSerializer,
    EspecialidadeCreateSerializer,
    EspecialidadeSerializer,
    FilaOpcoesSerializer,
    RegistroFilaComprovanteSerializer,
    RegistroFilaHistoricoSerializer,
    RegistroFilaPublicSerializer,
    RegistroFilaSerializer,
)
from ftc.modules.fila.services import (
    ErroImportacaoPDF,
    atualizar_fila_por_pdf,
    gerar_pdf_lista_espera,
    inativar_registro,
    reativar_registro,
)

FILA_LISTA_OPENAPI_PARAMETERS = [
    OpenApiParameter(
        'especialidade',
        str,
        description='ID, slug ou nome exato da especialidade.',
    ),
    OpenApiParameter(
        'especialidade_tipo',
        str,
        description='Consulta ou Exame. Alias: categoria.',
    ),
    OpenApiParameter(
        'categoria',
        str,
        description='Alias de especialidade_tipo (Consulta ou Exame).',
    ),
    OpenApiParameter(
        'tipo',
        str,
        description='Solicitadas, Pendentes ou Baixadas.',
    ),
    OpenApiParameter(
        'situacao',
        str,
        description='Situacao da solicitacao, como Solicitado ou Agendado.',
    ),
    OpenApiParameter(
        'prioridade',
        int,
        description='Prioridade 1, 2 ou 3.',
    ),
    OpenApiParameter(
        'codigo_solicitacao',
        str,
        description='Codigo/protocolo exato da solicitacao. Alias: protocolo.',
    ),
    OpenApiParameter(
        'protocolo',
        str,
        description='Alias de codigo_solicitacao.',
    ),
    OpenApiParameter(
        'cns',
        str,
        description=(
            'Ultimos 4 digitos do CNS (acesso publico) ou 15 digitos '
            'completos (restrito a usuarios administrativos).'
        ),
    ),
    OpenApiParameter(
        'cpf',
        str,
        description='CPF completo com 11 digitos (restrito a usuarios administrativos).',
    ),
    OpenApiParameter(
        'ano_nascimento_de',
        int,
        description='Ano de nascimento inicial (limite inclusivo).',
    ),
    OpenApiParameter(
        'ano_nascimento_ate',
        int,
        description='Ano de nascimento final (limite inclusivo).',
    ),
]

class ConsultaPosicaoFilaAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        cpf = request.data.get('cpf')

        if not isinstance(cpf, str) or len(cpf) != 11 or not cpf.isdigit():
            return Response(
                {'erro': 'CPF inválido ou não informado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        registros = get_posicoes_paciente_ativas(cpf=cpf)
        serializer = RegistroFilaPublicSerializer(registros, many=True)

        return Response({
            'encontrado': registros.exists(),
            'filas': serializer.data,
        }, status=status.HTTP_200_OK)


def normalizar(valor):
    if valor is None:
        return ''
    texto = str(valor).strip()
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(char for char in texto if not unicodedata.combining(char))
    texto = texto.upper().replace('-', ' ').replace('_', ' ')
    return ' '.join(texto.split())


def resolver_choice(valor, choices, nome_parametro):
    if valor in (None, ''):
        return None

    alvo = normalizar(valor)
    for codigo, label in choices:
        if alvo in {normalizar(codigo), normalizar(label)}:
            return codigo

    opcoes = ', '.join(label for _, label in choices)
    raise ValidationError({
        nome_parametro: f'Valor invalido. Use uma destas opcoes: {opcoes}.'
    })

class RegistroFilaListView(ListAPIView):
    serializer_class = RegistroFilaSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        return listar_registros_fila_publicada(
            params=self.request.query_params,
            user=self.request.user,
        )

    @extend_schema(
        tags=['Fila Publica'],
        summary='Listar registros da publicacao mais recente da fila',
        description=(
            'Retorna somente os registros visiveis da publicacao publicada mais '
            'recente de cada especialidade, com dados pessoais mascarados. '
            'Filtros por CPF completo e CNS completo (15 digitos) sao restritos '
            'a usuarios administrativos.'
        ),
        parameters=FILA_LISTA_OPENAPI_PARAMETERS,
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class RegistroFilaExportarPDFView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'fila_exportacao'

    @extend_schema(
        tags=['Fila Publica'],
        summary='Exportar lista de espera filtrada em PDF',
        description=(
            'Gera e retorna em PDF a lista de espera vigente correspondente aos '
            'filtros informados, mantendo todos os dados pessoais mascarados. '
            'Filtros por CPF completo e CNS completo (15 digitos) sao restritos '
            'a usuarios administrativos.'
        ),
        parameters=FILA_LISTA_OPENAPI_PARAMETERS,
        responses={(200, 'application/pdf'): OpenApiTypes.BINARY},
    )
    def get(self, request):
        registros, filtros_seguros = consultar_registros_fila_publicada(
            params=request.query_params,
            user=request.user,
        )
        pdf_bytes = gerar_pdf_lista_espera(
            registros=registros,
            filtros_aplicados=filtros_seguros,
        )

        timestamp = timezone.localtime().strftime('%Y%m%d-%H%M')
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = (
            f'attachment; filename="lista-espera-{timestamp}.pdf"'
        )
        response['Cache-Control'] = 'no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

class CidadaoRegistroFilaListView(ListAPIView):
    serializer_class = RegistroFilaSerializer
    permission_classes = [IsCitizen]

    def get_queryset(self):
        paciente = Paciente.objects.get(cpf=self.request.user.get_username())
        return (
            RegistroFila.objects.visiveis()
            .filter(
                paciente=paciente,
                publicacao__status=PublicacaoFila.Status.PUBLICADA,
                publicacao__inativado_em__isnull=True,
                publicacao__especialidade__ativo=True,
            )
            .select_related('publicacao', 'publicacao__especialidade')
            .order_by('publicacao__especialidade__nome', 'posicao')
        )

    @extend_schema(
        tags=['Cidadao'],
        summary='Listar registros de fila do cidadao autenticado',
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class RegistroFilaComprovanteView(RetrieveAPIView):
    serializer_class = RegistroFilaComprovanteSerializer
    permission_classes = [IsCitizen]

    def get_queryset(self):
        return (
            get_posicoes_paciente_ativas(
                cpf=self.request.user.get_username(),
            )
            .exclude(situacao=RegistroFila.Situacao.AGENDADO)
            .filter(
                publicacao__status=PublicacaoFila.Status.PUBLICADA,
                publicacao__inativado_em__isnull=True,
                posicao__isnull=False,
                posicao__gte=1,
            )
            .order_by('id')
        )

    @extend_schema(
        tags=['Cidadao'],
        summary='Gerar comprovante de posicao da fila',
        description=(
            'Retorna em formato JSON os dados do comprovante de posicao '
            'para uma solicitacao ativa da publicacao vigente pertencente '
            'ao cidadao autenticado.'
        ),
        responses={200: RegistroFilaComprovanteSerializer},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class RegistroFilaHistoricoView(RetrieveAPIView):
    serializer_class = RegistroFilaHistoricoSerializer
    permission_classes = [IsCitizen]

    def get_queryset(self):
        return get_registros_elegiveis_historico_paciente(
            cpf=self.request.user.get_username(),
        ).order_by('id')

    @extend_schema(
        tags=['Cidadao'],
        summary='Visualizar historico da solicitacao na fila',
        description=(
            'Retorna o historico cronologico (da publicacao mais antiga para '
            'a mais recente) de uma solicitacao pertencente ao cidadao '
            'autenticado, considerando publicacoes publicadas e arquivadas.'
        ),
        responses={200: RegistroFilaHistoricoSerializer},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class EspecialidadeListView(ListAPIView):
    serializer_class = EspecialidadeSerializer
    permission_classes = [AllowAny]
    queryset = Especialidade.objects.all().order_by('tipo', 'nome')

    @extend_schema(
        tags=['Fila Publica'],
        summary='Listar especialidades ativas',
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class EspecialidadeCreateView(CreateAPIView):
    serializer_class = EspecialidadeCreateSerializer
    permission_classes = [IsAdminUser]

    @extend_schema(
        tags=['Administracao da Fila'],
        summary='Cadastrar especialidade para filas',
        description=(
            'Cria uma especialidade de consulta ou exame para permitir '
            'a importacao de novas filas.'
        ),
        responses={201: EspecialidadeSerializer},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class FilaOpcoesView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Fila Publica'],
        summary='Listar opcoes de filtros da fila',
        responses=FilaOpcoesSerializer,
    )
    def get(self, request):
        return Response({
            'especialidade_tipos': [
                {'value': value, 'label': label}
                for value, label in Especialidade.Tipo.choices
            ],
            'tipos': [
                {'value': value, 'label': label}
                for value, label in RegistroFila.Tipo.choices
            ],
            'situacoes': [
                {'value': value, 'label': label}
                for value, label in RegistroFila.Situacao.choices
            ],
            'prioridades': [
                {'value': value, 'label': label}
                for value, label in RegistroFila.Prioridade.choices
            ],
        })


class AtualizacaoFilaView(APIView):
    permission_classes = [IsAdminUser]
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = 'fila_importacao'

    @extend_schema(
        tags=['Administracao da Fila'],
        summary='Substituir os registros publicados de uma fila por um PDF',
        description=(
            'Valida todo o PDF antes de publicar. A publicacao anterior da '
            'especialidade e arquivada para auditoria e deixa de aparecer na '
            'fila publica.'
        ),
        request=AtualizacaoFilaSerializer,
        responses={201: AtualizacaoFilaRespostaSerializer},
    )
    def post(self, request):
        serializer = AtualizacaoFilaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dados = serializer.validated_data

        try:
            resultado = atualizar_fila_por_pdf(
                arquivo=dados['arquivo'],
                especialidade=dados['especialidade'],
                competencia=dados['competencia'],
                observacao=dados.get('observacao', ''),
                importado_por=request.user,
            )
        except ErroImportacaoPDF as exc:
            raise ValidationError({'arquivo': [str(exc)]}) from exc

        publicacao = resultado.publicacao
        resposta = AtualizacaoFilaRespostaSerializer({
            'publicacao_id': publicacao.pk,
            'especialidade_id': publicacao.especialidade_id,
            'competencia': publicacao.competencia,
            'versao': publicacao.versao,
            'status': publicacao.status,
            'registros_importados': resultado.registros_importados,
            'publicacoes_substituidas': resultado.publicacoes_substituidas,
            'importado_em': publicacao.importado_em,
            'publicada_em': publicacao.publicada_em,
        })
        return Response(resposta.data, status=status.HTTP_201_CREATED)


class EspecialidadeDestroyView(generics.DestroyAPIView):
    # Busca usando all_objects para conseguir inativar qualquer um
    queryset = Especialidade.all_objects.all()
    permission_classes = [IsAdminUser]

    def perform_destroy(self, instance):
        instance.ativo = False
        instance.save(update_fields=['ativo'])


class RegistroFilaInativarView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, pk):
        motivo = request.data.get('motivo')
        if not isinstance(motivo, str) or not motivo.strip():
            return Response(
                {'motivo': 'O motivo da inativação é obrigatório.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        motivo = motivo.strip()

        try:
            inativar_registro(
                registro_id=pk,
                usuario=request.user,
                motivo=motivo,
            )
            return Response(
                {'status': 'Registro inativado com sucesso.'},
                status=status.HTTP_200_OK,
            )
        except RegistroFila.DoesNotExist:
            return Response(
                {'erro': 'Registro não encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response(
                {'erro': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )


class RegistroFilaReativarView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, pk):
        motivo = request.data.get('motivo')
        if not isinstance(motivo, str) or not motivo.strip():
            return Response(
                {'motivo': 'O motivo da reativação é obrigatório.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        motivo = motivo.strip()

        try:
            reativar_registro(
                registro_id=pk,
                usuario=request.user,
                motivo=motivo,
            )
            return Response(
                {'status': 'Registro reativado com sucesso.'},
                status=status.HTTP_200_OK,
            )
        except RegistroFila.DoesNotExist:
            return Response(
                {'erro': 'Registro não encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response(
                {'erro': str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
