from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from ftc.models import Especialidade


class CadastroEspecialidadeTests(APITestCase):
    def test_cadastra_consulta_e_retorna_rotulo_do_tipo(self):
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_authenticate(user=staff)

        resposta = self.client.post(
            reverse('admin-fila-especialidade-create'),
            {'nome': 'Endocrinologia', 'tipo': 'CONSULTA'},
            format='json',
        )

        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resposta.data['tipo_display'], 'Consulta')
        especialidade = Especialidade.objects.get(pk=resposta.data['id'])
        self.assertEqual(especialidade.nome, 'Endocrinologia')
        self.assertEqual(especialidade.tipo, Especialidade.Tipo.CONSULTA)
