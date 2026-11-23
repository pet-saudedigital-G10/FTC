import unicodedata

from django.db.models import OuterRef, Q, Subquery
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
    get_posicoes_paciente_ativas,
    get_registros_elegiveis_historico_paciente,
)
from ftc.modules.fila.serializers import (
    AtualizacaoFilaRespostaSerializer,
    AtualizacaoFilaSerializer,
    EspecialidadeCreateSerializer,
    EspecialidadeSerializer,
    FilaOpcoesSerializer,
    RegistroFilaComprovanteSerializer,
    RegistroFilaHistoricoSerializer,
    RegistroFilaSerializer,
    RegistroFilaPublicSerializer,
)
from ftc.modules.fila.services import (
    ErroImportacaoPDF,
    atualizar_fila_por_pdf,
    inativar_registro,
    reativar_registro,
)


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
        publicacao_mais_recente = (
            PublicacaoFila.objects
            .filter(
                especialidade_id=OuterRef('publicacao__especialidade_id'),
                status=PublicacaoFila.Status.PUBLICADA,
                inativado_em__isnull=True,
                especialidade__ativo=True,
            )
            .order_by('-competencia', '-versao', '-publicada_em', '-pk')
            .values('pk')[:1]
        )
        queryset = (
            RegistroFila.objects.visiveis()
            .filter(
                publicacao_id=Subquery(publicacao_mais_recente),
                publicacao__status=PublicacaoFila.Status.PUBLICADA,
                publicacao__inativado_em__isnull=True,
                publicacao__especialidade__ativo=True,
            )
            .select_related('publicacao', 'publicacao__especialidade')
            .order_by('publicacao__especialidade__nome', 'posicao')
        )
        params = self.request.query_params

        especialidade = params.get('especialidade')
        if especialidade:
            queryset = self._filtrar_especialidade(queryset, especialidade)

        especialidade_tipo = params.get('especialidade_tipo') or params.get('categoria')
        if especialidade_tipo:
            queryset = queryset.filter(
                publicacao__especialidade__tipo=resolver_choice(
                    especialidade_tipo,
                    Especialidade.Tipo.choices,
                    'especialidade_tipo',
                )
            )

        tipo = params.get('tipo')
        if tipo:
            queryset = queryset.filter(
                tipo=resolver_choice(tipo, RegistroFila.Tipo.choices, 'tipo')
            )

        situacao = params.get('situacao')
        if situacao:
            queryset = queryset.filter(
                situacao=resolver_choice(
                    situacao,
                    RegistroFila.Situacao.choices,
                    'situacao',
                )
            )

        prioridade = params.get('prioridade')
        if prioridade:
            try:
                prioridade = int(prioridade)
            except ValueError as exc:
                raise ValidationError({
                    'prioridade': 'Prioridade deve ser 1, 2 ou 3.'
                }) from exc

            if prioridade not in RegistroFila.Prioridade.values:
                raise ValidationError({
                    'prioridade': 'Prioridade deve ser 1, 2 ou 3.'
                })

            queryset = queryset.filter(prioridade=prioridade)

        return queryset

    def _filtrar_especialidade(self, queryset, especialidade):
        if str(especialidade).isdigit():
            return queryset.filter(publicacao__especialidade_id=int(especialidade))

        return queryset.filter(
            Q(publicacao__especialidade__slug__iexact=especialidade)
            | Q(publicacao__especialidade__nome__iexact=especialidade)
        )

    @extend_schema(
        tags=['Fila Publica'],
        summary='Listar registros da publicacao mais recente da fila',
        description=(
            'Retorna somente os registros da publicacao publicada mais recente '
            'de cada especialidade. A especialidade pode ser informada pelo ID, '
            'slug ou nome exato.'
        ),
        parameters=[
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
        ],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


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
