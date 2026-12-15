"use client";

import { useState, type FormEvent } from "react";
import { Layers3, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { apiRoutes } from "@/lib/api-routes";
import type { Especialidade } from "@/lib/api-types";

interface NovaEspecialidadeModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (especialidade: Especialidade) => void;
}

export function NovaEspecialidadeModal({
  open,
  onClose,
  onSuccess,
}: NovaEspecialidadeModalProps) {
  const [nome, setNome] = useState("");
  const [tipo, setTipo] = useState<"CONSULTA" | "EXAME">("CONSULTA");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  function resetAndClose() {
    if (submitting) return;
    setNome("");
    setTipo("CONSULTA");
    setError("");
    onClose();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    const nomeNormalizado = nome.trim().replace(/\s+/g, " ");
    if (!nomeNormalizado) {
      setError("Informe o nome da especialidade.");
      return;
    }

    setSubmitting(true);
    try {
      const especialidade = await apiFetch<Especialidade>(
        apiRoutes.adminFilaEspecialidadeCreate,
        {
          method: "POST",
          body: JSON.stringify({ nome: nomeNormalizado, tipo }),
        },
      );
      setNome("");
      setTipo("CONSULTA");
      onSuccess(especialidade);
      onClose();
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Não foi possível cadastrar a especialidade.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  const tipoLabel = tipo === "CONSULTA" ? "Consulta" : "Exame";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="nova-especialidade-title"
        className="w-full max-w-lg overflow-hidden rounded-2xl bg-white shadow-2xl"
      >
        <header className="flex items-start justify-between gap-4 bg-[#002A58] px-6 py-5 text-white">
          <div>
            <h2 id="nova-especialidade-title" className="text-lg font-semibold">
              Cadastrar especialidade
            </h2>
            <p className="mt-1 text-sm text-blue-100">
              Adicione uma especialidade para disponibilizar novas filas.
            </p>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            disabled={submitting}
            aria-label="Fechar cadastro de especialidade"
            className="rounded p-1 text-blue-100 transition-colors hover:bg-white/10 hover:text-white disabled:opacity-50"
          >
            <X className="h-5 w-5" />
          </button>
        </header>

        <form onSubmit={handleSubmit} className="flex flex-col gap-5 p-6">
          <label className="flex flex-col gap-1.5 text-sm font-medium text-[#002A58]">
            Tipo *
            <select
              value={tipo}
              onChange={(event) => {
                setTipo(event.target.value as "CONSULTA" | "EXAME");
                setError("");
              }}
              disabled={submitting}
              required
              className="h-11 rounded-md border border-slate-300 bg-white px-3 text-sm font-normal text-slate-700 outline-none focus:border-[#004080] focus:ring-2 focus:ring-[#004080]/15 disabled:bg-slate-50"
            >
              <option value="CONSULTA">Consulta</option>
              <option value="EXAME">Exame</option>
            </select>
          </label>

          <label className="flex flex-col gap-1.5 text-sm font-medium text-[#002A58]">
            Nome da especialidade *
            <input
              type="text"
              value={nome}
              onChange={(event) => {
                setNome(event.target.value);
                setError("");
              }}
              disabled={submitting}
              required
              maxLength={255}
              autoFocus
              placeholder="Ex.: Nutrição"
              className="h-11 rounded-md border border-slate-300 px-3 text-sm font-normal text-slate-700 outline-none focus:border-[#004080] focus:ring-2 focus:ring-[#004080]/15 disabled:bg-slate-50"
            />
            <span className="text-xs font-normal text-slate-500">
              Será exibida como {tipoLabel} — {nome.trim() || "Nome da especialidade"}.
            </span>
          </label>

          {error && (
            <p
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
            >
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2 border-t pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={resetAndClose}
              disabled={submitting}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              disabled={submitting || !nome.trim()}
              className="gap-2 bg-[#004080] text-white hover:bg-[#002A58]"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Cadastrando...
                </>
              ) : (
                <>
                  <Layers3 className="h-4 w-4" />
                  Cadastrar especialidade
                </>
              )}
            </Button>
          </div>
        </form>
      </section>
    </div>
  );
}
