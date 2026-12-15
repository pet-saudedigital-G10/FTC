# FTC — Fila Transparente Cidadã

Aplicação para consulta e administração de filas de regulação em saúde.

Este repositório é um monorepo composto por:

- `backend/`: API desenvolvida com Django e Django REST Framework;
- `frontend/`: aplicação web desenvolvida com Next.js.

## Estrutura do projeto

```text
.
├── backend/
│   ├── config/            # Configurações do Django
│   ├── ftc/               # Aplicação, modelos, serviços, rotas e testes
│   ├── .env.example       # Exemplo das variáveis do backend
│   ├── manage.py
│   └── requirements.txt
├── frontend/
│   ├── public/            # Arquivos estáticos
│   ├── src/               # Páginas, componentes e integração com a API
│   ├── .env.example       # Exemplo das variáveis do frontend
│   └── package.json
└── README.md
```

## Requisitos

Antes de começar, instale:

- Git;
- Python 3.10 ou superior;
- Node.js e npm;
- PostgreSQL, caso o backend esteja configurado para usar um banco local.

## Clonando o repositório

```bash
git clone URL_DO_REPOSITORIO
cd NOME_DO_REPOSITORIO
```

## Configurando o backend

Entre na pasta do backend:

```bash
cd backend
```

Crie um ambiente virtual:

```bash
python -m venv venv
```

No Windows PowerShell, ative-o com:

```powershell
.\venv\Scripts\Activate.ps1
```

Se o PowerShell bloquear a ativação, permita a execução somente na sessão atual e
tente novamente:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

No Git Bash:

```bash
source venv/Scripts/activate
```

No Linux ou macOS:

```bash
source venv/bin/activate
```

Instale as dependências:

```bash
pip install -r requirements.txt
```

Crie o arquivo local de variáveis de ambiente a partir do exemplo:

```powershell
Copy-Item .env.example .env
```

No Linux ou macOS:

```bash
cp .env.example .env
```

Revise o `.env` e informe, principalmente, a chave secreta e os dados de conexão
com o banco. O arquivo contém também as configurações de CORS, limites de requisição,
tokens JWT, importação de PDF e segurança.

Execute as migrations:

```bash
python manage.py migrate
```

Se precisar acessar o painel administrativo, crie um superusuário:

```bash
python manage.py createsuperuser
```

Inicie a API:

```bash
python manage.py runserver
```

O backend ficará disponível em:

- API: <http://127.0.0.1:8000/>;
- Django Admin: <http://127.0.0.1:8000/admin/>;
- Swagger: <http://127.0.0.1:8000/api/docs/>;
- Redoc: <http://127.0.0.1:8000/api/redoc/>.

## Configurando o frontend

Em outro terminal, partindo da raiz do repositório, entre na pasta do frontend:

```bash
cd frontend
```

Instale as dependências:

```bash
npm install
```

Crie o arquivo local de variáveis de ambiente:

```powershell
Copy-Item .env.example .env
```

No Linux ou macOS:

```bash
cp .env.example .env
```

Por padrão, o frontend espera encontrar o Django em:

```env
DJANGO_API_URL=http://localhost:8000
```

Inicie o servidor de desenvolvimento:

```bash
npm run dev
```

A aplicação ficará disponível em <http://localhost:3000/>.

As chamadas feitas pelo navegador usam o proxy de mesma origem
`/api/backend/*`. Por isso, os caminhos declarados em
`frontend/src/lib/api-routes.ts` devem conter o prefixo completo `/api/` das
rotas do Django. O cliente mantém os tokens de acesso e atualização, renova a
sessão após respostas `401` e invalida o refresh token no logout.

## Dados de desenvolvimento

O seeder cria dados de fila e duas contas de desenvolvimento:

```powershell
cd backend
python manage.py database_seeder
```

- administrador: `servidor.saude` / `SenhaForte123!`;
- cidadão: `10000000001` / `SenhaCidadao123!`;
- CNS do cidadão de exemplo: `700000000000001`.

As contas são criadas ou atualizadas de forma idempotente. As credenciais podem
ser substituídas sem editar código:

```powershell
python manage.py database_seeder `
  --admin-username outro.admin `
  --admin-password OutraSenhaForte123! `
  --cidadao-cpf 10000000002 `
  --cidadao-password OutraSenhaCidadao123!
```

Essas credenciais destinam-se somente ao ambiente de desenvolvimento.

## Autenticação administrativa

O login administrativo utilizado pelo frontend é feito pela API:

```text
POST /api/admin/auth/login/
```

Esse endpoint retorna tokens JWT e não corresponde ao login do Django Admin. A
API espera o token no cabeçalho `Authorization: Bearer <access_token>`; cookies e
sessões do Django não são usados pelo frontend.

O cadastro de usuários administrativos é feito em:

```text
POST /api/admin/users/
```

O primeiro superusuário deve ser criado com `python manage.py createsuperuser`.
Depois disso, somente um superusuário autenticado pode cadastrar outros usuários
administrativos pela API. O cadastro exige `username` e `password`; `email`,
`first_name` e `last_name` são opcionais. O usuário deve estar ativo e possuir
`is_staff=True`.

## Atualização administrativa da fila por PDF

Funcionários autenticados com `is_staff=True` podem substituir a fila publicada:

```text
POST /api/admin/filas/atualizar/
```

A requisição usa `multipart/form-data` e recebe:

- `arquivo`: PDF da lista de regulação;
- `especialidade`: ID de uma especialidade ativa;
- `competencia`: mês no formato `AAAA-MM`;
- `observacao`: texto opcional para auditoria.

Exemplo:

```bash
curl -X POST http://127.0.0.1:8000/api/admin/filas/atualizar/ \
  -H "Authorization: Bearer <access_token>" \
  -F "arquivo=@fila-pediatria.pdf;type=application/pdf" \
  -F "especialidade=1" \
  -F "competencia=2026-04" \
  -F "observacao=Atualizacao mensal"
```

O importador reconhece os modelos de regulação, planilha da Central e filas de
reabilitação em `backend/docs`. Se houver várias filas no mesmo PDF, importe o
arquivo uma vez por especialidade. O sistema seleciona a seção correspondente
e rejeita uma segunda importação do mesmo arquivo para a mesma especialidade.

A posição identifica a ordem na fila. Quando não há procedimento na linha, a
consulta usa o tipo e o nome da especialidade. Campos ausentes ficam em branco.
Na reabilitação, a data do encaminhamento é a data da solicitação e a UBS de
referência é a unidade solicitante. Datas ilegíveis ficam em branco.
A classificação de risco é armazenada separadamente, sem conversão automática
para prioridade. A coluna `Prioridade` aceita 1 a 4, P1 a P4 ou os rótulos do
filtro. Valores inválidos impedem a publicação.

Somente o CPF completo, com ou sem pontuação, permite vincular uma linha a um
paciente cadastrado. Se o CPF estiver ausente, mascarado ou sem correspondência,
ou se o histórico da solicitação indicar outro paciente ou data, a linha fica
sem vínculo pessoal. Relatórios antigos com apenas CNS continuam aceitos para
a fila pública. O sistema mascara nome, CPF e CNS antes da publicação.

O PDF inteiro é validado antes de qualquer troca. Em caso de sucesso, a publicação
anterior da especialidade passa para `ARQUIVADA`, a nova passa para `PUBLICADA` e
somente os novos registros aparecem na API pública. A versão arquivada permanece
no banco para auditoria. Um PDF inválido ou duplicado, ou uma falha de gravação,
não altera a fila vigente.

Novas especialidades também podem ser cadastradas por funcionários autenticados
com `is_staff=True`:

```text
POST /api/admin/filas/especialidades/
Content-Type: application/json
```

Envie o nome e o tipo (`CONSULTA` ou `EXAME`), por exemplo:

```json
{
  "nome": "Nutrição",
  "tipo": "CONSULTA"
}
```

O slug é gerado automaticamente e a especialidade fica disponível no seletor de
importação de PDF e na lista pública.

## SISREG como segunda fonte de dados

A integração ambulatorial é opcional. O fluxo por PDF continua disponível.
Acesse `/dashboard/sisreg` com uma conta administrativa. A integração começa
desligada e a publicação pelo SISREG vem bloqueada separadamente.

1. O superusuário configura o ambiente, CNES, segredo, índice ambulatorial e
   centrais reguladoras autorizadas. Use o botão de teste antes de salvar.
   O teste consulta a contagem do índice, sem publicar nem salvar a configuração.
2. Com a integração ativa, a equipe administrativa consulta grupos e solicitações
   mascaradas. As consultas ocorrem ao abrir ou atualizar o painel e ao mudar de
   grupo ou página. Não há sincronização agendada.
3. Para publicar, primeiro valide com a Central a correspondência entre grupos
   e especialidades e a ordenação local por risco, data e protocolo. A posição
   é calculada pela FTC. O risco de origem fica separado das prioridades P1 a P4.
   Depois configure `SISREG_PERMITIR_PUBLICACAO=true` no backend e reinicie-o.
4. Selecione um grupo e a especialidade de destino. Confirme a publicação.
   A operação lê novamente o grupo inteiro e arquiva a versão vigente apenas
   após validar os dados. A publicação é uma versão da fila da especialidade,
   sem concatenar linhas de arquivos e consultas distintas. Um novo PDF pode
   atualizar a mesma fila.

O cadastro do paciente é localizado exclusivamente por CPF completo. A consulta
de prévia não pede CPF. A importação mantém nome e documentos mascarados.
O painel registra a origem PDF ou SISREG. A tela pública mantém as oito colunas.
A unidade depende da disponibilidade do campo no índice autorizado.

As rotas administrativas ficam em `/api/admin/sisreg/`. Use GET para `status/`,
`grupos/` e `fila/?grupo=0701001&pagina=1`, POST para `importar/`, GET ou PUT
para `configuracao/` e POST para `configuracao/testar/`. Somente superusuários
configuram ou testam credenciais. A chave de criptografia deriva de `SECRET_KEY`.
Se trocar a chave, informe novamente o segredo. Use HTTPS e mantenha separados
os ambientes de homologação e produção.

O cliente segue o contrato proposto no PR #57. Confirme URLs e campos do índice
em homologação antes de liberar a publicação. Consulte as [orientações do SUS
sobre acesso ao SISREG](https://webatendimento.saude.gov.br/faq/sisreg).

## Acesso do cidadão

O login do cidadão usa uma conta Django comum, com `is_staff=False`, cujo
`username` deve ser exatamente o CPF com 11 dígitos de um registro existente em
`Paciente`. Essa vinculação impede que uma conta consulte filas de outro CPF.

Endpoints utilizados pelo frontend:

- `POST /api/auth/cidadao/register/`;
- `POST /api/auth/cidadao/login/`;
- `POST /api/auth/cidadao/refresh/`;
- `POST /api/auth/cidadao/logout/`;
- `GET /api/auth/cidadao/me/`;
- `GET /api/cidadao/filas/`;
- `GET /api/filas/registros/<id>/comprovante/`.

Para criar uma conta, informe o CPF de um paciente já cadastrado na rede de saúde,
a senha e a confirmação. A API recebe o CPF com 11 dígitos, sem pontuação.
O campo `cns` é opcional. Se informado, deve conter os 15 dígitos do CNS do mesmo
paciente. Se já houver uma conta vinculada ao CPF, a API retorna HTTP 400 com
a mensagem “Já existe uma conta com este CPF.” no campo `cpf`.

Exemplo de cadastro sem CNS

```json
{
  "cpf": "10000000001",
  "password": "NovaSenhaCidadao123!",
  "password_confirmation": "NovaSenhaCidadao123!"
}
```

O endpoint cria somente contas comuns (`is_staff=False`). Contas administrativas
continuam sendo cadastradas por um superusuário em `POST /api/admin/users/`.

No frontend, o fluxo está disponível em `/cadastro`. Depois de validar os dados,
a conta é criada e o login é realizado automaticamente. A área `/acesso` lista
somente as solicitações do cidadão autenticado e permite emitir o comprovante das
solicitações ativas elegíveis. O comprovante usa a data de emissão, os dados
mascarados e a orientação retornados pelo backend.

## Consulta pública da fila

A página `/fila-publica` oferece dois modos de consulta sem autenticação:

- consulta individual por CPF em `POST /api/filas/posicao/?visao=publica`
- lista geral em `GET /api/filas/registros/?visao=publica`, com filtros por
  especialidade e prioridade

As duas tabelas exibem posição, data de solicitação, protocolo, nome e CNS
mascarados, procedimento ou exame, unidade solicitante e prioridade.
A API mantém o formato anterior quando o cliente omite `visao=publica`.

As opções dos filtros e as especialidades ativas são fornecidas por:

- `GET /api/filas/opcoes/`;
- `GET /api/filas/especialidades/`.

O comprovante oficial não é gerado apenas com os dados da consulta pública. Ele
exige a sessão do cidadão e valida no backend se o registro pertence ao usuário,
se está na publicação vigente e se a situação ainda permite emissão.

## Testes e verificações

Para verificar o backend:

```bash
cd backend
python manage.py check
python manage.py test
```

Para verificar o frontend:

```bash
cd frontend
npm run lint
npm run build
```

## Atualizando dependências

Ao adicionar uma dependência Python, atualize o arquivo do backend:

```bash
cd backend
pip freeze > requirements.txt
```

As dependências do frontend devem ser instaladas com `npm install`, mantendo
`package.json` e `package-lock.json` versionados.

## Fluxo de desenvolvimento

Execute os comandos Git na raiz do monorepo. Antes de começar:

```bash
git pull
```

Depois das alterações:

```bash
git status
git add .
git commit -m "descrição da alteração"
git push
```

Não envie ao repositório arquivos `.env`, ambientes virtuais, bancos locais,
`node_modules` ou artefatos de build. Os arquivos `.gitignore` dentro de
`backend/` e `frontend/` protegem esses conteúdos em seus respectivos projetos.
