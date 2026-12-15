from django.urls import include, path

urlpatterns = [
    path('', include('ftc.modules.sisreg.urls')),
    path('', include('ftc.modules.auth.urls')),
    path('', include('ftc.modules.fila.urls')),
    path('', include('ftc.modules.pacientes.urls')),
]
