"""Integracao opcional com a API SISREG (Manual de Integracao v3.0, DATASUS)."""
import hashlib
import logging
import re
from collections import Counter
from datetime import date

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from ftc.core.masking import mask_cns, mask_cpf, mask_name
from ftc.models import ConfiguracaoSisreg, PublicacaoFila, RegistroFila
from ftc.modules.fila.services.publicacao import ErroPublicacao, publicar_fila


logger = logging.getLogger(__name__)

TOKEN_CACHE_PREFIXO = 'sisreg:access_token'
TOKEN_MARGEM_SEGUNDOS = 30
SCROLL_VALIDADE = '5m'
TAMANHO_PAGINA = 50
# Limite de from + size do OpenSearch (manual, secao 7.4).
LIMITE_PAGINACAO = 10000
RISCO_NAO_INFORMADO = 9

# Status da "Fila de solicitacoes" (manual, secao 9.2).
SITUACOES_FILA = {
    'SOLICITAÇÃO / PENDENTE / FILA DE ESPERA': RegistroFila.Situacao.PENDENTE,
    'SOLICITAÇÃO / PENDENTE / REGULADOR': (
        RegistroFila.Situacao.AGUARDANDO_REGULACAO
    ),
    'SOLICITAÇÃO / REENVIADA / REGULADOR': RegistroFila.Situacao.REENVIADO,
}

CLASSIFICACOES_RISCO = {
    1: 'Prioridade 0 - Emergência',
    2: 'Prioridade 1 - Urgência',
    3: 'Prioridade 2 - Não urgente',
    4: 'Prioridade 3 - Eletivo',
}

# Somente o necessario: o indice tambem traz endereco, telefone e nome da mae.
CAMPOS_FILA = (
    'codigo_solicitacao',
    'data_solicitacao',
    'status_solicitacao',
    'codigo_classificacao_risco',
    'codigo_grupo_procedimento',
    'nome_grupo_procedimento',
    'no_usuario',
    'cns_usuario',
)
CAMPOS_GRUPOS = ('codigo_grupo_procedimento', 'nome_grupo_procedimento')
# O CPF so e lido para vincular pacientes ja cadastrados e nunca e gravado.
CAMPOS_IMPORTACAO = (
    *CAMPOS_FILA, 'cpf_usuario', 'dt_nascimento_usuario', 'sexo_usuario', 'nome_procedimento', 'nome_unidade_solicitante',
)

MENSAGENS_STATUS = {
    401: 'O SISREG recusou as credenciais configuradas.',
    403: 'A credencial não tem permissão para consultar este índice do SISREG.',
    404: 'O índice configurado não foi encontrado no SISREG.',
    429: 'O SISREG limitou as requisições; tente novamente mais tarde.',
}


class ErroSisreg(Exception):
    """Falha de comunicacao, com mensagem segura para o cliente da API."""


class ErroImportacaoSisreg(ErroSisreg):
    """Dados ou parametros que impedem a operacao solicitada."""


def _urls(configuracao):
    return settings.SISREG_AMBIENTES[configuracao.ambiente]


def _chave_token(configuracao):
    # Derivada da credencial: trocar a configuracao invalida o token em todos
    # os processos, e um teste de conexao nao reaproveita o token salvo.
    credencial = ':'.join((
        configuracao.ambiente,
        configuracao.client_id,
        configuracao.client_secret,
    ))
    digest = hashlib.sha256(credencial.encode('utf-8')).hexdigest()
    return f'{TOKEN_CACHE_PREFIXO}:{digest}'


def _enviar(metodo, url, **kwargs):
    try:
        # Sem redirecionamentos: o token e o client_secret nao podem seguir
        # para um host diferente do configurado.
        return requests.request(
            metodo,
            url,
            timeout=settings.SISREG_TIMEOUT_SECONDS,
            allow_redirects=False,
            **kwargs,
        )
    except requests.RequestException as exc:
        logger.warning('Falha de conexao com o SISREG: %s', type(exc).__name__)
        raise ErroSisreg('Não foi possível conectar ao SISREG.') from exc


def _obter_token(configuracao, *, renovar=False):
    if not configuracao.client_id or not configuracao.client_secret:
        raise ErroSisreg('Informe novamente a credencial do SISREG.')

    chave = _chave_token(configuracao)
    if not renovar:
        token = cache.get(chave)
        if token:
            return token

    resposta = _enviar(
        'POST',
        f'{_urls(configuracao)["sso"]}/realms/portal-servicos/protocol/'
        'openid-connect/token',
        data={
            'grant_type': 'client_credentials',
            'client_id': configuracao.client_id,
            'client_secret': configuracao.client_secret,
        },
    )
    if resposta.status_code != 200:
        logger.warning('Token do SISREG recusado: status=%s', resposta.status_code)
        raise ErroSisreg('O SISREG recusou as credenciais configuradas.')

    try:
        corpo = resposta.json()
        token = corpo['access_token']
        if not isinstance(token, str) or not token.strip():
            raise ValueError
        validade = int(corpo.get('expires_in', 60))
    except (KeyError, TypeError, ValueError) as exc:
        raise ErroSisreg('O SISREG devolveu um token inválido.') from exc

    cache.set(
        chave,
        token,
        max(validade - TOKEN_MARGEM_SEGUNDOS, 1),
    )
    return token


def _extrair_dados(resposta):
    if resposta.status_code != 200:
        logger.warning('Erro na API SISREG: status=%s', resposta.status_code)
        raise ErroSisreg(
            MENSAGENS_STATUS.get(
                resposta.status_code,
                'O SISREG não concluiu a consulta.',
            )
        )

    try:
        envelope = resposta.json()
    except ValueError as exc:
        raise ErroSisreg('O SISREG devolveu uma resposta inválida.') from exc

    # O gateway encapsula a resposta do OpenSearch no campo data.
    dados = envelope.get('data', envelope) if isinstance(envelope, dict) else None
    if not isinstance(dados, dict) or 'error' in dados or envelope.get('statusCode', 200) != 200:
        raise ErroSisreg('O SISREG devolveu uma resposta inválida.')

    # Uma fila parcial publicaria posicoes erradas: exige a resposta completa.
    shards = dados.get('_shards', {})
    if not isinstance(shards, dict) or dados.get('timed_out') or shards.get('failed'):
        raise ErroSisreg('O SISREG devolveu uma resposta incompleta.')
    return dados


def _requisitar(configuracao, metodo, caminho, *, params=None, corpo=None):
    url = f'{_urls(configuracao)["api"]}/SISREG/{caminho}'
    for renovar in (False, True):
        token = _obter_token(configuracao, renovar=renovar)
        resposta = _enviar(
            metodo,
            url,
            params=params,
            json=corpo,
            headers={'SSOAuthorization': f'Bearer {token}'},
        )
        if resposta.status_code != 401:
            break
    return _extrair_dados(resposta)


def _consulta_fila(configuracao, codigo_grupo=''):
    filtros = [
        {'terms': {'status_solicitacao.keyword': list(SITUACOES_FILA)}},
        {'terms': {'codigo_tipo_regulacao': ['R', 'F']}},
    ]
    if configuracao.centrais_reguladoras:
        filtros.append({
            'terms': {
                'codigo_central_reguladora': configuracao.centrais_reguladoras,
            },
        })
    if codigo_grupo:
        filtros.append({'terms': {'codigo_grupo_procedimento': [codigo_grupo]}})
    return {'bool': {'must': filtros}}


def _fontes(dados):
    hits = dados.get('hits')
    if not isinstance(hits, dict) or not isinstance(hits.get('hits'), list):
        raise ErroSisreg('O SISREG devolveu uma resposta incompleta.')
    fontes = []
    for hit in hits['hits']:
        if not isinstance(hit, dict) or not isinstance(hit.get('_source'), dict):
            raise ErroSisreg('Registro inválido na resposta do SISREG.')
        fontes.append(hit['_source'])
    return fontes


def _total(dados):
    hits = dados.get('hits')
    total = hits.get('total') if isinstance(hits, dict) else None
    if isinstance(total, dict) and total.get('relation') == 'eq':
        total = total.get('value')
    if type(total) is not int or total < 0:
        raise ErroSisreg('Não foi possível confirmar o total da fila.')
    return total


def _percorrer_fila(configuracao, campos, codigo_grupo=''):
    """Recupera a fila inteira em lotes, conforme a secao 7.5 do manual."""
    dados = _requisitar(
        configuracao,
        'GET',
        f'{configuracao.indice}/_search',
        params={'scroll': SCROLL_VALIDADE},
        corpo={
            'size': settings.SISREG_PAGE_SIZE,
            'track_total_hits': True,
            '_source': list(campos),
            'query': _consulta_fila(configuracao, codigo_grupo),
        },
    )

    esperado = _total(dados)
    fontes = []
    while True:
        lote = _fontes(dados)
        if not lote:
            if len(fontes) != esperado:
                raise ErroSisreg('O SISREG devolveu uma fila incompleta.')
            return fontes

        fontes.extend(lote)
        if max(esperado, len(fontes)) > settings.SISREG_MAX_RECORDS:
            raise ErroImportacaoSisreg(
                'A fila excede o limite de '
                f'{settings.SISREG_MAX_RECORDS} registros.'
            )

        if len(fontes) > esperado:
            raise ErroSisreg('Total de registros divergente no SISREG.')
        scroll_id = dados.get('_scroll_id')
        if not scroll_id:
            raise ErroSisreg('O SISREG devolveu uma resposta incompleta.')
        dados = _requisitar(
            configuracao,
            'POST',
            '_search/scroll',
            corpo={'scroll': SCROLL_VALIDADE, 'scroll_id': scroll_id},
        )


def _converter_risco(fonte):
    try:
        return int(fonte.get('codigo_classificacao_risco'))
    except (TypeError, ValueError):
        return RISCO_NAO_INFORMADO


def _converter_data(valor):
    # Usa a data como informada: o sufixo Z nao garante que o horario esteja em
    # UTC, e converter o fuso poderia recuar um dia nas datas a meia-noite.
    try:
        return date.fromisoformat(str(valor or '')[:10])
    except ValueError as exc:
        raise ErroImportacaoSisreg(
            'O SISREG devolveu uma solicitação com data inválida.'
        ) from exc


def _converter_ano_nascimento(valor):
    ano = str(valor or '')[:4]
    return int(ano) if ano.isdigit() else None


def _converter_sexo(valor):
    sexo = str(valor or '').strip().upper()
    if sexo == 'MASCULINO':
        return 'M'
    if sexo == 'FEMININO':
        return 'F'
    return 'N'


def _converter_registro(fonte):
    codigo = str(fonte.get('codigo_solicitacao') or '').strip()
    if not codigo or len(codigo) > 50:
        raise ErroImportacaoSisreg(
            'O SISREG devolveu uma solicitação com código inválido.'
        )

    situacao = SITUACOES_FILA.get(str(fonte.get('status_solicitacao')))
    if situacao is None:
        raise ErroImportacaoSisreg(
            'O SISREG devolveu uma solicitação com status fora da fila.'
        )

    procedimento = fonte.get('nome_procedimento') or fonte.get('nome_grupo_procedimento') or ''
    unidade = fonte.get('nome_unidade_solicitante') or ''
    if (not isinstance(procedimento, str) or len(procedimento) > 500
            or not isinstance(unidade, str) or len(unidade) > 255):
        raise ErroImportacaoSisreg('O SISREG devolveu procedimento ou unidade inválida.')

    return {
        'codigo_solicitacao': codigo,
        'data_solicitacao': _converter_data(fonte.get('data_solicitacao')),
        'nome_mascarado': mask_name(fonte.get('no_usuario')),
        'ano_nascimento': _converter_ano_nascimento(
            fonte.get('dt_nascimento_usuario')
        ),
        'cns_mascarado': mask_cns(str(fonte.get('cns_usuario') or '')),
        'sexo': _converter_sexo(fonte.get('sexo_usuario')),
        'prioridade': None,
        'classificacao_original': CLASSIFICACOES_RISCO.get(_converter_risco(fonte), ''),
        'procedimento': procedimento,
        'unidade_solicitante': unidade,
        'tipo': RegistroFila.Tipo.PENDENTES,
        'situacao': situacao,
    }


def _chave_ordenacao(fonte):
    return (
        _converter_risco(fonte),
        str(fonte.get('data_solicitacao') or ''),
        str(fonte.get('codigo_solicitacao') or '').zfill(20),
    )


def _montar_registros(fontes, codigo_grupo):
    unicas = {}
    for fonte in fontes:
        if _converter_risco(fonte) not in (*CLASSIFICACOES_RISCO, RISCO_NAO_INFORMADO):
            raise ErroImportacaoSisreg('O SISREG devolveu um código de risco desconhecido.')
        if str(fonte.get('codigo_grupo_procedimento')) != codigo_grupo:
            raise ErroImportacaoSisreg('O SISREG devolveu outro grupo de procedimentos.')
        codigo = str(fonte.get('codigo_solicitacao') or '').strip()
        if codigo in unicas and unicas[codigo] != fonte:
            raise ErroImportacaoSisreg('O SISREG devolveu protocolos com dados divergentes.')
        unicas[codigo] = fonte

    registros = []
    for posicao, fonte in enumerate(sorted(unicas.values(), key=_chave_ordenacao), 1):
        registro = _converter_registro(fonte)
        cpf = str(fonte.get('cpf_usuario') or '').strip()
        if re.fullmatch(r'[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}', cpf):
            cpf = re.sub(r'\D', '', cpf)
        else:
            cpf = None
        registro.update(posicao=posicao, cpf=cpf, cpf_mascarado=mask_cpf(cpf))
        registros.append(registro)
    return registros


def testar_conexao_sisreg(configuracao):
    """Autentica e conta os registros do indice, sem gravar nada."""
    dados = _requisitar(configuracao, 'GET', f'{configuracao.indice}/_count')
    try:
        return int(dados['count'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ErroSisreg('O SISREG devolveu uma resposta inválida.') from exc


def _configuracao_ativa():
    configuracao = ConfiguracaoSisreg.carregar()
    if not configuracao.habilitado:
        raise ErroSisreg('A integração com o SISREG está desabilitada.')
    return configuracao


def listar_grupos_sisreg():
    """Resume a fila por grupo de procedimento, o agrupamento usado na importacao."""
    fontes = _percorrer_fila(_configuracao_ativa(), CAMPOS_GRUPOS)
    totais = Counter(fonte.get('codigo_grupo_procedimento') for fonte in fontes)
    nomes = {
        fonte.get('codigo_grupo_procedimento'): fonte.get('nome_grupo_procedimento')
        for fonte in fontes
    }
    grupos = [
        {'codigo': codigo, 'nome': nomes[codigo] or codigo, 'total': total}
        for codigo, total in totais.items()
        if codigo
    ]
    return {
        'total': len(fontes),
        'grupos': sorted(grupos, key=lambda grupo: grupo['nome']),
    }


def consultar_fila_sisreg(*, codigo_grupo='', pagina=1):
    """Consulta uma pagina da fila sem gravar nada; os dados saem mascarados."""
    inicio = (pagina - 1) * TAMANHO_PAGINA
    if inicio + TAMANHO_PAGINA > LIMITE_PAGINACAO:
        raise ErroImportacaoSisreg(
            f'A consulta está limitada aos primeiros {LIMITE_PAGINACAO} registros.'
        )

    configuracao = _configuracao_ativa()
    dados = _requisitar(
        configuracao,
        'GET',
        f'{configuracao.indice}/_search',
        params={'track_total_hits': 'true'},
        corpo={
            'from': inicio,
            'size': TAMANHO_PAGINA,
            '_source': list(CAMPOS_FILA),
            'query': _consulta_fila(configuracao, codigo_grupo),
            'sort': [
                {'codigo_classificacao_risco': {'order': 'asc'}},
                {'data_solicitacao': {'order': 'asc'}},
                {'codigo_solicitacao': {'order': 'asc'}},
            ],
        },
    )

    total = _total(dados)
    registros = []
    for fonte in _fontes(dados):
        registro = _converter_registro(fonte)
        registros.append({
            'codigo_solicitacao': registro['codigo_solicitacao'],
            'data_solicitacao': registro['data_solicitacao'],
            'nome_mascarado': registro['nome_mascarado'],
            'cns_mascarado': registro['cns_mascarado'],
            'codigo_grupo_procedimento': fonte.get('codigo_grupo_procedimento') or '',
            'nome_grupo_procedimento': fonte.get('nome_grupo_procedimento') or '',
            'classificacao_risco': CLASSIFICACOES_RISCO.get(
                _converter_risco(fonte),
                'Não informada',
            ),
            'situacao': registro['situacao'],
            'situacao_display': RegistroFila.Situacao(registro['situacao']).label,
        })

    return {
        'total': total,
        'pagina': pagina,
        'tamanho_pagina': TAMANHO_PAGINA,
        'registros': registros,
    }


def importar_fila_sisreg(*, especialidade, codigo_grupo, importado_por):
    """Publica a fila de um grupo do SISREG no lugar da publicacao vigente."""
    if not settings.SISREG_PERMITIR_PUBLICACAO:
        raise ErroImportacaoSisreg('Publicação desabilitada. O SISREG está em modo de consulta.')
    configuracao = _configuracao_ativa()
    anteriores = set(PublicacaoFila.objects.filter(
        especialidade=especialidade, status=PublicacaoFila.Status.PUBLICADA,
    ).values_list('id', flat=True))
    fontes = _percorrer_fila(configuracao, CAMPOS_IMPORTACAO, codigo_grupo)
    if not fontes:
        raise ErroImportacaoSisreg('O SISREG não possui solicitações na fila para este grupo.')
    registros = _montar_registros(fontes, codigo_grupo)
    if not ConfiguracaoSisreg.objects.filter(
        pk=configuracao.pk, habilitado=True, atualizado_em=configuracao.atualizado_em,
    ).exists():
        raise ErroImportacaoSisreg('A configuração mudou durante a consulta. Tente novamente.')
    try:
        return publicar_fila(
            registros=registros, especialidade=especialidade,
            competencia=timezone.localdate().replace(day=1),
            importado_por=importado_por, publicacoes_esperadas=anteriores,
            observacao=f'SISREG {configuracao.ambiente}, {configuracao.indice}, grupo {codigo_grupo}.',
        )
    except ErroPublicacao as exc:
        raise ErroImportacaoSisreg(str(exc)) from exc
