from __future__ import annotations

import re


def mask_name(value: str | None) -> str:
    if not isinstance(value, str):
        return ''

    partes = value.strip().split()
    if not partes:
        return ''

    resultado = [
        parte[0] + '*' * (len(parte) - 1)
        for parte in partes
    ]
    return ' '.join(resultado)


def mask_cpf(value: str | None) -> str:
    if not isinstance(value, str):
        return ''

    digits = re.sub(r'\D', '', value)
    if len(digits) != 11:
        return ''

    return f'***.***.***-{digits[-2:]}'


def mask_cns(value: str | None) -> str:
    if not isinstance(value, str):
        return ''

    digits = re.sub(r'\D', '', value)
    if len(digits) != 15:
        return ''

    return f"{'*' * 11}{digits[-4:]}"


def mask_queue_name(value: str | None) -> str:
    texto = (value or '').strip()
    if re.fullmatch(r'(?:[A-Za-zÀ-ÖØ-öø-ÿ]\.\s*)+', texto):
        return texto
    return mask_name(texto)


def mask_queue_cns(value: str | None) -> str:
    digits = re.sub(r'\D', '', value or '')
    return f"{'*' * 11}{digits[-4:]}" if len(digits) >= 4 else ''


def mask_queue_cpf(value: str | None) -> str:
    if value and re.fullmatch(r'\*{3}\.\*{3}\.\*{3}-\d{2}', value):
        return value
    return mask_cpf(value)
