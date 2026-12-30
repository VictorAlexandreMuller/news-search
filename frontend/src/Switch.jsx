/** Interruptor compacto da barra do topo (liga/desliga; Espaço e Enter pelo teclado). */
export function Switch({ on, onChange, label, title }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      title={title}
      onClick={() => onChange(!on)}
      className="inline-flex cursor-pointer items-center gap-1.5 uppercase tracking-[0.14em] hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
    >
      <span>{label}</span>
      <span
        aria-hidden="true"
        className={"flex h-[14px] w-[26px] shrink-0 border border-ink p-[2px] transition-colors " + (on ? "justify-end bg-ink" : "justify-start bg-paper")}
      >
        <span className={"h-full w-[9px] " + (on ? "bg-paper" : "bg-ink/45")} />
      </span>
    </button>
  );
}
