import hashlib
import re
import unicodedata
from datetime import datetime

import pdfplumber
from django.conf import settings
from django.utils import timezone

from ftc.core.masking import mask_name, mask_queue_cns, mask_queue_cpf
from ftc.models import RegistroFila

from .publicacao import ErroPublicacao, publicar_fila


class ErroImportacaoPDF(ValueError):
    """Erro seguro para ser devolvido ao cliente da API."""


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


def _chave(texto):
    return re.sub('[^A-Z0-9]', '', _normalizar_texto(texto))


CABECALHOS = {
    'data': ('DATA DA SOLICITACAO', 'DATA DE SOLICITACAO', 'INCLUSAO',
             'DATA DO ENCAMINHAMENTO', 'DATA/HORA DA SOLICITACAO', 'DATA SOLICITACAO'),
    'nome': ('NOME DO USUARIO', 'NOME', 'PACIENTE', 'NOME DO PACIENTE'),
    'ano': ('ANO DE NASCIMENTO',),
    'sexo': ('SEXO',),
    'codigo': ('COD. SOLICITACAO', 'PROTOCOLO', 'NUMERO DO PROTOCOLO', 'CODIGO DA SOLICITACAO'),
    'posicao': ('POSICAO',),
    'prioridade': ('PRIORIDADE',),
    'cpf': ('CPF',),
    'cns': ('CNS',),
    'procedimento': ('PROCEDIMENTO', 'EXAME'),
    'unidade': ('UNIDADE SOLICITANTE', 'UBS', 'CENTRAL SOLICITANTE'),
    'classificacao': ('CLASSIFICA',),
}
PREFIXOS = {campo: tuple(map(_chave, nomes)) for campo, nomes in CABECALHOS.items()}


def _colunas_cabecalho(celulas):
    colunas = {}
    for indice, celula in enumerate(celulas):
        titulo = _chave(celula)
        for campo, prefixos in PREFIXOS.items():
            if titulo.startswith(prefixos):
                if campo in colunas:
                    raise ErroImportacaoPDF('O PDF possui colunas duplicadas.')
                colunas[campo] = indice
                break
    if not celulas[0] and 'data' in colunas and 'classificacao' in colunas:
        colunas['posicao'] = 0
    if 'posicao' in colunas and len(colunas) >= 3:
        return colunas
    return None


def _mesma_especialidade(titulo, especialidade):
    texto = _chave(titulo).replace('FILADEESPERA', '')
    nome = _chave(especialidade.nome)
    tipo = _chave(especialidade.tipo)
    return texto in {nome, tipo + nome, tipo + 'EM' + nome, tipo + 'DE' + nome}


def _converter_linha(campos, local):
    posicao = _somente_digitos(campos['posicao'])
    if not posicao or int(posicao) < 1:
        raise ErroImportacaoPDF(f'Posicao invalida na {local}.')
    ano = campos.get('ano')
    if ano and (not ano.isdecimal() or not 1900 <= int(ano) <= timezone.localdate().year):
        raise ErroImportacaoPDF(f'Ano de nascimento invalido na {local}.')

    nome = campos.get('nome', '')
    cns = campos.get('cns', '')
    # O relatório de reabilitação identifica a coluna de cartão como NOME.
    if nome and not any(letra.isalpha() for letra in nome):
        if len(_somente_digitos(nome)) == 15 and not cns:
            cns = nome
        nome = ''
    if 'classificacao' in campos and len(_somente_digitos(cns)) != 15:
        cns = ''

    data = None
    if campos.get('data'):
        try:
            data = _converter_data(campos['data'].split()[0])
        except ErroImportacaoPDF:
            # Há datas incompletas no relatório de encaminhamentos.
            if 'classificacao' not in campos:
                raise ErroImportacaoPDF(f'Data de solicitação inválida na {local}.')

    try:
        registro = {
            'posicao': int(posicao),
            'data_solicitacao': data,
            'codigo_solicitacao': campos.get('codigo') or None,
            'nome_mascarado': _mascarar_nome(nome) if nome else '',
            'cpf': _extrair_cpf(campos.get('cpf', '')),
            'cpf_mascarado': mask_queue_cpf(campos.get('cpf')),
            'cns_mascarado': mask_queue_cns(cns),
            'ano_nascimento': int(ano) if ano else None,
            'sexo': _converter_sexo(campos['sexo']) if campos.get('sexo') else 'N',
            'procedimento': campos.get('procedimento', ''),
            'unidade_solicitante': campos.get('unidade', ''),
            'classificacao_original': campos.get('classificacao', ''),
        }
        if campos.get('prioridade'):
            registro['prioridade'] = _converter_prioridade(campos['prioridade'])
    except ErroImportacaoPDF as exc:
        raise ErroImportacaoPDF(f'{exc} Local: {local}.') from exc
    return registro


def _linhas_planilha(pagina):
    """Na planilha da Central, cada registro ocupa duas linhas de texto sem grade vertical."""
    palavras = pagina.extract_words(x_tolerance=1)
    # Limites horizontais do modelo da Central, na escala de uma página de 1224 pt.
    escala = pagina.width / 1224
    ancoras = [
        p for p in palavras if 50 <= p['x0'] / escala < 130 and p['text'].isdigit()
    ]
    for ancora in ancoras:
        linha = [
            p for p in palavras
            if -11 * escala <= p['top'] - ancora['top'] < 11 * escala
        ]

        def coluna(inicio, fim):
            return ' '.join(p['text'] for p in linha if inicio <= p['x0'] / escala < fim)

        yield {
            'codigo': ancora['text'],
            'posicao': coluna(185, 240),
            'cns': coluna(240, 330),
            'sexo': coluna(405, 440),
            'procedimento': coluna(440, 555),
            'unidade': coluna(640, 765),
            'data': coluna(765, 870),
        }


def _ler_tabelas(documento, especialidade):
    colunas = None
    titulo = ''
    ignorar = False
    planilha = False
    for numero, pagina in enumerate(documento.pages, start=1):
        tabelas = [] if planilha else pagina.extract_tables({'text_x_tolerance': 1})
        if numero == 1 and tabelas and tabelas[0]:
            topo = _chave(' '.join(c or '' for c in tabelas[0][0]))
            planilha = (
                len(tabelas[0][0]) <= 2 and 'CNSPACIENTE' in topo
                and 'CENTRALSOLICITANTE' in topo and 'PROCEDIMENTO' in topo
            )
        if planilha:
            linhas = list(_linhas_planilha(pagina))
            if not linhas:
                raise ErroImportacaoPDF(f'Nenhum protocolo reconhecido na página {numero}.')
            for indice, campos in enumerate(linhas, 1):
                if not _mesma_especialidade(campos['procedimento'], especialidade):
                    raise ErroImportacaoPDF('Procedimento incompatível com a especialidade selecionada.')
                yield campos, f'pagina {numero}, linha {indice}'
            continue

        for tabela in tabelas:
            for indice, linha in enumerate(tabela, 1):
                local = f'pagina {numero}, linha {indice}'
                celulas = [' '.join((c or '').split()) for c in linha]
                preenchidas = [c for c in celulas if c]
                if not preenchidas:
                    continue
                if len(preenchidas) == 1 and not _somente_digitos(preenchidas[0]):
                    titulo = preenchidas[0]
                    colunas = None
                    if _chave(titulo).startswith('FILADEESPERA'):
                        titulo = titulo.split('-')[0].strip()
                        ignorar = not _mesma_especialidade(titulo, especialidade)
                    elif not _mesma_especialidade(titulo, especialidade):
                        raise ErroImportacaoPDF(
                            'A especialidade selecionada nao corresponde ao titulo do PDF.'
                        )
                    continue
                if ignorar:
                    continue
                if (not colunas or len(celulas) <= colunas['posicao']
                        or not _somente_digitos(celulas[colunas['posicao']])):
                    colunas = _colunas_cabecalho(celulas)
                    if not colunas:
                        raise ErroImportacaoPDF(f'Cabeçalho ou linha inválida na {local}.')
                    continue
                if len(celulas) <= max(colunas.values()):
                    raise ErroImportacaoPDF(f'Tabela incompleta na {local}.')
                campos = {campo: celulas[i] for campo, i in colunas.items()}
                if not titulo and not _mesma_especialidade(campos.get('procedimento'), especialidade):
                    raise ErroImportacaoPDF('O PDF não identifica a especialidade selecionada.')
                yield campos, local


def extrair_registros_pdf(arquivo, especialidade):
    """Extrai e valida por inteiro o relatorio tabular antes da publicacao."""
    registros = []
    try:
        arquivo.seek(0)
        with pdfplumber.open(arquivo) as documento:
            if len(documento.pages) > settings.FILA_PDF_MAX_PAGES:
                raise ErroImportacaoPDF(
                    f'O PDF excede o limite de {settings.FILA_PDF_MAX_PAGES} paginas.'
                )
            for campos, local in _ler_tabelas(documento, especialidade):
                registros.append(_converter_linha(campos, local))
                if len(registros) > settings.FILA_PDF_MAX_RECORDS:
                    raise ErroImportacaoPDF(
                        f'O PDF excede o limite de {settings.FILA_PDF_MAX_RECORDS} registros.'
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

    if not registros:
        raise ErroImportacaoPDF('O PDF não contém registros da especialidade selecionada.')

    codigos = set()
    posicoes = set()
    for registro in registros:
        codigo = registro['codigo_solicitacao']
        posicao = registro['posicao']
        if codigo and codigo in codigos:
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


def atualizar_fila_por_pdf(
    *,
    arquivo,
    especialidade,
    competencia,
    importado_por,
    observacao='',
    prioridade=None,
    tipo=RegistroFila.Tipo.PENDENTES,
    situacao=RegistroFila.Situacao.AGUARDANDO_REGULACAO,
):
    registros = extrair_registros_pdf(arquivo, especialidade)

    for registro in registros:
        registro.setdefault('prioridade', prioridade)
        registro.update(tipo=tipo, situacao=situacao)

    try:
        return publicar_fila(
            registros=registros, especialidade=especialidade, competencia=competencia,
            importado_por=importado_por, observacao=observacao,
            arquivo=arquivo, hash_arquivo=calcular_hash_arquivo(arquivo),
        )
    except ErroPublicacao as exc:
        raise ErroImportacaoPDF(str(exc)) from exc
