from rest_framework.permissions import BasePermission

from ftc.models import ConfiguracaoSisreg
from ftc.modules.auth.permissions import IsSuperUser


class IsSisregConfigurator(IsSuperUser):
    message = 'Apenas superusuarios podem configurar a integracao com o SISREG.'


class IsSisregEnabled(BasePermission):
    message = 'A integracao com o SISREG nao esta habilitada.'

    def has_permission(self, request, view):
        return ConfiguracaoSisreg.carregar().habilitado
