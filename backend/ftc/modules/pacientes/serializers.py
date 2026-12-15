from rest_framework import serializers

from ftc.core.masking import mask_cns, mask_cpf, mask_name
from ftc.models import Paciente


class PacienteSerializer(serializers.ModelSerializer):
    cpf = serializers.SerializerMethodField()
    cns = serializers.SerializerMethodField()
    nome_completo = serializers.SerializerMethodField()

    class Meta:
        model = Paciente
        fields = ('cpf', 'cns', 'nome_completo')

    def get_cpf(self, obj: Paciente) -> str:
        return mask_cpf(obj.cpf)

    def get_cns(self, obj: Paciente) -> str:
        return mask_cns(obj.cns)

    def get_nome_completo(self, obj: Paciente) -> str:
        return mask_name(obj.nome_completo)
