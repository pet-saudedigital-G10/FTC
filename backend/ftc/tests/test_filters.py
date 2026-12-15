from datetime import date

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from ftc.core.masking import mask_cns, mask_cpf, mask_name
from ftc.models import Especialidade, Paciente, PublicacaoFila, RegistroFila


class RegistroFilaFilterTests(APITestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username='filter-admin',
            password='SenhaForte123!',
        )
        self.staff = get_user_model().objects.create_user(
            username='filter-staff',
            password='SenhaForte123!',
            is_staff=True,
        )
        self.cidadao_cpf = '12345678901'
        self.cidadao_cns = '700000000000101'
        self.cidadao = get_user_model().objects.create_user(
            username=self.cidadao_cpf,
            password='SenhaCidadao123!',
            is_staff=False,
        )

        self.pediatria = Especialidade.objects.create(
            nome='Pediatria',
            slug='consulta-pediatria',
            tipo=Especialidade.Tipo.CONSULTA,
        )
        self.cardiologia = Especialidade.objects.create(
            nome='Cardiologia',
            slug='consulta-cardiologia',
            tipo=Especialidade.Tipo.CONSULTA,
        )
        self.ultrassom = Especialidade.objects.create(
            nome='Ultrassonografia',
            slug='exame-ultrassonografia',
            tipo=Especialidade.Tipo.EXAME,
        )

        self.publicacao_pediatria = self.criar_publicacao(
            self.pediatria,
            hash_arquivo='1' * 64,
        )
        self.publicacao_cardiologia = self.criar_publicacao(
            self.cardiologia,
            hash_arquivo='2' * 64,
        )
        self.publicacao_ultrassom = self.criar_publicacao(
            self.ultrassom,
            hash_arquivo='3' * 64,
        )
        self.publicacao_rascunho = self.criar_publicacao(
            self.pediatria,
            competencia=date(2026, 5, 1),
            status=PublicacaoFila.Status.RASCUNHO,
            hash_arquivo='4' * 64,
        )

        paciente = Paciente.objects.create(
            cpf=self.cidadao_cpf,
            cns=self.cidadao_cns,
            nome_completo='Maria Souza Oliveira',
        )
        self.criar_registro(
            self.publicacao_pediatria,
            paciente=paciente,
            codigo='PED-1',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_1,
            tipo=RegistroFila.Tipo.SOLICITADAS,
            situacao=RegistroFila.Situacao.SOLICITADO,
            ano_nascimento=1985,
            cns=self.cidadao_cns,
        )
        self.criar_registro(
            self.publicacao_pediatria,
            codigo='PED-2',
            posicao=2,
            prioridade=RegistroFila.Prioridade.NIVEL_2,
            tipo=RegistroFila.Tipo.PENDENTES,
            situacao=RegistroFila.Situacao.AGUARDANDO_REGULACAO,
            ano_nascimento=1995,
            cns='700000000000202',
        )
        self.criar_registro(
            self.publicacao_cardiologia,
            codigo='CAR-1',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_1,
            tipo=RegistroFila.Tipo.PENDENTES,
            situacao=RegistroFila.Situacao.PENDENTE,
            ano_nascimento=2002,
            cns='700000000000303',
        )
        self.criar_registro(
            self.publicacao_ultrassom,
            codigo='USG-1',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_3,
            tipo=RegistroFila.Tipo.BAIXADAS,
            situacao=RegistroFila.Situacao.BAIXADO_INTERNADO_CRL,
            ano_nascimento=1978,
            cns='700000000000404',
        )
        self.criar_registro(
            self.publicacao_rascunho,
            codigo='DRAFT-1',
            posicao=1,
            prioridade=RegistroFila.Prioridade.NIVEL_1,
            tipo=RegistroFila.Tipo.SOLICITADAS,
            situacao=RegistroFila.Situacao.SOLICITADO,
        )

    def criar_publicacao(
        self,
        especialidade,
        *,
        competencia=date(2026, 4, 1),
        status=PublicacaoFila.Status.PUBLICADA,
        hash_arquivo,
    ):
        return PublicacaoFila.objects.create(
            especialidade=especialidade,
            competencia=competencia,
            versao=1,
            arquivo_original=f'filas/teste-{hash_arquivo[:4]}.csv',
            hash_arquivo=hash_arquivo,
            status=status,
            importado_por=self.admin,
        )

    def criar_registro(
        self,
        publicacao,
        *,
        codigo,
        posicao,
        prioridade,
        tipo,
        situacao,
        paciente=None,
        ano_nascimento=1990,
        cns='700000000000999',
        inativado_em=None,
    ):
        return RegistroFila.objects.create(
            publicacao=publicacao,
            paciente=paciente,
            data_solicitacao=date(2026, 4, 6),
            nome_mascarado=mask_name('Paciente Teste'),
            ano_nascimento=ano_nascimento,
            cpf_mascarado=mask_cpf('12345678901'),
            cns_mascarado=mask_cns(cns),
            codigo_solicitacao=codigo,
            posicao=posicao,
            prioridade=prioridade,
            tipo=tipo,
            situacao=situacao,
            inativado_em=inativado_em,
        )

    def test_lista_apenas_registros_publicados(self):
        response = self.client.get(reverse('fila-registro-list'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 4)
        codigos = {item['codigo_solicitacao'] for item in response.data}
        self.assertNotIn('DRAFT-1', codigos)

    def test_filtra_por_especialidade_slug(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'especialidade': 'consulta-pediatria'},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item['codigo_solicitacao'] for item in response.data},
            {'PED-1', 'PED-2'},
        )

    def test_filtra_por_tipo_e_prioridade(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'tipo': 'Pendentes', 'prioridade': '1'},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response.data],
            ['CAR-1'],
        )

    def test_filtra_por_situacao_com_label(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'situacao': 'Aguardando regulacao'},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response.data],
            ['PED-2'],
        )

    def test_filtra_por_especialidade_tipo_e_demais_parametros(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {
                'categoria': 'Exame',
                'especialidade': 'exame-ultrassonografia',
                'tipo': 'Baixadas',
                'situacao': 'Baixado - Internado CRL',
                'prioridade': '3',
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response.data],
            ['USG-1'],
        )

    def test_prioridade_invalida_retorna_400(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'prioridade': 'alta'},
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_filtra_por_protocolo_e_codigo_solicitacao_alfanumerico(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'protocolo': 'ped-1'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response.data],
            ['PED-1'],
        )

        response_codigo = self.client.get(
            reverse('fila-registro-list'),
            {'codigo_solicitacao': 'USG-1'},
        )
        self.assertEqual(response_codigo.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response_codigo.data],
            ['USG-1'],
        )

    def test_filtra_por_ultimos_4_digitos_do_cns_publicamente(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'cns': '0202'},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response.data],
            ['PED-2'],
        )

    def test_filtra_por_intervalo_de_ano_nascimento(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'ano_nascimento_de': '1985', 'ano_nascimento_ate': '1995'},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item['codigo_solicitacao'] for item in response.data},
            {'PED-1', 'PED-2'},
        )

    def test_intervalo_ano_nascimento_invalido_retorna_400(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'ano_nascimento_de': '2000', 'ano_nascimento_ate': '1990'},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cpf_e_cns_completos_bloqueados_para_anonimo_e_cidadao(self):
        for usuario in (None, self.cidadao):
            self.client.force_authenticate(user=usuario)
            for params in (
                {'cpf': self.cidadao_cpf},
                {'cns': self.cidadao_cns},
            ):
                with self.subTest(user=usuario, params=params):
                    response = self.client.get(
                        reverse('fila-registro-list'),
                        params,
                    )
                    self.assertEqual(
                        response.status_code,
                        status.HTTP_403_FORBIDDEN,
                    )

    def test_staff_pode_filtrar_por_cpf_e_cns_completos(self):
        self.client.force_authenticate(user=self.staff)

        response_cpf = self.client.get(
            reverse('fila-registro-list'),
            {'cpf': '123.456.789-01'},
        )
        self.assertEqual(response_cpf.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response_cpf.data],
            ['PED-1'],
        )

        response_cns = self.client.get(
            reverse('fila-registro-list'),
            {'cns': self.cidadao_cns},
        )
        self.assertEqual(response_cns.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['codigo_solicitacao'] for item in response_cns.data],
            ['PED-1'],
        )

    def test_cns_com_tamanho_invalido_retorna_400(self):
        response = self.client.get(
            reverse('fila-registro-list'),
            {'cns': '123456'},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_registro_inativado_nao_aparece_na_listagem(self):
        self.criar_registro(
            self.publicacao_pediatria,
            codigo='PED-INATIVO',
            posicao=3,
            prioridade=RegistroFila.Prioridade.NIVEL_1,
            tipo=RegistroFila.Tipo.PENDENTES,
            situacao=RegistroFila.Situacao.PENDENTE,
            inativado_em=timezone.now(),
        )

        response = self.client.get(reverse('fila-registro-list'))
        codigos = {item['codigo_solicitacao'] for item in response.data}
        self.assertNotIn('PED-INATIVO', codigos)