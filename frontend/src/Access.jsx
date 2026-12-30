// Indicador de acesso de cada notícia (classificado no servidor por metadados públicos da matéria; ver
// backend/app/engine/access.py) e legenda em popover. Ícones em traço reto, cores discretas.
import { useEffect, useRef, useState } from "react";
import { ACCESS_ORDER } from "./filters.js";

export const ACCESS = {
  gratuita: { label: "Gratuita", tone: "text-up", text: "Leitura livre, sem cadastro nem assinatura." },
  cadastro: { label: "Cadastro gratuito", tone: "text-ink/50", text: "Exige criar conta gratuita (login) para ler." },
  limitado: { label: "Acesso limitado", tone: "text-warn", text: "Parcial ou com cota de matérias gratuitas; depois, assinatura." },
  assinatura: { label: "Assinatura paga", tone: "text-down", text: "Conteúdo exclusivo para assinantes." },
  indeterminado: { label: "Indeterminado", tone: "text-ink/45", text: "Sem evidência pública suficiente para classificar." },
};

const S = { fill: "none", stroke: "currentColor", strokeWidth: 1.5, strokeLinecap: "square", strokeLinejoin: "miter" };

function Glyph({ k }) {
  return (
    <svg viewBox="0 0 16 16" className="h-[15px] w-[15px]" aria-hidden="true">
      {k === "gratuita" && (
        <>
          <rect x="3" y="7.5" width="10" height="6.5" {...S} />
          <path d="M5.5 7.5V4.8a2.6 2.6 0 0 1 5.1-.8" {...S} />
        </>
      )}
      {k === "limitado" && (
        <>
          <rect x="3" y="7.5" width="10" height="6.5" {...S} />
          <rect x="3" y="10.8" width="10" height="3.2" fill="currentColor" />
          <path d="M5.5 7.5V4.6a2.5 2.5 0 0 1 5 0v.9" {...S} />
        </>
      )}
      {k === "assinatura" && (
        <>
          <rect x="3" y="7.5" width="10" height="6.5" fill="currentColor" stroke="currentColor" strokeWidth="1.5" />
          <path d="M5.5 7.5V5a2.5 2.5 0 0 1 5 0v2.5" {...S} />
        </>
      )}
      {k === "cadastro" && (
        <>
          <circle cx="8" cy="5" r="2.6" {...S} />
          <path d="M2.8 14.2c.4-2.9 2.6-4.5 5.2-4.5s4.8 1.6 5.2 4.5" {...S} />
        </>
      )}
      {k === "indeterminado" && (
        <>
          <rect x="1.8" y="1.8" width="12.4" height="12.4" {...S} strokeWidth="1.2" />
          <path d="M6 6.1a2 2 0 1 1 2.9 1.8c-.6.3-.9.7-.9 1.3v.6" {...S} strokeWidth="1.4" />
          <rect x="7.3" y="11" width="1.4" height="1.4" fill="currentColor" />
        </>
      )}
    </svg>
  );
}

export function accessTitle(it) {
  const k = it.access || "indeterminado";
  const m = ACCESS[k];
  const basis = it.access_basis === "matéria" ? "verificado na própria matéria" : "padrão do veículo";
  const alt = it.free_alt ? `\nAlternativa gratuita do mesmo acontecimento: ${it.free_alt.source}.` : "";
  return `${m.label}: ${m.text}\n(${basis}${it.access_evidence ? ` · ${it.access_evidence}` : ""})${alt}`;
}

/** Indicador da linha (tooltip explicativo nativo; focável pelo teclado). */
export function AccessIcon({ it }) {
  const k = it.access || "indeterminado";
  return (
    <span
      role="img"
      tabIndex={0}
      data-access={k}
      aria-label={ACCESS[k].label}
      title={accessTitle(it)}
      className={"inline-flex cursor-help items-center outline-offset-2 focus-visible:outline focus-visible:outline-1 " + ACCESS[k].tone}
    >
      <Glyph k={k} />
    </span>
  );
}

export function AccessBadge({ k }) {
  return (
    <span className={"inline-flex items-center " + ACCESS[k].tone}>
      <Glyph k={k} />
    </span>
  );
}

/** "i" ao lado do título "Acesso": legenda completa em popover (passar o mouse ou tocar/clicar). */
export function AccessLegend({ align = "right" }) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const out = (e) => {
      if (ref.current && !ref.current.contains(e.target)) {
        setOpen(false);
        setPinned(false);
      }
    };
    const esc = (e) => {
      if (e.key === "Escape") {
        setOpen(false);
        setPinned(false);
      }
    };
    document.addEventListener("pointerdown", out);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", out);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <span
      ref={ref}
      className="relative inline-flex align-middle"
      onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && !pinned && setOpen(false)}
    >
      <button
        type="button"
        data-testid="access-legend-btn"
        aria-label="Legenda dos indicadores de acesso"
        aria-expanded={open}
        onClick={() => {
          setPinned(!pinned || !open);
          setOpen(!(pinned && open));
        }}
        className="inline-flex h-[15px] w-[15px] items-center justify-center border border-ink/45 font-sans text-[10px] font-bold normal-case leading-none tracking-normal text-ink/70 hover:border-ink hover:text-ink"
      >
        i
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Indicadores de acesso"
          data-testid="access-legend"
          className={
            "absolute top-full z-40 mt-2 w-[19rem] max-w-[calc(100vw-2rem)] border border-ink bg-paper p-3 text-left font-sans normal-case tracking-normal shadow-[4px_4px_0_var(--ns-shade-soft)] " +
            (align === "right" ? "right-0" : "left-0")
          }
        >
          <div className="mb-2 border-b border-ink pb-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-ink">
            Indicadores de acesso
          </div>
          <ul className="space-y-2">
            {ACCESS_ORDER.map((k) => (
              <li key={k} className="flex items-start gap-2.5">
                <span className="mt-px">
                  <AccessBadge k={k} />
                </span>
                <span className="min-w-0 text-[12px] leading-snug text-ink/75">
                  <span className="font-semibold text-ink">{ACCESS[k].label}.</span> {ACCESS[k].text}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2.5 border-t border-ink/20 pt-2 text-[10.5px] leading-snug text-ink/55">
            Classificação por metadados públicos da própria matéria (Schema.org <i>isAccessibleForFree</i>, <i>content_tier</i>);
            sem evidência, vale o padrão do veículo. Bloqueio a robôs (HTTP 403, CAPTCHA) não é tratado como paywall.
          </p>
        </div>
      )}
    </span>
  );
}
