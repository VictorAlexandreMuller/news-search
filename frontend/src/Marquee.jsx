/** Tarja jornalística acima do título: desliza sem parar (duas cópias, ciclo sem emenda) e pausa com o mouse ou o
 * foco; com movimento reduzido, conteúdo parado. O leitor de tela recebe o texto uma única vez.
 * `items`: textos ou objetos { key, node, text } (o nó aparece na tarja; o texto vai ao leitor de tela). */
export function Marquee({ items, label = "Tarja: sobre o News Search" }) {
  const list = items.map((t, i) => (typeof t === "string" ? { key: String(i), node: t, text: t } : t));
  const text = list.map((t) => t.text).join(" • ");
  const copy = (k) => (
    <span key={k} className="flex shrink-0 items-center">
      {[0, 1].map((r) =>
        list.map((t) => (
          <span key={`${r}-${t.key}`} className="flex shrink-0 items-center">
            <span className="flex items-center whitespace-nowrap px-5">{t.node}</span>
            <span className="text-gold">•</span>
          </span>
        ))
      )}
    </span>
  );
  return (
    <div className="marquee relative overflow-hidden border-y border-ink py-1.5 text-[10.5px] font-medium uppercase tracking-[0.18em] text-ink/70" tabIndex={0} aria-label={label}>
      <span className="sr-only">{text}</span>
      <div className="marquee-track flex w-max motion-reduce:w-full motion-reduce:justify-center" aria-hidden="true" style={{ "--marquee-duration": `${Math.max(40, text.length * 0.55)}s` }}>
        <span className="contents motion-reduce:hidden">
          {copy("a")}
          {copy("b")}
        </span>
        <span className="hidden flex-wrap justify-center whitespace-normal px-4 text-center motion-reduce:flex">
          {list.map((t) => (
            <span key={t.key} className="flex items-center px-3">{t.node}</span>
          ))}
        </span>
      </div>
    </div>
  );
}
