const adminFilaRegistrosBase = (
  process.env.NEXT_PUBLIC_ADMIN_FILA_REGISTROS_BASE_PATH ??
  "/api/admin/filas/registros/"
).replace(/\/?$/, "/");

const adminFilaEspecialidadesBase = (
  process.env.NEXT_PUBLIC_ADMIN_FILA_ESPECIALIDADES_BASE_PATH ??
  "/api/admin/filas/especialidades/"
).replace(/\/?$/, "/");

const filaComprovanteBase = (
  process.env.NEXT_PUBLIC_FILA_COMPROVANTE_BASE_PATH ??
  "/api/filas/registros/"
).replace(/\/?$/, "/");

export const apiRoutes = {
  adminUsers:
    process.env.NEXT_PUBLIC_ADMIN_USERS_PATH ?? "/api/admin/users/",
  adminLogin:
    process.env.NEXT_PUBLIC_ADMIN_LOGIN_PATH ?? "/api/admin/auth/login/",
  adminRefresh:
    process.env.NEXT_PUBLIC_ADMIN_REFRESH_PATH ?? "/api/admin/auth/refresh/",
  adminLogout:
    process.env.NEXT_PUBLIC_ADMIN_LOGOUT_PATH ?? "/api/admin/auth/logout/",
  adminMe:
    process.env.NEXT_PUBLIC_ADMIN_ME_PATH ?? "/api/admin/auth/me/",
  filaRegistroInativar: (registroId: number) =>
    `${adminFilaRegistrosBase}${registroId}/inativar/`,
  filaRegistroReativar: (registroId: number) =>
    `${adminFilaRegistrosBase}${registroId}/reativar/`,
  filaEspecialidadeDestroy: (especialidadeId: number) =>
    `${adminFilaEspecialidadesBase}${especialidadeId}/`,
  filaPublicacoes:
    process.env.NEXT_PUBLIC_FILA_PUBLICACOES_PATH ??
    "/api/admin/filas/atualizar/",
  adminFilaEspecialidadeCreate:
    process.env.NEXT_PUBLIC_ADMIN_FILA_ESPECIALIDADE_CREATE_PATH ??
    "/api/admin/filas/especialidades/",
  filaRegistros:
    process.env.NEXT_PUBLIC_FILA_REGISTROS_PATH ?? "/api/filas/registros/",
  filaExportarPDF:
    process.env.NEXT_PUBLIC_FILA_EXPORTAR_PATH ?? "/api/filas/registros/exportar/",
  filaEspecialidades:
    process.env.NEXT_PUBLIC_FILA_ESPECIALIDADES_PATH ??
    "/api/filas/especialidades/",
  filaOpcoes:
    process.env.NEXT_PUBLIC_FILA_OPCOES_PATH ?? "/api/filas/opcoes/",
  filaPosicao:
    process.env.NEXT_PUBLIC_FILA_POSICAO_PATH ?? "/api/filas/posicao/",
  filaComprovante: (registroId: number) =>
    `${filaComprovanteBase}${registroId}/comprovante/`,
  pacientes:
    process.env.NEXT_PUBLIC_PACIENTES_PATH ?? "/api/pacientes/",

  sisregStatus:
    process.env.NEXT_PUBLIC_SISREG_STATUS_PATH ?? "/api/admin/sisreg/status/",
  sisregConfiguracao:
    process.env.NEXT_PUBLIC_SISREG_CONFIGURACAO_PATH ??
    "/api/admin/sisreg/configuracao/",
  sisregTestar:
    process.env.NEXT_PUBLIC_SISREG_TESTAR_PATH ??
    "/api/admin/sisreg/configuracao/testar/",
  sisregGrupos:
    process.env.NEXT_PUBLIC_SISREG_GRUPOS_PATH ?? "/api/admin/sisreg/grupos/",
  sisregFila:
    process.env.NEXT_PUBLIC_SISREG_FILA_PATH ?? "/api/admin/sisreg/fila/",
  sisregImportar:
    process.env.NEXT_PUBLIC_SISREG_IMPORTAR_PATH ??
    "/api/admin/sisreg/importar/",

  cidadaoLogin:
    process.env.NEXT_PUBLIC_CIDADAO_LOGIN_PATH ?? "/api/auth/cidadao/login/",
  cidadaoRegister:
    process.env.NEXT_PUBLIC_CIDADAO_REGISTER_PATH ??
    "/api/auth/cidadao/register/",
  cidadaoRefresh:
    process.env.NEXT_PUBLIC_CIDADAO_REFRESH_PATH ??
    "/api/auth/cidadao/refresh/",
  cidadaoLogout:
    process.env.NEXT_PUBLIC_CIDADAO_LOGOUT_PATH ??
    "/api/auth/cidadao/logout/",
  cidadaoMe:
    process.env.NEXT_PUBLIC_CIDADAO_ME_PATH ?? "/api/auth/cidadao/me/",
  cidadaoFilas:
    process.env.NEXT_PUBLIC_CIDADAO_FILAS_PATH ?? "/api/cidadao/filas/",
};
