# Organização do app FTC

`ftc` continua sendo um único app Django. As pastas `modules` agrupam a API por
área funcional, de forma parecida com módulos de um projeto NestJS:

- `modules/auth`: autenticação, permissões e contas;
- `modules/fila`: endpoints, serializers, consultas e importação de filas;
- `modules/pacientes`: API de pacientes;
- `core`: utilitários compartilhados, como mascaramento de dados.

`models`, `migrations`, `admin.py`, `apps.py`, `management` e `tests` ficam na
raiz do app para seguir o ciclo de descoberta e migração do Django. Os modelos
permanecem registrados sob o app label `ftc`; os diretórios em `modules` são
organização interna, não novos apps Django.

Cada módulo mantém suas rotas perto de suas views. `ftc/urls.py` agrega as rotas
dos módulos e `config/urls.py` monta esse conjunto sob `/api/`.
