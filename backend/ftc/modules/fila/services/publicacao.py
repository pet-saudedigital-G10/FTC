import hashlib
import json
import logging
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from ftc.core.masking import mask_queue_cns
from ftc.models import AuditoriaOperacao, Especialidade, Paciente, PublicacaoFila, RegistroFila
from ftc.modules.fila.selectors import STATUS_PUBLICACOES_HISTORICO


logger = logging.getLogger(__name__)


class ErroPublicacao(ValueError):
    pass


@dataclass(frozen=True)
class ResultadoAtualizacaoFila:
    publicacao: PublicacaoFila
    registros_importados: int
    publicacoes_substituidas: tuple[int, ...]


def _associar_pacientes_registros(registros, especialidade):
    # Somente o CPF completo identifica o paciente. O histórico pode vetar
    # um vínculo conflitante, mas não identifica alguém por dados parciais.
    cpfs = {item['cpf'] for item in registros if item.get('cpf')}
    pacientes = Paciente.objects.only('id', 'cpf', 'cns').in_bulk(cpfs, field_name='cpf')
    candidatos = {}
    resolvidos = []
    for registro in registros:
        item = dict(registro)
        paciente = pacientes.get(item.pop('cpf', None))
        item['paciente'] = paciente
        if paciente:
            # Não exiba o cartão de outra pessoa se a fonte tiver dados divergentes.
            if item.get('cns_mascarado') != mask_queue_cns(paciente.cns):
                item['cns_mascarado'] = ''
            if item['codigo_solicitacao']:
                candidatos[item['codigo_solicitacao']] = item
        resolvidos.append(item)

    anteriores = RegistroFila.objects.filter(
        publicacao__especialidade=especialidade,
        publicacao__status__in=STATUS_PUBLICACOES_HISTORICO,
        codigo_solicitacao__in=candidatos.keys(),
    ).order_by().values_list('codigo_solicitacao', 'data_solicitacao', 'paciente_id')
    for codigo, data, paciente_id in anteriores.iterator():
        item = candidatos[codigo]
        paciente = item['paciente']
        if paciente and (
            data != item['data_solicitacao']
            or paciente_id not in (None, paciente.pk)
        ):
            item['paciente'] = None
    return resolvidos


def _hash_sisreg(registros, versao, observacao):
    # Sem identificadores pessoais brutos. A versão permite voltar a uma fila antiga.
    dados = [
        {**item, 'paciente': item['paciente'].pk if item['paciente'] else None}
        for item in registros
    ]
    conteudo = json.dumps([versao, observacao, dados], sort_keys=True, default=str)
    return hashlib.sha256(conteudo.encode()).hexdigest()


def publicar_fila(
    *, registros, especialidade, competencia, importado_por, observacao,
    arquivo=None, hash_arquivo=None, publicacoes_esperadas=None,
):
    sisreg = arquivo is None
    auditorias = AuditoriaOperacao.objects.filter(
        alvo_tipo='RegistroFila',
        codigo_solicitacao__in={r['codigo_solicitacao'] for r in registros if r['codigo_solicitacao']},
    ).order_by('criado_em', 'pk').values_list('codigo_solicitacao', 'acao')

    status_supressao = {}
    for codigo, acao in auditorias.iterator():
        status_supressao[codigo] = acao

    codigos_suprimidos = {
        codigo for codigo, acao in status_supressao.items()
        if acao == AuditoriaOperacao.Acao.INATIVACAO
    }

    registros_filtrados = [
        reg for reg in registros
        if reg['codigo_solicitacao'] not in codigos_suprimidos
    ]

    if len(registros) != len(registros_filtrados):
        logger.info(
            'Importacao [Especialidade: %s]: %s registros foram suprimidos da fila.',
            especialidade.nome,
            len(registros) - len(registros_filtrados)
        )

    nome_armazenado = None
    publicacao = None

    try:
        with transaction.atomic():
            try:
                especialidade = Especialidade.objects.select_for_update().get(
                    pk=especialidade.pk,
                    ativo=True,
                )
            except Especialidade.DoesNotExist as exc:
                raise ErroPublicacao(
                    'A especialidade selecionada nao esta mais ativa.'
                ) from exc

            if not sisreg and PublicacaoFila.objects.filter(
                especialidade=especialidade, hash_arquivo=hash_arquivo,
            ).exists():
                raise ErroPublicacao('Este mesmo arquivo ja foi importado.')

            maior_versao = (
                PublicacaoFila.objects
                .filter(especialidade=especialidade, competencia=competencia)
                .aggregate(maior=Max('versao'))['maior']
                or 0
            )
            anteriores = list(
                PublicacaoFila.objects
                .select_for_update()
                .filter(
                    especialidade=especialidade,
                    status=PublicacaoFila.Status.PUBLICADA,
                )
                .values_list('id', flat=True)
            )
            registros_vinculados = _associar_pacientes_registros(
                registros_filtrados,
                especialidade,
            )

            if sisreg:
                if set(anteriores) != publicacoes_esperadas:
                    raise ErroPublicacao('A fila mudou durante a consulta. Atualize e tente novamente.')
                if not registros_vinculados:
                    raise ErroPublicacao('Nenhum registro disponível para publicação.')
                if PublicacaoFila.objects.filter(
                    pk__in=anteriores,
                    competencia=competencia,
                    hash_arquivo=_hash_sisreg(registros_vinculados, maior_versao, observacao),
                ).exists():
                    raise ErroPublicacao('A fila publicada já está igual à do SISREG.')
                hash_arquivo = _hash_sisreg(registros_vinculados, maior_versao + 1, observacao)

            publicacao = PublicacaoFila(
                origem=PublicacaoFila.Origem.SISREG if sisreg else PublicacaoFila.Origem.PDF,
                especialidade=especialidade,
                competencia=competencia,
                versao=maior_versao + 1,
                arquivo_original=arquivo,
                hash_arquivo=hash_arquivo,
                status=PublicacaoFila.Status.RASCUNHO,
                importado_por=importado_por,
                observacao=observacao,
            )
            publicacao.save(force_insert=True)
            nome_armazenado = publicacao.arquivo_original.name

            RegistroFila.objects.bulk_create([
                RegistroFila(publicacao=publicacao, **registro)
                for registro in registros_vinculados
            ])

            PublicacaoFila.objects.filter(id__in=anteriores).update(
                status=PublicacaoFila.Status.ARQUIVADA,
            )
            publicacao.status = PublicacaoFila.Status.PUBLICADA
            publicacao.publicada_em = timezone.now()
            publicacao.save(update_fields=['status', 'publicada_em'])

    except Exception:
        if (
            not nome_armazenado
            and publicacao is not None
            and publicacao.arquivo_original._committed
        ):
            nome_armazenado = publicacao.arquivo_original.name
        if nome_armazenado:
            try:
                publicacao.arquivo_original.storage.delete(nome_armazenado)
            except Exception:
                logger.exception(
                    'Falha ao remover arquivo de uma importacao revertida: %s',
                    nome_armazenado,
                )
        raise

    logger.info(
        'Fila atualizada: publicacao=%s especialidade=%s registros=%s '
        'substituidas=%s usuario=%s',
        publicacao.pk,
        especialidade.pk,
        len(registros_filtrados),
        anteriores,
        importado_por.pk,
    )

    return ResultadoAtualizacaoFila(
        publicacao=publicacao,
        registros_importados=len(registros_filtrados),
        publicacoes_substituidas=tuple(anteriores),
    )
