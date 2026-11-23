"use client";

import { useEffect, useState } from "react";
import { Search, Printer, SlidersHorizontal } from "lucide-react";
import { apiFetch, onlyDigits } from "@/lib/api";
import { apiRoutes } from "@/lib/api-routes";
import type {
  Especialidade,
  FilaOpcoes,
  RegistroFila,
} from "@/lib/api-types";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type AbaAtiva = "individual" | "lista-geral";

type PosicaoResult = {
  encontrado: boolean;
  filas: {
    posicao: number;
    prioridade: number;
    prioridade_display: string;
    situacao: string;
    situacao_display: string;
    especialidade: string;
    tipo_especialidade: string;
    competencia: string;
    nome_mascarado: string;
    data_solicitacao: string;
  }[];
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatDate(value: string) {
  try {
    return new Intl.DateTimeFormat("pt-BR").format(
      new Date(`${value}T00:00:00`),
    );
  } catch {
    return value;
  }
}

function formatCpf(value: string) {
  const d = onlyDigits(value).slice(0, 11);
  return d
    .replace(/(\d{3})(\d)/, "$1.$2")
    .replace(/(\d{3})(\d)/, "$1.$2")
    .replace(/(\d{3})(\d{1,2})$/, "$1-$2");
}

// ---------------------------------------------------------------------------
// Empty state illustration
// ---------------------------------------------------------------------------

function EmptyState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center gap-4 py-16 text-center">
      {/* Simple SVG placeholder matching the design */}
      <svg
        width="120"
        height="100"
        viewBox="0 0 120 100"
        fill="none"
        aria-hidden="true"
      >
        <rect x="30" y="8" width="60" height="10" rx="5" fill="#E2E8F0" />
        <rect x="30" y="24" width="44" height="10" rx="5" fill="#E2E8F0" />
        <rect x="8" y="44" width="60" height="10" rx="5" fill="#E2E8F0" />
        <rect x="8" y="60" width="44" height="10" rx="5" fill="#E2E8F0" />
        <rect x="20" y="8" width="14" height="14" rx="3" fill="#7C3AED" />
        <circle cx="78" cy="72" r="18" fill="#3B82F6" opacity="0.15" />
        <circle cx="78" cy="72" r="12" stroke="#3B82F6" strokeWidth="3" fill="none" />
        <line x1="87" y1="81" x2="96" y2="90" stroke="#3B82F6" strokeWidth="3" strokeLinecap="round" />
        <text x="50" y="100" fontSize="10" fill="#3B82F6" fontWeight="bold">+</text>
      </svg>
      <p className="text-sm text-slate-500 max-w-xs">{message}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Select component
// ---------------------------------------------------------------------------

function FilterSelect({
  label,
  value,
  onChange,
  options,
  placeholder,
  disabled = false,
  className = "",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string | number; label: string }[];
  placeholder?: string;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <label className={`flex flex-col gap-1 min-w-[160px] ${className}`}>
      <span className="text-xs text-slate-500">{label}</span>
      <div className="relative">
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          className="w-full appearance-none rounded border border-slate-300 bg-white px-3 py-2.5 pr-8 text-sm text-slate-800 focus:border-purple-500 focus:outline-none focus:ring-1 focus:ring-purple-500 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400"
        >
          {placeholder && (
            <option value="">{placeholder}</option>
          )}
          {options.map((o) => (
            <option key={String(o.value)} value={String(o.value)}>
              {o.label}
            </option>
          ))}
        </select>
        <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-slate-400">
          ▾
        </span>
      </div>
    </label>
  );
}

// ---------------------------------------------------------------------------
// Hero banner
// ---------------------------------------------------------------------------

function HeroBanner() {
  return (
    <div
      className="relative w-full overflow-hidden"
      style={{ background: "linear-gradient(135deg, #0d4f8c 0%, #1a7ab5 60%, #2fa8d4 100%)" }}
    >
      {/* subtle background pattern */}
      <div className="absolute inset-0 opacity-10 bg-[url('data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iNDAiIGhlaWdodD0iNDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PGNpcmNsZSBjeD0iMjAiIGN5PSIyMCIgcj0iMiIgZmlsbD0id2hpdGUiLz48L3N2Zz4=')]" />
      <div className="relative mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <h1 className="text-2xl font-bold text-white sm:text-3xl">
          Lista Pública de Espera de Pacientes
        </h1>
        <p className="mt-2 text-sm text-blue-100">
          Obtenha online a lista de espera dos cidadãos que aguardam atendimento
          na rede de saúde municipal
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Individual tab
// ---------------------------------------------------------------------------

function AbaIndividual() {
  const [busca, setBusca] = useState("");
  const [resultado, setResultado] = useState<PosicaoResult | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [error, setError] = useState("");

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setError("");

    const trimmed = busca.trim();
    const cpfDigits = onlyDigits(trimmed);
    if (cpfDigits.length !== 11) {
      setError("Informe um CPF válido com 11 dígitos.");
      return;
    }

    setIsSearching(true);
    setHasSearched(false);

    try {
      const data = await apiFetch<PosicaoResult>(
        `${apiRoutes.filaPosicao}`,
        {
          method: "POST",
          cache: "no-store",
          body: JSON.stringify({ cpf: cpfDigits }),
        },
      );
      setResultado(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Não foi possível realizar a consulta.",
      );
      setResultado(null);
    } finally {
      setIsSearching(false);
      setHasSearched(true);
    }
  }

  return (
    <div>
      {/* Filters */}
      <form
        onSubmit={handleSearch}
        className="flex flex-wrap items-end gap-3 px-6 py-5 border-b border-slate-100"
      >
        {/* O endpoint público consulta exclusivamente pelo CPF. */}
        <div className="flex flex-col gap-1 flex-1 min-w-[220px]">
          <label htmlFor="consulta-cpf" className="text-xs text-slate-500">
            CPF
          </label>
          <input
            id="consulta-cpf"
            type="text"
            value={busca}
            onChange={(e) => setBusca(formatCpf(e.target.value))}
            placeholder="000.000.000-00"
            inputMode="numeric"
            autoComplete="off"
            maxLength={14}
            className="rounded border border-slate-300 px-3 py-2.5 text-sm text-slate-800 placeholder-slate-400 focus:border-purple-500 focus:outline-none focus:ring-1 focus:ring-purple-500"
          />
        </div>
        {/* Action buttons */}
        <div className="flex gap-2">
          <button
            type="submit"
            disabled={isSearching}
            className="inline-flex items-center gap-2 rounded bg-purple-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-purple-700 disabled:opacity-60 transition-colors"
          >
            <Search className="h-4 w-4" />
            {isSearching ? "Pesquisando..." : "Pesquisar"}
          </button>
          <button
            type="button"
            title="Imprimir"
            onClick={() => window.print()}
            className="inline-flex items-center justify-center rounded border border-slate-300 p-2.5 text-slate-600 hover:bg-slate-50 transition-colors"
          >
            <Printer className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Limpar filtros"
            onClick={() => { setBusca(""); setResultado(null); setHasSearched(false); setError(""); }}
            className="inline-flex items-center justify-center rounded border border-slate-300 p-2.5 text-slate-600 hover:bg-slate-50 transition-colors"
          >
            <SlidersHorizontal className="h-4 w-4" />
          </button>
        </div>
      </form>

      {/* Error */}
      {error && (
        <div className="mx-6 mt-4 rounded bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Results */}
      <div className="px-6 py-4">
        {!hasSearched && !error && (
          <EmptyState message='Preencha as informações solicitadas e clique em "Pesquisar" para visualizá-las.' />
        )}

        {hasSearched && resultado && (
          resultado.encontrado && resultado.filas.length > 0 ? (
            <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                      <th className="py-3 pr-4 font-medium">Paciente</th>
                      <th className="py-3 pr-4 font-medium">Especialidade</th>
                      <th className="py-3 pr-4 font-medium">Tipo</th>
                      <th className="py-3 pr-4 font-medium">Situação</th>
                      <th className="py-3 pr-4 font-medium">Posição</th>
                      <th className="py-3 pr-4 font-medium">Competência</th>
                      <th className="py-3 font-medium">Solicitação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {resultado.filas.map((fila, i) => (
                      <tr
                        key={i}
                        className="border-b border-slate-100 hover:bg-slate-50 transition-colors"
                      >
                        <td className="py-3 pr-4 font-medium text-slate-800">
                          {fila.nome_mascarado}
                        </td>
                        <td className="py-3 pr-4 text-slate-700">
                          {fila.especialidade}
                        </td>
                        <td className="py-3 pr-4 text-slate-600">
                          {fila.tipo_especialidade}
                        </td>
                        <td className="py-3 pr-4">
                          <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
                            {fila.situacao_display}
                          </span>
                        </td>
                        <td className="py-3 pr-4 font-semibold text-purple-700">
                          #{fila.posicao}
                        </td>
                        <td className="py-3 pr-4 text-slate-600">
                          {fila.competencia}
                        </td>
                        <td className="py-3 text-slate-600">
                          {formatDate(fila.data_solicitacao)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
            </div>
          ) : (
            <EmptyState message="Nenhum registro encontrado para as informações informadas." />
          )
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Lista Geral tab
// ---------------------------------------------------------------------------

function AbaListaGeral({
  opcoes,
  especialidades,
  loadingEspecialidades,
  especialidadesError,
}: {
  opcoes: FilaOpcoes | null;
  especialidades: Especialidade[];
  loadingEspecialidades: boolean;
  especialidadesError: string;
}) {
  const [especialidade, setEspecialidade] = useState("");
  const [tipo, setTipo] = useState("");
  const [situacao, setSituacao] = useState("");
  const [prioridade, setPrioridade] = useState("");
  const [registros, setRegistros] = useState<RegistroFila[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!especialidade) {
      setRegistros([]);
      setError("");
      setHasSearched(false);
      setIsSearching(false);
      return;
    }

    let active = true;
    const params = new URLSearchParams({ especialidade });
    if (tipo) params.set("tipo", tipo);
    if (situacao) params.set("situacao", situacao);
    if (prioridade) params.set("prioridade", prioridade);

    setError("");
    setRegistros([]);
    setIsSearching(true);
    setHasSearched(false);

    apiFetch<RegistroFila[]>(
      `${apiRoutes.filaRegistros}?${params.toString()}`,
      { cache: "no-store" },
    )
      .then((data) => {
        if (!active) return;
        setRegistros(data);
        setHasSearched(true);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error ? err.message : "Não foi possível carregar a lista.",
        );
        setRegistros([]);
      })
      .finally(() => {
        if (active) setIsSearching(false);
      });

    return () => {
      active = false;
    };
  }, [especialidade, tipo, situacao, prioridade]);

  const tiposOpcoes = opcoes?.tipos ?? [];
  const situacoesOpcoes = opcoes?.situacoes ?? [];
  const prioridadesOpcoes = opcoes?.prioridades ?? [];

  return (
    <div>
      {/* Filters */}
      <div className="flex flex-wrap items-end gap-3 px-6 py-5 border-b border-slate-100">
        <FilterSelect
          label="Especialidade"
          value={especialidade}
          onChange={setEspecialidade}
          options={especialidades.map((item) => ({
            value: item.id,
            label: `${item.nome} — ${item.tipo_display}`,
          }))}
          placeholder={loadingEspecialidades ? "Carregando especialidades..." : "Selecione uma especialidade"}
          disabled={loadingEspecialidades || especialidades.length === 0}
          className="w-full"
        />

        <FilterSelect
          label="Tipo"
          value={tipo}
          onChange={setTipo}
          options={tiposOpcoes}
          placeholder="Todos"
        />
        <FilterSelect
          label="Situação"
          value={situacao}
          onChange={setSituacao}
          options={situacoesOpcoes}
          placeholder="Todas"
        />
        <FilterSelect
          label="Prioridade"
          value={prioridade}
          onChange={setPrioridade}
          options={prioridadesOpcoes}
          placeholder="Todas as prioridades"
        />

        <div className="flex gap-2">
          <button
            type="button"
            title="Imprimir"
            onClick={() => window.print()}
            className="inline-flex items-center justify-center rounded border border-slate-300 p-2.5 text-slate-600 hover:bg-slate-50 transition-colors"
          >
            <Printer className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Limpar filtros"
            onClick={() => {
              setEspecialidade("");
              setTipo("");
              setSituacao("");
              setPrioridade("");
              setRegistros([]);
              setHasSearched(false);
              setError("");
            }}
            className="inline-flex items-center justify-center rounded border border-slate-300 p-2.5 text-slate-600 hover:bg-slate-50 transition-colors"
          >
            <SlidersHorizontal className="h-4 w-4" />
          </button>
        </div>
      </div>

      {especialidadesError && (
        <div className="mx-6 mt-4 rounded border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
          {especialidadesError}
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="mx-6 mt-4 rounded bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Results */}
      <div className="px-6 py-4">
        {isSearching && (
          <p className="py-10 text-center text-sm text-slate-500">
            Carregando a fila de espera mais recente...
          </p>
        )}

        {!especialidade && !isSearching && !error && (
          <EmptyState message="Selecione uma especialidade para visualizar a fila de espera mais recente." />
        )}

        {especialidade && hasSearched && registros.length === 0 && !error && (
          <EmptyState message="Não há registros publicados para esta especialidade no momento." />
        )}

        {hasSearched && registros.length > 0 && (
          <div className="overflow-x-auto">
            <div className="mb-3 text-xs text-slate-500">
              {registros.length} registro{registros.length !== 1 ? "s" : ""} encontrado{registros.length !== 1 ? "s" : ""}
            </div>
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
                  <th className="py-3 pr-4 font-medium">Posição</th>
                  <th className="py-3 pr-4 font-medium">Nome</th>
                  <th className="py-3 pr-4 font-medium">Especialidade</th>
                  <th className="py-3 pr-4 font-medium">Tipo</th>
                  <th className="py-3 pr-4 font-medium">Situação</th>
                  <th className="py-3 pr-4 font-medium">Prioridade</th>
                  <th className="py-3 pr-4 font-medium">Código</th>
                  <th className="py-3 font-medium">Solicitação</th>
                </tr>
              </thead>
              <tbody>
                {registros.map((reg) => (
                  <tr
                    key={reg.id}
                    className="border-b border-slate-100 hover:bg-slate-50 transition-colors"
                  >
                    <td className="py-3 pr-4 font-semibold text-purple-700">
                      #{reg.posicao}
                    </td>
                    <td className="py-3 pr-4 font-medium text-slate-800">
                      {reg.nome_mascarado}
                    </td>
                    <td className="py-3 pr-4 text-slate-700">
                      {reg.especialidade_nome}
                    </td>
                    <td className="py-3 pr-4 text-slate-600 text-xs">
                      {reg.especialidade_tipo_display}
                    </td>
                    <td className="py-3 pr-4">
                      <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
                        {reg.situacao_display}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-slate-600 text-xs">
                      {reg.prioridade_display}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-600">
                      {reg.codigo_solicitacao}
                    </td>
                    <td className="py-3 text-slate-600">
                      {formatDate(reg.data_solicitacao)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function FilaPublicaPage() {
  const [aba, setAba] = useState<AbaAtiva>("individual");
  const [opcoes, setOpcoes] = useState<FilaOpcoes | null>(null);
  const [especialidades, setEspecialidades] = useState<Especialidade[]>([]);
  const [loadingEspecialidades, setLoadingEspecialidades] = useState(true);
  const [especialidadesError, setEspecialidadesError] = useState("");

  useEffect(() => {
    let active = true;

    apiFetch<FilaOpcoes>(apiRoutes.filaOpcoes, { cache: "no-store" })
      .then((data) => {
        if (active) setOpcoes(data);
      })
      .catch(() => {
        if (active) setOpcoes(null);
      });

    apiFetch<Especialidade[]>(apiRoutes.filaEspecialidades, {
      cache: "no-store",
    })
      .then((data) => {
        if (active) setEspecialidades(data);
      })
      .catch((requestError) => {
        if (active) {
          setEspecialidadesError(
            requestError instanceof Error
              ? requestError.message
              : "Não foi possível carregar as especialidades.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingEspecialidades(false);
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="min-h-screen bg-white">
      <HeroBanner />

      <div className="mx-auto max-w-7xl px-0 sm:px-0">
        {/* Tab bar */}
        <div className="flex border-b border-slate-200 px-6">
          <button
            type="button"
            onClick={() => setAba("individual")}
            className={`relative px-4 py-3 text-sm font-medium transition-colors ${
              aba === "individual"
                ? "text-green-600"
                : "text-slate-500 hover:text-slate-700"
            }`}
          >
            Individual
            {aba === "individual" && (
              <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-green-500 rounded-t" />
            )}
          </button>
          <button
            type="button"
            onClick={() => setAba("lista-geral")}
            className={`relative px-4 py-3 text-sm font-medium transition-colors ${
              aba === "lista-geral"
                ? "text-green-600"
                : "text-slate-500 hover:text-slate-700"
            }`}
          >
            Lista Geral
            {aba === "lista-geral" && (
              <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-green-500 rounded-t" />
            )}
          </button>
        </div>

        {/* Tab content */}
        {aba === "individual" ? (
          <AbaIndividual />
        ) : (
          <AbaListaGeral
            opcoes={opcoes}
            especialidades={especialidades}
            loadingEspecialidades={loadingEspecialidades}
            especialidadesError={especialidadesError}
          />
        )}
      </div>
    </div>
  );
}

