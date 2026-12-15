export type AdminUser = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
  is_staff: boolean;
  is_superuser: boolean;
  groups: string[];
};

export type CidadaoUser = {
  id: number;
  cpf: string;
  nome_completo: string;
};

export type AuthResponse<TUser> = {
  access: string;
  refresh: string;
  user: TUser;
};

export type Especialidade = {
  id: number;
  nome: string;
  slug: string;
  tipo: string;
  tipo_display: string;
  ativo: boolean;
};

export type FiltroOpcao = {
  value: string | number;
  label: string;
};

export type FilaOpcoes = {
  especialidade_tipos: FiltroOpcao[];
  tipos: FiltroOpcao[];
  situacoes: FiltroOpcao[];
  prioridades: FiltroOpcao[];
};

export type LinhaFilaPublica = {
  posicao: number;
  data_solicitacao: string | null;
  codigo_solicitacao: string | null;
  nome_mascarado: string;
  cns_mascarado: string;
  procedimento: string;
  unidade_solicitante: string;
  prioridade: number | null;
};

export type RegistroFila = LinhaFilaPublica & {
  origem: "PDF" | "SISREG";
  id: number;
  publicacao_id: number;
  competencia: string;
  versao: number;
  publicada_em: string | null;
  especialidade_id: number;
  especialidade_nome: string;
  especialidade_slug: string;
  especialidade_tipo: string;
  especialidade_tipo_display: string;
  ano_nascimento: number | null;
  cpf_mascarado: string;
  sexo: string;
  prioridade_display: string;
  tipo: string;
  tipo_display: string;
  situacao: string;
  situacao_display: string;
};

export interface OperacaoRegistroPayload {
  motivo: string;
}

export interface OperacaoRegistroResposta {
  status: string;
}
export type RegistroFilaComprovante = RegistroFila & {
  sistema: string;
  emitido_em: string;
  orientacao: string;
};

export type AtualizacaoFilaResposta = {
  publicacao_id: number;
  especialidade_id: number;
  competencia: string;
  versao: number;
  status: "RASCUNHO" | "PUBLICADA" | "ARQUIVADA";
  registros_importados: number;
  publicacoes_substituidas: number[];
  importado_em: string;
  publicada_em: string | null;
};

export type SisregStatus = {
  habilitado: boolean;
  ambiente: string | null;
  indice: string | null;
  pode_configurar: boolean;
  pode_publicar: boolean;
};

export type SisregConfiguracao = {
  habilitado: boolean;
  ambiente: string;
  client_id: string;
  indice: string;
  centrais_reguladoras: string[];
  client_secret_configurado: boolean;
  atualizado_em: string | null;
};

export type SisregTesteConexao = {
  total: number;
};

export type SisregGrupo = {
  codigo: string;
  nome: string;
  total: number;
};

export type SisregGrupos = {
  total: number;
  grupos: SisregGrupo[];
};

export type SisregRegistro = {
  codigo_solicitacao: string;
  data_solicitacao: string;
  nome_mascarado: string;
  cns_mascarado: string;
  codigo_grupo_procedimento: string;
  nome_grupo_procedimento: string;
  classificacao_risco: string;
  situacao: string;
  situacao_display: string;
};

export type SisregFila = {
  total: number;
  pagina: number;
  tamanho_pagina: number;
  registros: SisregRegistro[];
};
