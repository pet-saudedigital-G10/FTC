from django.urls import path

from ftc.modules.pacientes.views import PacienteListView


urlpatterns = [
    path('pacientes/', PacienteListView.as_view(), name='pacientes'),
]
