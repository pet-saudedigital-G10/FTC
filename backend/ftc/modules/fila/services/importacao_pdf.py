import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

import pdfplumber
from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from ftc.core.masking import mask_name, mask_queue_cns, mask_queue_cpf
from ftc.models import (
    AuditoriaOperacao,
    Especialidade,
    Paciente,
    PublicacaoFila,
    RegistroFila,
)
from ftc.modules.fila.selectors import STATUS_PUBLICACOES_HISTORICO


logger = logging.getLogger(__name__)


class ErroImportacaoPDF(ValueError):
    """Erro seguro para ser devolvido ao cliente da API."""


@dataclass(frozen=True)
class ResultadoAtualizacaoFila:
    publicacao: PublicacaoFila
    registros_importados: int
    publicacoes_substituidas: tuple[int, ...]


def _normalizar_texto(valor):
    texto = unicodedata.normalize('NFKD', str(valor or ''))
    texto = ''.join(char for char in texto if not unicodedata.combining(char))
    texto = texto.upper().replace('\ufffd', '')
    return ' '.join(texto.split())


def _somente_digitos(valor):
    return ''.join(char for char in str(valor or '') if char.isdigit())


def _mascarar_nome(valor):
    texto = str(valor or '').strip()
    if not texto:
        raise ErroImportacaoPDF('O PDF possui um registro sem nome de usuario.')

    # Se for um nome regular completo (sem asteriscos e sem iniciais isoladas), aplica o mask_name central
    if '*' not in texto and not re.search(r'\b[A-Za-zÀ-ÖØ-öø-ÿ]\b', texto):
        mascarado = mask_name(texto)
        if mascarado:
            return mascarado

    partes = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ*]+", texto)
    if not partes:
        raise ErroImportacaoPDF('O PDF possui um registro sem nome de usuario.')

    mascaradas = []
    for parte in partes:
        if '*' in parte:
            mascaradas.append(mask_name(parte).upper())
        elif len(parte) == 1:
            mascaradas.append(f'{parte.upper()}.')
        else:
            mascaradas.append(mask_name(parte).upper())
    return ' '.join(mascaradas)


def _extrair_cpf(valor):
    texto = re.sub(r'\s+', '', valor)
    if re.fullmatch(r'[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}', texto):
        return _somente_digitos(texto)
    if not texto or texto == '-' or '*' in texto:
        return None
    raise ErroImportacaoPDF('O PDF possui um registro com CPF inválido.')


PRIORIDADES_PDF = {
    _normalizar_texto(rotulo): nivel
    for nivel in RegistroFila.Prioridade
    for rotulo in (
        str(nivel.value), f'P{nivel.value}', nivel.label, nivel.rotulo_filtro,
        nivel.descricao, f'{nivel.value} - {nivel.descricao}',
        f'{nivel.descricao} (P{nivel.value})',
    )
}


def _converter_prioridade(valor):
    try:
        return PRIORIDADES_PDF[_normalizar_texto(valor)]
    except KeyError as exc:
        raise ErroImportacaoPDF('Prioridade inválida. Informe um nível de 1 a 4.') from exc


def _converter_sexo(valor):
    sexo = _normalizar_texto(valor)
    if sexo in {'M', 'MASCULINO'}:
        return 'M'
    if sexo in {'F', 'FEMININO'}:
        return 'F'
    if sexo in {'N', 'NAO INFORMADO', 'NAO INFORMADA'}:
        return 'N'
    raise ErroImportacaoPDF('O PDF possui um registro com sexo invalido.')


def _converter_data(valor):
    try:
        return datetime.strptime(str(valor or '').strip(), '%d/%m/%Y').date()
    except ValueError as exc:
        raise ErroImportacaoPDF(
            'O PDF possui uma data de solicitacao invalida; use DD/MM/AAAA.'
        ) from exc


def _colunas_cabecalho(celulas):
    campos = {
        'data': 'DATA DA SOLICITACAO',
        'nome': 'NOME DO USUARIO',
        'ano': 'ANO DE NASCIMENTO',
        'sexo': 'SEXO DO USUARIO',
        'codigo': 'COD. SOLICITACAO',
        'posicao': 'POSICAO NA FILA',
        'prioridade': 'PRIORIDADE',
        'cpf': 'CPF',
        'cns': 'CNS',
    }
    colunas = {}
    for indice, celula in enumerate(celulas):
        titulo = _normalizar_texto(celula)
        for chave, rotulo in campos.items():
            if titulo == rotulo or titulo.startswith(rotulo + ' '):
                if chave in colunas:
                    raise ErroImportacaoPDF('O PDF possui colunas duplicadas.')
                colunas[chave] = indice
    if not {'data', 'nome', 'ano', 'sexo', 'codigo', 'posicao'} <= colunas.keys():
        return None
    if 'cpf' not in colunas and 'cns' not in colunas:
        raise ErroImportacaoPDF('O PDF deve conter a coluna CPF ou CNS.')
    return colunas


def _titulo_compativel(titulos, especialidade):
    nome = _normalizar_texto(especialidade.nome)
    tipo = _normalizar_texto(especialidade.tipo)
    return any(nome in titulo and tipo in titulo for titulo in titulos)


def _converter_linha(celulas, colunas, numero_pagina, numero_linha):
    local = f'pagina {numero_pagina}, linha {numero_linha}'
    if len(celulas) <= max(colunas.values()):
        raise ErroImportacaoPDF(f'Tabela incompleta na {local}.')
    campos = {chave: celulas[indice] for chave, indice in colunas.items()}

    try:
        ano_nascimento = int(_somente_digitos(campos['ano']))
        codigo = _somente_digitos(campos['codigo'])
        posicao = int(_somente_digitos(campos['posicao']))
    except ValueError as exc:
        raise ErroImportacaoPDF(f'Registro invalido na {local}.') from exc

    ano_atual = timezone.localdate().year
    if not 1900 <= ano_nascimento <= ano_atual:
        raise ErroImportacaoPDF(f'Ano de nascimento invalido na {local}.')
    if not codigo:
        raise ErroImportacaoPDF(f'Codigo de solicitacao ausente na {local}.')
    if posicao < 1:
        raise ErroImportacaoPDF(f'Posicao invalida na {local}.')

    try:
        data_solicitacao = _converter_data(campos['data'])
        nome_mascarado = _mascarar_nome(campos['nome'])
        cpf = _extrair_cpf(campos.get('cpf', ''))
        sexo = _converter_sexo(campos['sexo'])
        prioridade = campos.get('prioridade')
        if prioridade:
            prioridade = _converter_prioridade(prioridade)
    except ErroImportacaoPDF as exc:
        raise ErroImportacaoPDF(f'{exc} Local: {local}.') from exc

    registro = {
        'data_solicitacao': data_solicitacao,
        'nome_mascarado': nome_mascarado,
        'ano_nascimento': ano_nascimento,
        'cpf': cpf,
        'cpf_mascarado': mask_queue_cpf(campos.get('cpf')),
        'cns_mascarado': mask_queue_cns(campos.get('cns')),
        'sexo': sexo,
        'codigo_solicitacao': codigo,
        'posicao': posicao,
    }
    if prioridade:
        registro['prioridade'] = prioridade
    return registro


def extrair_registros_pdf(arquivo, especialidade):
    """Extrai e valida por inteiro o relatorio tabular antes da publicacao."""
    registros = []
    titulos = []
    colunas = None
    max_paginas = settings.FILA_PDF_MAX_PAGES
    max_registros = settings.FILA_PDF_MAX_RECORDS

    try:
        arquivo.seek(0)
        with pdfplumber.open(arquivo) as documento:
            if len(documento.pages) > max_paginas:
                raise ErroImportacaoPDF(
                    f'O PDF excede o limite de {max_paginas} paginas.'
                )

            for numero_pagina, pagina in enumerate(documento.pages, start=1):
                tabelas = pagina.extract_tables()
                for tabela in tabelas:
                    for numero_linha, linha in enumerate(tabela, start=1):
                        celulas = [str(celula or '').strip() for celula in linha]
                        if not any(celulas):
                            continue
                        if not colunas or len(celulas) <= colunas['data'] or not re.fullmatch(
                            r'\d{2}/\d{2}/\d{4}', celulas[colunas['data']]
                        ):
                            cabecalho = _colunas_cabecalho(celulas)
                            if cabecalho:
                                colunas = cabecalho
                                continue
                            titulo = _normalizar_texto(' '.join(celulas))
                            campos_preenchidos = sum(bool(celula) for celula in celulas)
                            if campos_preenchidos == 1 and any(
                                tipo in titulo for tipo in ('CONSULTA', 'EXAME')
                            ):
                                titulos.append(titulo)
                                continue
                            raise ErroImportacaoPDF(
                                'Foi encontrada uma linha inesperada na tabela da '
                                f'pagina {numero_pagina}, linha {numero_linha}.'
                            )

                        registros.append(
                            _converter_linha(celulas, colunas, numero_pagina, numero_linha)
                        )
                        if len(registros) > max_registros:
                            raise ErroImportacaoPDF(
                                f'O PDF excede o limite de {max_registros} registros.'
                            )
    except ErroImportacaoPDF:
        raise
    except Exception as exc:
        raise ErroImportacaoPDF(
            'Nao foi possivel ler o PDF. Confirme que o arquivo nao esta '
            'corrompido, protegido ou digitalizado como imagem.'
        ) from exc
    finally:
        arquivo.seek(0)

    if not colunas:
        raise ErroImportacaoPDF(
            'O PDF nao contem o cabecalho esperado da lista de regulacao.'
        )
    if not registros:
        raise ErroImportacaoPDF('O PDF nao contem registros de fila validos.')
    if not _titulo_compativel(titulos, especialidade):
        raise ErroImportacaoPDF(
            'A especialidade selecionada nao corresponde ao titulo do PDF.'
        )

    codigos = set()
    posicoes = set()
    for registro in registros:
        codigo = registro['codigo_solicitacao']
        posicao = registro['posicao']
        if codigo in codigos:
            raise ErroImportacaoPDF(
                f'O codigo de solicitacao {codigo} aparece mais de uma vez no PDF.'
            )
        if posicao in posicoes:
            raise ErroImportacaoPDF(
                f'A posicao {posicao} aparece mais de uma vez no PDF.'
            )
        codigos.add(codigo)
        posicoes.add(posicao)

    return registros


def calcular_hash_arquivo(arquivo):
    digest = hashlib.sha256()
    arquivo.seek(0)
    for bloco in arquivo.chunks():
        digest.update(bloco)
    arquivo.seek(0)
    return digest.hexdigest()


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
            # Não exiba o cartão de outra pessoa se o PDF tiver dados divergentes.
            if item.get('cns_mascarado') != mask_queue_cns(paciente.cns):
                item['cns_mascarado'] = ''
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


def atualizar_fila_por_pdf(
    *,
    arquivo,
    especialidade,
    competencia,
    importado_por,
    observacao='',
    prioridade=RegistroFila.Prioridade.NIVEL_3,
    tipo=RegistroFila.Tipo.PENDENTES,
    situacao=RegistroFila.Situacao.AGUARDANDO_REGULACAO,
):
    registros = extrair_registros_pdf(arquivo, especialidade)

    auditorias = AuditoriaOperacao.objects.filter(
        alvo_tipo='RegistroFila'
    ).order_by('criado_em', 'pk').values_list('codigo_solicitacao', 'acao')

    status_supressao = {}
    for codigo, acao in auditorias:
        if codigo:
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
            'Importacao [Especialidade: %s]: %s registros foram suprimidos da lista do PDF.',
            especialidade.nome,
            len(registros) - len(registros_filtrados)
        )

    hash_arquivo = calcular_hash_arquivo(arquivo)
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
                raise ErroImportacaoPDF(
                    'A especialidade selecionada nao esta mais ativa.'
                ) from exc

            if PublicacaoFila.objects.filter(hash_arquivo=hash_arquivo).exists():
                raise ErroImportacaoPDF('Este mesmo arquivo ja foi importado.')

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

            publicacao = PublicacaoFila(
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

            for registro in registros_vinculados:
                registro.setdefault('prioridade', prioridade)

            RegistroFila.objects.bulk_create([
                RegistroFila(
                    publicacao=publicacao,
                    tipo=tipo,
                    situacao=situacao,
                    **registro,
                )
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
