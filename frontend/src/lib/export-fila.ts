import { apiFetchPDF } from "./api";
import { apiRoutes } from "./api-routes";
import type { RegistroFila } from "./api-types";
import { formatDateBR } from "./fila";

function escapeCSV(value: string | number): string {
  const text = String(value ?? "");
  if (/[;"\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

export function exportarRegistrosCSV(registros: RegistroFila[]) {
  const cabecalho = [
    "Posição",
    "Especialidade",
    "Categoria",
    "Paciente",
    "Código da Solicitação",
    "Tipo",
    "Prioridade",
    "Situação",
    "Data da Solicitação",
  ];

  const linhas = registros.map((item) =>
    [
      item.posicao,
      item.especialidade_nome,
      item.especialidade_tipo_display,
      item.nome_mascarado,
      item.codigo_solicitacao ?? "",
      item.tipo_display,
      item.prioridade_display,
      item.situacao_display,
      formatDateBR(item.data_solicitacao),
    ]
      .map(escapeCSV)
      .join(";"),
  );

  const conteudo = `\uFEFF${[cabecalho.join(";"), ...linhas].join("\r\n")}`;
  const blob = new Blob([conteudo], { type: "text/csv;charset=utf-8;" });
  download(blob, "csv");
}

export async function exportarRegistrosPDF(query: string) {
  const blob = await apiFetchPDF(apiRoutes.filaExportarPDF + query);
  download(blob, "pdf");
}

function download(blob: Blob, extension: "csv" | "pdf") {
  const url = URL.createObjectURL(blob);

  const dataAtual = new Date().toISOString().slice(0, 10);
  const link = document.createElement("a");
  link.href = url;
  link.download = `fila-de-espera-${dataAtual}.${extension}`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
