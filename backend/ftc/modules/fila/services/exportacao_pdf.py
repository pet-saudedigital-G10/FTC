from __future__ import annotations

import io
import re
from collections.abc import Iterable
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ftc.core.masking import mask_cns, mask_name
from ftc.models import RegistroFila


SISTEMA_TITULO = 'Fila Transparente Cidadã (FTC)'
SUBTITULO_EXPORTACAO = 'Exportação da Lista de Espera (Dados Mascarados - LGPD)'


def _garantir_nome_mascarado(valor: str | None) -> str:
    texto = (valor or '').strip()
    if not texto:
        return '-'
    if '*' in texto or re.fullmatch(r'([A-Za-zÀ-ÖØ-öø-ÿ]\.\s*)+', texto):
        return texto
    return mask_name(texto) or '-'


def _garantir_cns_mascarado(valor: str | None) -> str:
    texto = (valor or '').strip()
    if not texto:
        return '-'
    if '*' in texto:
        return texto

    mascarado = mask_cns(texto)
    if mascarado:
        return mascarado

    digitos = re.sub(r'\D', '', texto)
    if len(digitos) >= 4:
        return f"{'*' * 11}{digitos[-4:]}"
    return '-'


class _NumberedCanvas(canvas.Canvas):
    """Adiciona rodape com numeracao 'Pagina X de Y' em todas as paginas."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_paginas = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._desenhar_rodape(total_paginas)
            super().showPage()
        super().save()

    def _desenhar_rodape(self, total_paginas: int):
        largura, _ = self._pagesize
        self.saveState()
        self.setFont('Helvetica', 8)
        self.setFillColor(colors.HexColor('#4B5563'))
        self.drawString(
            12 * mm,
            8 * mm,
            'Documento gerado automaticamente pelo sistema FTC - dados pessoais protegidos conforme LGPD.',
        )
        self.drawRightString(
            largura - 12 * mm,
            8 * mm,
            f'Página {self._pageNumber} de {total_paginas}',
        )
        self.restoreState()


def gerar_pdf_lista_espera(
    *,
    registros: Iterable[RegistroFila],
    filtros_aplicados: list[tuple[str, str]] | None = None,
) -> bytes:
    itens = list(registros)
    emitido_em = timezone.localtime()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=16 * mm,
        title='Lista de Espera - FTC',
        author=SISTEMA_TITULO,
    )

    styles = getSampleStyleSheet()
    estilo_titulo = ParagraphStyle(
        'FtcTitulo',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=16,
        textColor=colors.HexColor('#111827'),
        spaceAfter=2,
    )
    estilo_subtitulo = ParagraphStyle(
        'FtcSubtitulo',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#374151'),
        spaceAfter=6,
    )
    estilo_meta = ParagraphStyle(
        'FtcMeta',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1F2937'),
        spaceAfter=4,
    )
    estilo_cabecalho = ParagraphStyle(
        'FtcCabecalhoTabela',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.white,
    )
    estilo_celula = ParagraphStyle(
        'FtcCelulaTabela',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor('#111827'),
    )
    estilo_vazio = ParagraphStyle(
        'FtcVazio',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor('#4B5563'),
        spaceBefore=10,
    )

    elementos = [
        Paragraph(escape(SISTEMA_TITULO), estilo_titulo),
        Paragraph(escape(SUBTITULO_EXPORTACAO), estilo_subtitulo),
        Paragraph(
            (
                f"<b>Emitido em:</b> {emitido_em:%d/%m/%Y %H:%M} "
                f"&nbsp;&nbsp;|&nbsp;&nbsp; "
                f"<b>Total de registros:</b> {len(itens)}"
            ),
            estilo_meta,
        ),
    ]

    if filtros_aplicados:
        filtros_texto = ' | '.join(
            f'<b>{escape(chave)}:</b> {escape(valor)}'
            for chave, valor in filtros_aplicados
        )
        elementos.append(
            Paragraph(f'<b>Filtros aplicados:</b> {filtros_texto}', estilo_meta)
        )

    elementos.append(Spacer(1, 4 * mm))

    if not itens:
        elementos.append(
            Paragraph(
                'Nenhum registro encontrado para os filtros informados.',
                estilo_vazio,
            )
        )
    else:
        cabecalho = [
            Paragraph(titulo, estilo_cabecalho)
            for titulo in (
                'Pos.',
                'Especialidade',
                'Comp.',
                'Data Solic.',
                'Protocolo',
                'Paciente (mascarado)',
                'Ano',
                'CNS (mascarado)',
                'Prioridade',
                'Situação',
            )
        ]
        linhas = [cabecalho]

        for registro in itens:
            especialidade = registro.publicacao.especialidade
            especialidade_texto = (
                f'{especialidade.nome} ({especialidade.get_tipo_display()})'
            )
            competencia_texto = f'{registro.publicacao.competencia:%m/%Y}'
            data_texto = f'{registro.data_solicitacao:%d/%m/%Y}'
            ano_texto = (
                str(registro.ano_nascimento)
                if registro.ano_nascimento is not None
                else '-'
            )
            nome_texto = _garantir_nome_mascarado(registro.nome_mascarado)
            cns_texto = _garantir_cns_mascarado(registro.cns_mascarado)

            linhas.append([
                Paragraph(str(registro.posicao), estilo_celula),
                Paragraph(escape(especialidade_texto), estilo_celula),
                Paragraph(competencia_texto, estilo_celula),
                Paragraph(data_texto, estilo_celula),
                Paragraph(escape(registro.codigo_solicitacao), estilo_celula),
                Paragraph(escape(nome_texto), estilo_celula),
                Paragraph(ano_texto, estilo_celula),
                Paragraph(escape(cns_texto), estilo_celula),
                Paragraph(
                    escape(registro.get_prioridade_display()),
                    estilo_celula,
                ),
                Paragraph(
                    escape(registro.get_situacao_display()),
                    estilo_celula,
                ),
            ])

        # Largura util em A4 paisagem (297mm - 24mm margens = 273mm)
        larguras_colunas = [
            14 * mm,  # Pos.
            48 * mm,  # Especialidade
            18 * mm,  # Comp.
            22 * mm,  # Data Solic.
            28 * mm,  # Protocolo
            43 * mm,  # Paciente (mascarado)
            13 * mm,  # Ano
            33 * mm,  # CNS (mascarado)
            20 * mm,  # Prioridade
            34 * mm,  # Situacao
        ]

        tabela = Table(linhas, colWidths=larguras_colunas, repeatRows=1)
        tabela.setStyle(
            TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A5F')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                (
                    'ROWBACKGROUNDS',
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor('#F3F4F6')],
                ),
                ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#D1D5DB')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ])
        )
        elementos.append(tabela)

    doc.build(elementos, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()