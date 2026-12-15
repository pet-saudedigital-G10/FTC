import unicodedata
from dataclasses import dataclass

from django.db.models import OuterRef, Q, QuerySet, Subquery
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from ftc.core.masking import mask_cns, mask_cpf
from ftc.models import Especialidade, PublicacaoFila, RegistroFila


SITUACOES_ATIVAS = (
    RegistroFila.Situacao.SOLICITADO,
    RegistroFila.Situacao.AGENDADO,
    RegistroFila.Situacao.AGUARDANDO_REGULACAO,
    RegistroFila.Situacao.PENDENTE,
    RegistroFila.Situacao.REENVIADO,
    RegistroFila.Situacao.AGUARDANDO_TRANSPORTE,
    RegistroFila.Situacao.SOLICITADO_CRL,
    RegistroFila.Situacao.AGUARDANDO_LEITO,
)

STATUS_PUBLICACOES_HISTORICO = (
    PublicacaoFila.Status.PUBLICADA,
    PublicacaoFila.Status.ARQUIVADA,
)


def normalizar(valor) -> str:
    if valor is None:
        return ''
    texto = str(valor).strip()
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(char for char in texto if not unicodedata.combining(char))
    texto = texto.upper().replace('-', ' ').replace('_', ' ')
    return ' '.join(texto.split())


def limpar_digitos(valor) -> str:
    if valor is None:
        return ''
    return ''.join(char for char in str(valor) if char.isdigit())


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


def _usuario_eh_staff(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and user.is_staff
    )


def _parse_ano_nascimento(valor: str, nome_parametro: str) -> int:
    try:
        ano = int(valor)
    except ValueError as exc:
        raise ValidationError({
            nome_parametro: 'Informe um ano de nascimento valido.'
        }) from exc

    ano_atual = timezone.localdate().year
    if not 1900 <= ano <= ano_atual:
        raise ValidationError({
            nome_parametro: (
                f'O ano de nascimento deve estar entre 1900 e {ano_atual}.'
            )
        })
    return ano


@dataclass(frozen=True)
class FiltrosFilaPublicada:
    especialidade: str | None = None
    especialidade_tipo: str | None = None
    tipo: str | None = None
    situacao: str | None = None
    prioridade: int | None = None
    codigo_solicitacao: str | None = None
    ano_nascimento_de: int | None = None
    ano_nascimento_ate: int | None = None
    cpf: str | None = None
    cns_completo: str | None = None
    cns_ultimos_digitos: str | None = None

    def resumo_seguro(self) -> list[tuple[str, str]]:
        """Retorna pares (rotulo, valor) sem expor CPF ou CNS completos."""
        itens: list[tuple[str, str]] = []

        if self.especialidade:
            itens.append(('Especialidade', self.especialidade))
        if self.especialidade_tipo:
            itens.append((
                'Categoria',
                Especialidade.Tipo(self.especialidade_tipo).label,
            ))
        if self.tipo:
            itens.append(('Tipo', RegistroFila.Tipo(self.tipo).label))
        if self.situacao:
            itens.append((
                'Situacao',
                RegistroFila.Situacao(self.situacao).label,
            ))
        if self.prioridade is not None:
            itens.append((
                'Prioridade',
                RegistroFila.Prioridade(self.prioridade).label,
            ))
        if self.codigo_solicitacao:
            itens.append(('Protocolo', self.codigo_solicitacao))

        if (
            self.ano_nascimento_de is not None
            and self.ano_nascimento_ate is not None
        ):
            itens.append((
                'Ano de nascimento',
                f'{self.ano_nascimento_de} a {self.ano_nascimento_ate}',
            ))
        elif self.ano_nascimento_de is not None:
            itens.append((
                'Ano de nascimento',
                f'A partir de {self.ano_nascimento_de}',
            ))
        elif self.ano_nascimento_ate is not None:
            itens.append((
                'Ano de nascimento',
                f'Ate {self.ano_nascimento_ate}',
            ))

        if self.cpf:
            itens.append(('CPF', mask_cpf(self.cpf)))
        if self.cns_completo:
            itens.append(('CNS', mask_cns(self.cns_completo)))
        elif self.cns_ultimos_digitos:
            itens.append((
                'CNS (final)',
                f"{'*' * 11}{self.cns_ultimos_digitos}",
            ))

        return itens


def _parse_filtros_fila(*, params, user=None) -> FiltrosFilaPublicada:
    especialidade = (params.get('especialidade') or '').strip() or None

    especialidade_tipo = resolver_choice(
        (params.get('especialidade_tipo') or params.get('categoria') or '').strip(),
        Especialidade.Tipo.choices,
        'especialidade_tipo',
    )
    tipo = resolver_choice(
        (params.get('tipo') or '').strip(), RegistroFila.Tipo.choices, 'tipo'
    )
    situacao = resolver_choice(
        (params.get('situacao') or '').strip(), RegistroFila.Situacao.choices, 'situacao'
    )

    prioridade = None
    prioridade_raw = (params.get('prioridade') or '').strip()
    if prioridade_raw:
        try:
            prioridade = RegistroFila.Prioridade(int(prioridade_raw))
        except ValueError as exc:
            raise ValidationError({
                'prioridade': 'Prioridade deve ser 1, 2, 3 ou 4.'
            }) from exc

    codigo_solicitacao = (
        params.get('codigo_solicitacao') or params.get('protocolo') or ''
    ).strip() or None

    for campo, valor, modelo, atributo in (
        ('especialidade', especialidade, Especialidade, 'nome'),
        ('codigo_solicitacao', codigo_solicitacao, RegistroFila, 'codigo_solicitacao'),
    ):
        limite = modelo._meta.get_field(atributo).max_length
        if valor and len(valor) > limite:
            raise ValidationError({campo: f'Informe no máximo {limite} caracteres.'})

    ano_de_raw = (params.get('ano_nascimento_de') or '').strip()
    ano_nascimento_de = (
        _parse_ano_nascimento(ano_de_raw, 'ano_nascimento_de')
        if ano_de_raw
        else None
    )

    ano_ate_raw = (params.get('ano_nascimento_ate') or '').strip()
    ano_nascimento_ate = (
        _parse_ano_nascimento(ano_ate_raw, 'ano_nascimento_ate')
        if ano_ate_raw
        else None
    )

    if (
        ano_nascimento_de is not None
        and ano_nascimento_ate is not None
        and ano_nascimento_de > ano_nascimento_ate
    ):
        raise ValidationError({
            'ano_nascimento_de': (
                'O ano de nascimento inicial nao pode ser maior que o final.'
            )
        })

    cpf = None
    cpf_raw = (params.get('cpf') or '').strip()
    if cpf_raw:
        if not _usuario_eh_staff(user):
            raise PermissionDenied(
                'Apenas usuarios administrativos podem filtrar por CPF completo.'
            )
        cpf_digitos = limpar_digitos(cpf_raw)
        if len(cpf_digitos) != 11:
            raise ValidationError({
                'cpf': 'O CPF deve conter exatamente 11 digitos.'
            })
        cpf = cpf_digitos

    cns_completo = None
    cns_ultimos_digitos = None
    cns_raw = (params.get('cns') or '').strip()
    if cns_raw:
        cns_digitos = limpar_digitos(cns_raw)
        if len(cns_digitos) == 4:
            cns_ultimos_digitos = cns_digitos
        elif len(cns_digitos) == 15:
            if not _usuario_eh_staff(user):
                raise PermissionDenied(
                    'Apenas usuarios administrativos podem filtrar por CNS completo.'
                )
            cns_completo = cns_digitos
        else:
            raise ValidationError({
                'cns': (
                    'Informe os 4 ultimos digitos do CNS (acesso publico) '
                    'ou os 15 digitos completos (acesso administrativo).'
                )
            })

    return FiltrosFilaPublicada(
        especialidade=especialidade,
        especialidade_tipo=especialidade_tipo,
        tipo=tipo,
        situacao=situacao,
        prioridade=prioridade,
        codigo_solicitacao=codigo_solicitacao,
        ano_nascimento_de=ano_nascimento_de,
        ano_nascimento_ate=ano_nascimento_ate,
        cpf=cpf,
        cns_completo=cns_completo,
        cns_ultimos_digitos=cns_ultimos_digitos,
    )


def _filtrar_especialidade(
    queryset: QuerySet[RegistroFila],
    especialidade: str,
) -> QuerySet[RegistroFila]:
    if especialidade.isdecimal():
        return queryset.filter(publicacao__especialidade_id=int(especialidade))

    return queryset.filter(
        Q(publicacao__especialidade__slug__iexact=especialidade)
        | Q(publicacao__especialidade__nome__iexact=especialidade)
    )


def _registros_vigentes() -> QuerySet[RegistroFila]:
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
    return (
        RegistroFila.objects.visiveis()
        .filter(
            publicacao_id=Subquery(publicacao_mais_recente),
            publicacao__status=PublicacaoFila.Status.PUBLICADA,
            publicacao__inativado_em__isnull=True,
            publicacao__especialidade__ativo=True,
        )
        .select_related('publicacao__especialidade')
    )


def consultar_registros_fila_publicada(
    *,
    params,
    user=None,
) -> tuple[QuerySet[RegistroFila], list[tuple[str, str]]]:
    filtros = _parse_filtros_fila(params=params, user=user)

    queryset = _registros_vigentes().order_by('publicacao__especialidade__nome', 'posicao')

    if filtros.especialidade:
        queryset = _filtrar_especialidade(queryset, filtros.especialidade)
    if filtros.especialidade_tipo:
        queryset = queryset.filter(
            publicacao__especialidade__tipo=filtros.especialidade_tipo
        )
    if filtros.tipo:
        queryset = queryset.filter(tipo=filtros.tipo)
    if filtros.situacao:
        queryset = queryset.filter(situacao=filtros.situacao)
    if filtros.prioridade is not None:
        queryset = queryset.filter(prioridade=filtros.prioridade)
    if filtros.codigo_solicitacao:
        queryset = queryset.filter(
            codigo_solicitacao__iexact=filtros.codigo_solicitacao
        )
    if filtros.ano_nascimento_de is not None:
        queryset = queryset.filter(ano_nascimento__gte=filtros.ano_nascimento_de)
    if filtros.ano_nascimento_ate is not None:
        queryset = queryset.filter(ano_nascimento__lte=filtros.ano_nascimento_ate)
    if filtros.cpf:
        queryset = queryset.filter(paciente__cpf=filtros.cpf)
    if filtros.cns_completo:
        queryset = queryset.filter(paciente__cns=filtros.cns_completo)
    elif filtros.cns_ultimos_digitos:
        queryset = queryset.filter(
            cns_mascarado__endswith=filtros.cns_ultimos_digitos
        )

    return queryset, filtros.resumo_seguro()


def listar_registros_fila_publicada(
    *,
    params,
    user=None,
) -> QuerySet[RegistroFila]:
    queryset, _ = consultar_registros_fila_publicada(params=params, user=user)
    return queryset


def get_posicoes_paciente_ativas(*, cpf: str) -> QuerySet[RegistroFila]:
    return _registros_vigentes().filter(
        paciente__cpf=cpf,
        situacao__in=SITUACOES_ATIVAS,
    ).select_related('paciente')


def get_registros_elegiveis_historico_paciente(*, cpf: str) -> QuerySet[RegistroFila]:
    return (
        RegistroFila.objects
        .filter(
            paciente__cpf=cpf,
            publicacao__status__in=STATUS_PUBLICACOES_HISTORICO,
        )
        .select_related('paciente', 'publicacao', 'publicacao__especialidade')
    )


def get_historico_solicitacao_paciente(
    *,
    registro: RegistroFila,
) -> QuerySet[RegistroFila]:
    if (
        registro.paciente_id is None
        or registro.publicacao.status not in STATUS_PUBLICACOES_HISTORICO
    ):
        return RegistroFila.objects.none()

    if not registro.codigo_solicitacao:
        return RegistroFila.objects.filter(pk=registro.pk).select_related('publicacao')

    return (
        RegistroFila.objects
        .filter(
            paciente_id=registro.paciente_id,
            publicacao__especialidade_id=registro.publicacao.especialidade_id,
            codigo_solicitacao=registro.codigo_solicitacao,
            publicacao__status__in=STATUS_PUBLICACOES_HISTORICO,
        )
        .select_related('paciente', 'publicacao', 'publicacao__especialidade')
        .order_by(
            'publicacao__competencia',
            'publicacao__versao',
            'publicacao__publicada_em',
            'id',
        )
    )