/* Modal editorial compartilhado (Fusos, Moedas, Calculadora): cabeçalho com linha dupla e, opcionalmente, barra com
   filtro, ajuda e "Restaurar padrão" (só quando há `onQuery`). Esc e clique fora fecham, foco preso no diálogo,
   rolagem da página travada; o foco inicial vai para o primeiro campo. */
import { useEffect, useRef } from "react";

export const fold = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

export function Dialog({ id, kicker, title, onClose, query, onQuery, placeholder, help, onReset, size = "max-w-6xl", children }) {
  const boxRef = useRef(null);

  useEffect(() => {
    boxRef.current?.querySelector("input, select")?.focus();
  }, []);

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const key = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      } else if (ev.key === "Tab" && boxRef.current) {
        const f = boxRef.current.querySelectorAll("button, input, select");
        if (!f.length) return;
        const first = f[0];
        const last = f[f.length - 1];
        if (ev.shiftKey && document.activeElement === first) {
          ev.preventDefault();
          last.focus();
        } else if (!ev.shiftKey && document.activeElement === last) {
          ev.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.body.style.overflow = prev;
      document.removeEventListener("keydown", key);
    };
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-ink/55 p-3 sm:items-center sm:p-6"
      onMouseDown={(ev) => ev.target === ev.currentTarget && onClose()}
    >
      <div
        ref={boxRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        className={"flex max-h-[92vh] w-full flex-col " + size + " border border-ink bg-paper shadow-[6px_6px_0_0_rgba(20,20,20,0.85)]"}
      >
        <div className="flex items-start justify-between gap-4 border-b-[3px] border-double border-ink px-5 pb-3 pt-4 sm:px-6">
          <div>
            <div className="text-[10.5px] font-semibold uppercase tracking-[0.18em] text-ink/55">{kicker}</div>
            <h2 id={id} className="mt-1 font-display text-[26px] font-bold leading-tight sm:text-[28px]">
              {title}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar"
            className="mt-1 border border-ink px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] hover:bg-ink hover:text-paper"
          >
            Fechar ✕
          </button>
        </div>

        {onQuery && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-ink/15 px-5 py-2.5 sm:px-6">
          <input
            type="search"
            value={query}
            onChange={(ev) => onQuery(ev.target.value)}
            placeholder={placeholder}
            aria-label={placeholder}
            className="w-full max-w-xs border border-ink/30 bg-paper px-2.5 py-1.5 text-[12.5px] outline-none focus:border-ink"
          />
          <p className="flex-1 text-[11px] leading-snug text-ink/60">{help}</p>
          <button
            type="button"
            onClick={onReset}
            className="border border-ink/30 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/70 hover:border-ink hover:text-ink"
          >
            Restaurar padrão
          </button>
        </div>
        )}

        <div className="overflow-y-auto px-5 pb-5 sm:px-6">{children}</div>
      </div>
    </div>
  );
}

/** Botão da faixa que abre o modal (sempre visível, mesmo sem nada fixado). */
export function StripButton({ btnRef, open, onOpen, title, icon, label, mobileHint, className = "sm:w-[4.75rem]" }) {
  return (
    <button
      ref={btnRef}
      type="button"
      onClick={onOpen}
      aria-haspopup="dialog"
      aria-expanded={open}
      title={title}
      className={"flex shrink-0 items-center justify-center gap-1.5 border border-ink/30 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/75 hover:border-ink hover:text-ink sm:flex-col sm:gap-1 sm:px-1 " + className}
    >
      {icon}
      <span>{label}</span>
      {mobileHint && <span className="sm:hidden">· {mobileHint}</span>}
    </button>
  );
}

/** Preferências {pins, highlight} em localStorage, com padrão se ausentes/corrompidas. */
export function loadPrefs(key, defaults) {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "null");
    if (v && Array.isArray(v.pins) && Array.isArray(v.highlight)) return v;
  } catch {
    /* preferências corrompidas ⇒ padrão */
  }
  return defaults;
}

export function savePrefs(key, v) {
  try {
    localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* armazenamento indisponível */
  }
}
