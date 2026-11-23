from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ftc.models import Paciente
from ftc.modules.pacientes.serializers import PacienteSerializer


class PacienteListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Pacientes'],
        summary='Listar pacientes',
        description='Retorna pacientes com dados sensíveis mascarados.',
        responses={200: PacienteSerializer(many=True)},
    )
    def get(self, request):
        pacientes = Paciente.objects.all()
        serializer = PacienteSerializer(pacientes, many=True)
        return Response(serializer.data)
