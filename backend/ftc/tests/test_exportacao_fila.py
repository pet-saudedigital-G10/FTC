import io
from datetime import date

import pdfplumber
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from ftc.core.masking import mask_cns, mask_cpf, mask_name
from ftc.models import Especialidade, Paciente, PublicacaoFila, RegistroFila
from ftc.modules.fila.services import gerar_pdf_lista_espera


class ExportacaoListaEsperaPDFTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse('fila-registro-exportar')

        self.staff = get_user_model().objects.create_user(
            username='export-staff',
            password='SenhaForte123!',
            is_staff=True,
        )
        self.cpf_real = '10000000001'
        self.cns_real = '700000000001111'
        self.nome_real = 'Joao da Silva Santos'

        self.cidadao = get_user_model().objects.create_user(
            username=self.cpf_real,
            password='SenhaCidadao123!',
            is_staff=False,
        )
        self.paciente = Paciente.objects.create(
            cpf=self.cpf_real,
            cns=self.cns_real,
            nome_completo=self.nome_real,
        )

        self.pediatria = Especialidade.objects.create(
            nome='Pediatria',
            slug='consulta-pediatria-exp',
            tipo=Especialidade.Tipo.CONSULTA,
        )
        self.ultrassom = Especialidade.objects.create(
            nome='Ultrassonografia',
            slug='exame-ultrassonografia-exp',
            tipo=Especialidade.Tipo.EXAME,
        )

        self.pub_pediatria = PublicacaoFila.objects.create(
            especialidade=self.pediatria,
            competencia=date(2026, 4, 1),
            versao=1,
            arquivo_original='filas/pediatria-exp.pdf',
            hash_arquivo='a' * 64,
            status=PublicacaoFila.Status.PUBLICADA,
            importado_por=self.staff,
        )
        self.pub_arquivada = PublicacaoFila.objects.create(
            especialidade=self.pediatria,
            competencia=date(2026, 3, 1),
            versao=1,
            arquivo_original='filas/pediatria-antiga.pdf',
            hash_arquivo='b' * 64,
            status=PublicacaoFila.Status.ARQUIVADA,
            importado_por=self.staff,
        )
        self.pub_ultrassom = PublicacaoFila.objects.create(
            especialidade=self.ultrassom,
            competencia=date(2026, 4, 1),
            versao=1,
            arquivo_original='filas/ultrassom-exp.pdf',
            hash_arquivo='c' * 64,
            status=PublicacaoFila.Status.PUBLICADA,
            importado_por=self.staff,
        )

        self.registro_pediatria = RegistroFila.objects.create(
            publicacao=self.pub_pediatria,
            paciente=self.paciente,
            data_solicitacao=date(2026, 4, 5),
            nome_mascarado=mask_name(self.nome_real),
            ano_nascimento=1988,
            cpf_mascarado=mask_cpf(self.cpf_real),
            cns_mascarado=mask_cns(self.cns_real),
            codigo_solicitacao='PED-100',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_1,
            tipo=RegistroFila.Tipo.PENDENTES,
            situacao=RegistroFila.Situacao.AGUARDANDO_REGULACAO,
        )
        self.registro_inativado = RegistroFila.objects.create(
            publicacao=self.pub_pediatria,
            data_solicitacao=date(2026, 4, 6),
            nome_mascarado=mask_name('Carlos Inativado'),
            ano_nascimento=1992,
            cns_mascarado=mask_cns('700000000002222'),
            codigo_solicitacao='PED-INAT',
            posicao=2,
            prioridade=RegistroFila.Prioridade.NIVEL_2,
            tipo=RegistroFila.Tipo.PENDENTES,
            situacao=RegistroFila.Situacao.PENDENTE,
            inativado_em=timezone.now(),
        )
        self.registro_arquivado = RegistroFila.objects.create(
            publicacao=self.pub_arquivada,
            data_solicitacao=date(2026, 3, 1),
            nome_mascarado=mask_name('Ana Arquivada'),
            ano_nascimento=1995,
            cns_mascarado=mask_cns('700000000003333'),
            codigo_solicitacao='PED-ARQ',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_3,
            tipo=RegistroFila.Tipo.SOLICITADAS,
            situacao=RegistroFila.Situacao.SOLICITADO,
        )
        self.registro_exame = RegistroFila.objects.create(
            publicacao=self.pub_ultrassom,
            data_solicitacao=date(2026, 4, 7),
            nome_mascarado=mask_name('Maria Exame'),
            ano_nascimento=2001,
            cns_mascarado=mask_cns('700000000004444'),
            codigo_solicitacao='USG-200',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_3,
            tipo=RegistroFila.Tipo.SOLICITADAS,
            situacao=RegistroFila.Situacao.SOLICITADO,
        )

    def _extrair_texto_pdf(self, conteudo: bytes) -> str:
        with pdfplumber.open(io.BytesIO(conteudo)) as documento:
            return '\n'.join(pagina.extract_text() or '' for pagina in documento.pages)

    def test_exportacao_publica_gera_pdf_valido_mascarado_e_respeita_pb10(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment; filename="lista-espera-', response['Content-Disposition'])
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertTrue(response.content.startswith(b'%PDF-'))

        texto = self._extrair_texto_pdf(response.content)
        self.assertIn('PED-100', texto)
        self.assertIn('USG-200', texto)
        self.assertIn(mask_name(self.nome_real), texto)
        self.assertIn(mask_cns(self.cns_real), texto)

        # Registros inativados e publicacoes arquivadas nao podem sair no PDF
        self.assertNotIn('PED-INAT', texto)
        self.assertNotIn('PED-ARQ', texto)

        # Nenhum dado pessoal bruto pode aparecer no documento
        self.assertNotIn(self.nome_real, texto)
        self.assertNotIn(self.cpf_real, texto)
        self.assertNotIn(self.cns_real, texto)

    def test_exportacao_aplica_filtros_publicos(self):
        response = self.client.get(
            self.url,
            {
                'categoria': 'Exame',
                'protocolo': 'usg-200',
                'cns': '4444',
                'ano_nascimento_de': '2000',
                'ano_nascimento_ate': '2005',
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        texto = self._extrair_texto_pdf(response.content)
        self.assertIn('USG-200', texto)
        self.assertNotIn('PED-100', texto)

    def test_exportacao_bloqueia_cpf_e_cns_completo_para_nao_staff(self):
        for usuario in (None, self.cidadao):
            self.client.force_authenticate(user=usuario)
            for params in (
                {'cpf': self.cpf_real},
                {'cns': self.cns_real},
            ):
                with self.subTest(user=usuario, params=params):
                    response = self.client.get(self.url, params)
                    self.assertEqual(
                        response.status_code,
                        status.HTTP_403_FORBIDDEN,
                    )

    def test_staff_exporta_com_cpf_e_cns_completos_sem_vazar_dados_brutos(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(
            self.url,
            {'cpf': self.cpf_real, 'cns': self.cns_real},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        texto = self._extrair_texto_pdf(response.content)
        self.assertIn('PED-100', texto)
        self.assertNotIn('USG-200', texto)

        # Mesmo no resumo de filtros aplicados, CPF e CNS devem sair mascarados
        self.assertIn(mask_cpf(self.cpf_real), texto)
        self.assertIn(mask_cns(self.cns_real), texto)
        self.assertNotIn(self.cpf_real, texto)
        self.assertNotIn(self.cns_real, texto)
        self.assertNotIn(self.nome_real, texto)

    def test_exportacao_vazia_retorna_pdf_valido_com_mensagem(self):
        response = self.client.get(self.url, {'protocolo': 'INEXISTENTE-999'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        texto = self._extrair_texto_pdf(response.content)
        self.assertIn('Nenhum registro encontrado', texto)

    def test_exportacao_com_parametro_invalido_retorna_400(self):
        response = self.client.get(self.url, {'ano_nascimento_de': 'invalido'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_mascara_parcial_nao_expoe_dados_na_lista_ou_pdf(self):
        registro = self.registro_pediatria
        registro.nome_mascarado = 'J*** Silva'
        registro.cns_mascarado = '*12345678901111'
        registro.cpf_mascarado = self.cpf_real
        registro.save()

        lista = self.client.get(reverse('fila-registro-list'), {'protocolo': 'PED-100'})
        self.assertEqual(lista.status_code, status.HTTP_200_OK)
        item = lista.json()[0]
        self.assertEqual(item['nome_mascarado'], 'J*** S****')
        self.assertEqual(item['cns_mascarado'], mask_cns(self.cns_real))
        self.assertEqual(item['cpf_mascarado'], mask_cpf(self.cpf_real))

        texto = self._extrair_texto_pdf(self.client.get(self.url).content)
        self.assertIn(item['nome_mascarado'], texto)
        self.assertIn(item['cns_mascarado'], texto)
        self.assertIn(item['tipo_display'], texto)
        self.assertNotIn('Silva', texto)
        self.assertNotIn('1234567890', texto)

    def test_limita_filtros_de_texto_antes_de_gerar_pdf(self):
        for campo, tamanho in [('especialidade', 256), ('protocolo', 51)]:
            with self.subTest(campo=campo):
                resposta = self.client.get(self.url, {campo: '9' * tamanho})
                self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)

    def test_pdf_com_varias_paginas_repete_cabecalho_e_numera_paginas(self):
        pdf = gerar_pdf_lista_espera(registros=[self.registro_pediatria] * 50)
        with pdfplumber.open(io.BytesIO(pdf)) as documento:
            total = len(documento.pages)
            self.assertGreater(total, 1)
            linhas = 0
            for numero, pagina in enumerate(documento.pages, 1):
                texto = pagina.extract_text()
                self.assertIn('Protocolo', texto)
                self.assertIn(f'Página {numero} de {total}', texto)
                linhas += texto.count('PED-100')
            self.assertEqual(linhas, 50)
