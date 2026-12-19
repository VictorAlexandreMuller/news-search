/* Faixa de câmbio (abaixo dos relógios) + modal "Moedas" com todas as moedas de /api/fx.
   Mesmo funcionamento dos relógios: caixa marcada no modal = quadrado na faixa (um por moeda, sem agrupar, na ordem
   em que foram marcadas); "Destaque" = borda dourada por moeda; preferências em localStorage; botão sempre visível.
   Valores: 1 unidade em reais, fontes oficiais (BCRA, BNA, BCB); sem valor ⇒ "indisponível", nunca estimado.
   "Calculadora" (lado oposto da faixa): conversão entre quaisquer duas moedas (inclusive o real) pela cotação cruzada
   em reais: valor × (reais por unidade da origem) ÷ (reais por unidade do destino). */
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Dialog, IconButton, Tick, fold, loadPrefs, savePrefs } from "./Dialog.jsx";
import { Flag } from "./flags.jsx";
import { Marquee } from "./Marquee.jsx";

const STORE = "ns.fx.v1";
const CALC_STORE = "ns.fxcalc.v1";
const BRL = { code: "BRL", name: "Real brasileiro", flag: "br", value: 1, region: "" };
const DEFAULTS = { pins: ["USD", "EUR", "GBP", "AOA"], highlight: [] };
const FX_REFRESH_MS = 30 * 60 * 1000;

const fmtDay = (iso) => (iso ? iso.split("-").reverse().slice(0, 2).join("/") : "");
const fmtStamp = (iso) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

/** Precisão dinâmica: ≥ 4 algarismos significativos (PYG, KRW, COP… nunca aparecem como R$ 0,00). */
function fmtRate(v) {
  const digits = v >= 1 ? 4 : Math.min(8, Math.max(4, Math.ceil(-Math.log10(v)) + 3));
  return v.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function useFx() {
  const [fx, setFx] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let t;
    const load = () =>
      fetch("/api/fx")
        .then((r) => (r.ok ? r.json() : Promise.reject()))
        .then((d) => {
          setFx(d);
          setFailed(false);
        })
        .catch(() => setFailed(true))
        .finally(() => (t = setTimeout(load, FX_REFRESH_MS)));
    load();
    return () => clearTimeout(t);
  }, []);
  return { fx, failed };
}

function fxTitle(it, fx) {
  if (it.value == null) return `${it.name} (${it.code}) — cotação indisponível nas fontes oficiais consultadas`;
  return `${it.name}: 1 ${it.code} = R$ ${fmtRate(it.value)} — cotação de ${fmtDay(it.date)} (${fx.sources[it.source]?.name || it.source})${
    it.prev_date ? `; variação contra ${fmtDay(it.prev_date)}` : "; variação disponível após o próximo dia de coleta"
  }${it.stale ? "; DESATUALIZADA (fonte sem publicação recente)" : ""}`;
}

function FxChange({ it }) {
  const up = it.change_pct != null && it.change_pct > 0.0005;
  const down = it.change_pct != null && it.change_pct < -0.0005;
  return (
    <span className={"whitespace-nowrap text-[10.5px] font-medium tabular-nums " + (up ? "text-up" : down ? "text-down" : "text-ink/40")}>
      {it.change_pct == null
        ? "—"
        : `${up ? "▲" : down ? "▼" : "■"} ${Math.abs(it.change_pct).toLocaleString("pt-BR", { maximumFractionDigits: 2, minimumFractionDigits: 2 })}%`}
    </span>
  );
}

function Rate({ it, className = "" }) {
  if (it.value == null) return <span className={"italic text-ink/40 " + className}>indisponível</span>;
  return <span className={"whitespace-nowrap font-semibold tabular-nums " + (it.stale ? "text-ink/50 " : "") + className}>R$ {fmtRate(it.value)}</span>;
}

const REFRESH_TEXT = `a cada ${FX_REFRESH_MS / 60000} minutos`;

/** Procedência em uma linha curta; fontes (com link para o site oficial), datas e detalhes no balão do "i".
    Avisos (fonte fora do ar, sem cotação, desatualizada) continuam visíveis na linha: nunca ficam escondidos. */
function FxNote({ fx, className = "" }) {
  const items = (fx?.items || []).filter((i) => i.value != null);
  if (!items.length) return null;
  const down = Object.keys(fx.errors || {}).map((k) => fx.sources[k]?.name.split(" · ")[0] || k);
  const missing = fx.items.filter((i) => i.value == null).length;
  const stale = fx.items.filter((i) => i.stale).length;
  const warn = [
    fx.stale && "fontes indisponíveis agora: última cotação obtida",
    down.length && `fonte indisponível agora: ${down.join(", ")}`,
    missing && `${missing} sem cotação`,
    stale && `${stale} desatualizada${stale > 1 ? "s" : ""}`,
  ].filter(Boolean);
  return (
    <div className={"flex flex-wrap items-center gap-x-1.5 text-[10px] leading-snug tracking-wide text-ink/45 " + className}>
      <span>Cotações Oficiais cruzadas com o Real Brasileiro. Atualizado automaticamente {REFRESH_TEXT}.</span>
      <FxSources fx={fx} items={items} />
      {warn.length > 0 && <span className="text-down">{warn.join(" · ")}</span>}
    </div>
  );
}

/** Balão das fontes: abre ao passar o mouse ou ao clicar/tocar; Esc ou clique fora fecha. */
function FxSources({ fx, items }) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [right, setRight] = useState(false); // abre para a esquerda se não couber à direita do "i"
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const r = ref.current?.getBoundingClientRect();
    setRight(!!r && r.left + 336 > document.documentElement.clientWidth - 16);
    const close = () => {
      setOpen(false);
      setPinned(false);
    };
    const out = (e) => ref.current && !ref.current.contains(e.target) && close();
    // captura: o Esc fecha só o balão, não o modal "Moedas" em que ele pode estar
    const esc = (e) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        close();
      }
    };
    document.addEventListener("pointerdown", out);
    document.addEventListener("keydown", esc, true);
    return () => {
      document.removeEventListener("pointerdown", out);
      document.removeEventListener("keydown", esc, true);
    };
  }, [open]);

  const bySource = [...new Set(items.map((i) => i.source))].map((s) => {
    const [name, ...desc] = (fx.sources[s]?.name || s).split(" · ");
    const list = items.filter((i) => i.source === s);
    return { s, name, desc: desc.join(" · "), url: fx.sources[s]?.url, codes: list.map((i) => i.code), dates: [...new Set(list.map((i) => i.date))].sort() };
  });

  return (
    <span
      ref={ref}
      className="relative inline-flex align-middle"
      onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && !pinned && setOpen(false)}
    >
      <button
        type="button"
        aria-label="Fontes das cotações"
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
          aria-label="Fontes das cotações"
          className={"absolute top-full z-40 mt-2 w-[21rem] " + (right ? "right-0" : "left-0") + " max-w-[calc(100vw-2rem)] border border-ink bg-paper p-3 text-left font-sans normal-case tracking-normal shadow-[4px_4px_0_rgb(20_20_20/0.12)]"}
        >
          <div className="mb-2 border-b border-ink pb-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-ink">
            Fontes das cotações
          </div>
          <ul className="space-y-2">
            {bySource.map((b) => (
              <li key={b.s} className="text-[12px] leading-snug text-ink/75">
                {b.url ? (
                  <a
                    href={b.url}
                    target="_blank"
                    rel="noopener noreferrer nofollow"
                    className="font-semibold text-ink underline decoration-ink/30 underline-offset-2 hover:decoration-ink"
                  >
                    {b.name} ↗
                  </a>
                ) : (
                  <span className="font-semibold text-ink">{b.name}</span>
                )}
                {b.desc && <span> · {b.desc}</span>}
                <div className="mt-0.5 text-[10.5px] text-ink/55">
                  {b.codes.length} moeda{b.codes.length > 1 ? "s" : ""}: {b.codes.join(", ")} · referência {b.dates.map(fmtDay).join(", ")}
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-2.5 border-t border-ink/20 pt-2 text-[10.5px] leading-snug text-ink/55">
            Valor de 1 unidade em reais; moedas de outras fontes são cruzadas com o real. Última atualização em{" "}
            {fmtStamp(fx.fetched_at)}.
          </p>
        </div>
      )}
    </span>
  );
}

const CoinIcon = () => (
  <svg viewBox="0 0 16 16" className="h-4 w-4" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.3">
    <ellipse cx="6.5" cy="5" rx="4.5" ry="2" />
    <path d="M2 5v3c0 1.1 2 2 4.5 2S11 9.1 11 8V5" />
    <path d="M5 11.2c.5.5 1.9.8 3.5.8 2.5 0 4.5-.9 4.5-2V7c0-.8-1-1.4-2.4-1.8" />
  </svg>
);

const CalcIcon = () => (
  <svg viewBox="0 0 16 16" className="h-4 w-4" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.3">
    <rect x="3" y="1.5" width="10" height="13" />
    <rect x="5" y="3.5" width="6" height="2.5" />
    <path d="M5.5 8.5h1M9.5 8.5h1M5.5 10.5h1M9.5 10.5h1M5.5 12.5h1M9.5 12.5h1" />
  </svg>
);

export function Currencies() {
  const { fx, failed } = useFx();
  const [prefs, setPrefs] = useState(() => loadPrefs(STORE, DEFAULTS));
  const [open, setOpen] = useState(false);
  const [calc, setCalc] = useState(false);
  const btnRef = useRef(null);
  const calcRef = useRef(null);
  useEffect(() => savePrefs(STORE, prefs), [prefs]);

  const items = fx?.items || [];
  const highlight = useMemo(() => new Set(prefs.highlight), [prefs.highlight]);
  // Um quadrado por moeda, na ordem em que foram marcadas (moeda nova entra no fim).
  const strip = prefs.pins.map((c) => items.find((i) => i.code === c)).filter(Boolean);
  const anyValue = items.some((i) => i.value != null);

  const togglePin = useCallback(
    (code) => setPrefs((p) => ({ ...p, pins: p.pins.includes(code) ? p.pins.filter((c) => c !== code) : [...p.pins, code] })),
    [],
  );
  const toggleHighlight = useCallback(
    (code) =>
      setPrefs((p) => ({ ...p, highlight: p.highlight.includes(code) ? p.highlight.filter((c) => c !== code) : [...p.highlight, code] })),
    [],
  );
  const close = useCallback(() => {
    setOpen(false);
    btnRef.current?.focus();
  }, []);
  const closeCalc = useCallback(() => {
    setCalc(false);
    calcRef.current?.focus();
  }, []);

  let body;
  if (!anyValue)
    body = failed || fx ? "Cotações indisponíveis no momento (fontes oficiais não responderam)" : "Carregando cotações oficiais…";
  else if (!strip.length) body = "Nenhuma moeda fixada na faixa · escolha as moedas em “Moedas”";

  return (
    <div role="group" aria-label="Câmbio em reais">
      {/* faixa de moedas e, na borda direita, os dois botões só com ícone, empilhados: Moedas em cima, Calculadora embaixo */}
      <div className="flex gap-1.5">
        {body ? (
          <p className="flex min-w-0 flex-1 items-center text-[10.5px] uppercase tracking-[0.12em] text-ink/45">{body}</p>
        ) : (
          <div className="grid min-w-0 flex-1 auto-rows-fr grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-1.5">
            {strip.map((it) => (
              <FxBox key={it.code} it={it} fx={fx} hl={highlight.has(it.code)} />
            ))}
          </div>
        )}
        <div className="flex shrink-0 flex-col gap-1.5">
          <IconButton
            btnRef={btnRef}
            open={open}
            onOpen={() => setOpen(true)}
            label="Moedas"
            tip="Moedas: ver o câmbio de todas as moedas em reais, escolher as que aparecem aqui e o destaque"
            icon={<CoinIcon />}
          />
          <IconButton
            btnRef={calcRef}
            open={calc}
            onOpen={() => setCalc(true)}
            label="Calculadora"
            tip="Calculadora: converter um valor de uma moeda para outra pelas cotações oficiais"
            icon={<CalcIcon />}
          />
        </div>
      </div>
      {anyValue && strip.length > 0 && <FxNote fx={fx} className="mt-1.5" />}
      {open && (
        <CurrencyModal
          fx={fx}
          failed={failed}
          pins={prefs.pins}
          highlight={highlight}
          onPin={togglePin}
          onHighlight={toggleHighlight}
          onReset={() => setPrefs(DEFAULTS)}
          onClose={close}
        />
      )}
      {calc && <Calculator fx={fx} failed={failed} onClose={closeCalc} />}
    </div>
  );
}

/** Versão de uma linha (tela de resultados): moedas fixadas, valor em reais e variação. */
export function FxTicker() {
  const { fx } = useFx();
  const prefs = useMemo(() => loadPrefs(STORE, DEFAULTS), []);
  const items = fx?.items || [];
  const strip = prefs.pins.map((c) => items.find((i) => i.code === c)).filter((i) => i && i.value != null);
  if (!strip.length) return null;
  return (
    <Tick label="Câmbio">
      <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-0.5">
        {strip.map((it) => (
          <span key={it.code} className="inline-flex items-center gap-1" title={fxTitle(it, fx)}>
            <Flag cc={it.flag} />
            <span className={"text-[10px] font-semibold tracking-wide " + (prefs.highlight.includes(it.code) ? "text-gold" : "text-ink/55")}>{it.code}</span>
            <Rate it={it} />
            <FxChange it={it} />
          </span>
        ))}
      </span>
    </Tick>
  );
}

/** Layout "Tempo em destaque": as moedas da faixa (mesmas preferências do modal "Moedas") correndo na tarja do topo. */
export function FxMarquee() {
  const { fx, failed } = useFx();
  const prefs = useMemo(() => loadPrefs(STORE, DEFAULTS), []);
  const items = fx?.items || [];
  const strip = prefs.pins.map((c) => items.find((i) => i.code === c)).filter(Boolean);
  if (!strip.length)
    return <Marquee label="Tarja: cotações monetárias" items={[failed ? "Cotações indisponíveis no momento" : "Carregando cotações…"]} />;
  return (
    <Marquee
      label="Tarja: cotações monetárias (1 unidade em reais)"
      items={strip.map((it) => ({
        key: it.code,
        text: it.value == null ? `${it.name}: indisponível` : `${it.name}: R$ ${fmtRate(it.value)}`,
        node: (
          <span className="inline-flex items-center gap-1.5 normal-case tracking-normal" data-fx-tick={it.code} title={fxTitle(it, fx)}>
            <Flag cc={it.flag} />
            <span className={"text-[10px] font-semibold uppercase tracking-wide " + (prefs.highlight.includes(it.code) ? "text-gold" : "text-ink/55")}>{it.code}</span>
            <Rate it={it} className="text-[11px] text-ink" />
            {it.value != null && <FxChange it={it} />}
          </span>
        ),
      }))}
    />
  );
}

function FxBox({ it, fx, hl }) {
  return (
    <div
      data-fx={it.code}
      className={"min-w-0 px-2.5 py-1.5 " + (hl ? "bg-gold/5 inset-ring-2 inset-ring-gold" : "inset-ring-1 inset-ring-ink/15")}
      title={fxTitle(it, fx)}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-1.5 whitespace-nowrap">
        <span className={"inline-flex items-center gap-1 text-[9.5px] font-semibold tracking-wide " + (hl ? "text-gold" : "text-ink/50")}>
          <Flag cc={it.flag} />
          {it.code}/BRL
        </span>
        {it.value != null && <FxChange it={it} />}
      </div>
      <Rate it={it} className="block text-[13px]" />
      <div className="break-words text-[9.5px] uppercase tracking-[0.08em] text-ink/70">
        {it.name}
        {it.stale && <span className="ml-1 font-medium tracking-[0.1em] text-down">· desatualizada</span>}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- modal */

function CurrencyModal({ fx, failed, pins, highlight, onPin, onHighlight, onReset, onClose }) {
  const [q, setQ] = useState("");
  const items = fx?.items || [];
  const fq = fold(q.trim());
  const match = (i) => !fq || fold(`${i.name} ${i.code} ${i.region}`).includes(fq);
  const regions = (fx?.regions || [])
    .map((r) => ({ r, list: items.filter((i) => i.region === r && match(i)) }))
    .filter((g) => g.list.length);
  const pinSet = useMemo(() => new Set(pins), [pins]);
  const pinned = items.filter((i) => pinSet.has(i.code)).length;

  return (
    <Dialog
      id="fx-title"
      kicker={`Câmbio em reais · ${items.length} moedas · fontes oficiais`}
      title="Moedas do mundo"
      onClose={onClose}
      query={q}
      onQuery={setQ}
      placeholder="Filtrar moeda ou código…"
      onReset={onReset}
      help={
        <>
          <span className="font-semibold text-ink/80">Caixa marcada</span> fixa a moeda na faixa de câmbio ·{" "}
          <span className="font-semibold text-ink/80">Destaque</span> aplica a borda dourada à moeda.
          <span className="ml-1 whitespace-nowrap">{pinned} fixada{pinned === 1 ? "" : "s"}.</span>
        </>
      }
    >
      {!items.length && (
        <p className="py-8 text-center text-[12.5px] text-ink/55">
          {failed ? "Cotações indisponíveis no momento (fontes oficiais não responderam)." : "Carregando cotações oficiais…"}
        </p>
      )}
      {items.length > 0 && regions.length === 0 && <p className="py-8 text-center text-[12.5px] text-ink/55">Nenhuma moeda encontrada.</p>}
      {regions.map(({ r, list }) => (
        <section key={r} className="border-b border-ink/15 py-3 last:border-b-0" aria-label={r}>
          <div className="sticky top-0 z-10 -mx-1 flex items-baseline gap-3 bg-paper px-1 py-1">
            <h3 className="font-display text-[19px] font-bold">{r}</h3>
            <span className="text-[10.5px] uppercase tracking-[0.12em] text-ink/45">{list.length}</span>
          </div>
          <CurrencyList list={list} fx={fx} pinSet={pinSet} highlight={highlight} onPin={onPin} onHighlight={onHighlight} />
        </section>
      ))}
      <FxNote fx={fx} className="border-t border-ink/20 pt-3" />
    </Dialog>
  );
}

const CurrencyList = memo(function CurrencyList({ list, fx, pinSet, highlight, onPin, onHighlight }) {
  return (
    <ul className="mt-1.5 grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
      {list.map((it) => {
        const on = pinSet.has(it.code);
        const hl = highlight.has(it.code);
        return (
          <li key={it.code} className="flex items-center gap-2 border-b border-ink/10 py-1">
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-[12.5px] leading-snug" title={fxTitle(it, fx)}>
              <input type="checkbox" checked={on} onChange={() => onPin(it.code)} className="shrink-0 accent-[#141414]" />
              <Flag cc={it.flag} />
              <span className="min-w-0 flex-1">
                <span className={on ? "font-semibold" : ""}>{it.name}</span>
                <span className="ml-1.5 text-[10.5px] tracking-wide text-ink/45">{it.code}</span>
              </span>
              <Rate it={it} className="text-[12px]" />
            </label>
            <button
              type="button"
              onClick={() => onHighlight(it.code)}
              aria-pressed={hl}
              aria-label={`Destaque: ${it.name}`}
              title="Borda dourada de destaque nesta moeda na faixa de câmbio"
              className={
                "shrink-0 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.12em] " +
                (hl ? "bg-gold/10 text-gold inset-ring-2 inset-ring-gold" : "text-ink/45 inset-ring-1 inset-ring-ink/25 hover:text-ink")
              }
            >
              Destaque
            </button>
          </li>
        );
      })}
    </ul>
  );
});

/* ----------------------------------------------------------- calculadora */

/** "1.234,56", "1234,56", "1.500" (milhar) ou "12.5" ⇒ número; vazio/ inválido/ negativo ⇒ null. */
function parseAmount(s) {
  let v = s.trim().replace(/\s/g, "");
  if (!v) return null;
  // padrão brasileiro: vírgula decimal; sem vírgula, "1.500" e "1.000.000" são milhares
  if (v.includes(",") || /^\d{1,3}(\.\d{3})+$/.test(v)) v = v.replace(/\./g, "").replace(",", ".");
  if (!/^\d*\.?\d+$/.test(v) && !/^\d+\.$/.test(v)) return null;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

/** Casas decimais do valor convertido: centavos a partir de 100; abaixo disso, ≥ 4 algarismos significativos. */
const resultDigits = (v) => (v === 0 || v >= 100 ? 2 : v >= 1 ? 4 : Math.min(8, Math.max(4, Math.ceil(-Math.log10(v)) + 3)));

/** Valor monetário em partes (símbolo, inteiro, decimais) para tipografia de painel financeiro. */
function moneyParts(v, code, digits) {
  const opts = { minimumFractionDigits: digits, maximumFractionDigits: digits };
  let parts;
  try {
    parts = new Intl.NumberFormat("pt-BR", { ...opts, style: "currency", currency: code }).formatToParts(v);
  } catch {
    parts = new Intl.NumberFormat("pt-BR", opts).formatToParts(v);
  }
  let sym = "";
  let int = "";
  let frac = "";
  for (const p of parts) {
    if (p.type === "currency") sym = p.value;
    else if (p.type === "integer" || p.type === "group") int += p.value;
    else if (p.type === "decimal" || p.type === "fraction") frac += p.value;
  }
  return { sym: sym === code ? "" : sym, int, frac }; // sem símbolo próprio (ex.: AOA) ⇒ só o código ao lado
}

function Money({ v, code, digits, big }) {
  if (v == null) return <span className="text-ink/30">—</span>;
  const { sym, int, frac } = moneyParts(v, code, digits);
  return (
    <>
      {sym && <span className={"mr-1.5 font-sans font-semibold " + (big ? "text-[0.42em] text-ink/55" : "text-[0.55em] text-ink/45")}>{sym}</span>}
      {int}
      <span className={big ? "text-[0.58em] text-ink/55" : "text-[0.7em] text-ink/50"}>{frac}</span>
    </>
  );
}

/** Uma perna da conversão: rótulo e moeda na linha de cima; valor em destaque com a largura toda, numa linha só
    (fonte ajustada ao comprimento do número pela largura do contêiner, nunca quebra no meio). */
function Leg({ label, it, v, digits, big }) {
  const p = v == null ? null : moneyParts(v, it.code, digits);
  const len = p ? p.sym.length * 0.5 + p.int.length + p.frac.length * 0.6 : 1;
  const fontSize = `min(${big ? "2.75rem" : "1.6rem"}, ${(150 / Math.max(len, 1)).toFixed(1)}cqi)`;
  return (
    <div className={"@container px-4 sm:px-5 " + (big ? "bg-gold/5 pb-4 pt-5" : "pb-5 pt-3.5")}>
      <div className="flex items-baseline justify-between gap-3">
        <span className={"text-[10px] font-semibold uppercase tracking-[0.18em] " + (big ? "text-gold" : "text-ink/50")}>{label}</span>
        <span className="inline-flex min-w-0 items-center gap-1.5 text-[12px] font-semibold tracking-[0.08em]">
          <Flag cc={it.flag} />
          {it.code}
          <span className="hidden truncate text-[10px] font-normal uppercase text-ink/50 sm:inline">· {it.name}</span>
        </span>
      </div>
      <div
        className={"mt-2 whitespace-nowrap font-display font-bold leading-none lining-nums tabular-nums " + (big ? "text-ink" : "text-ink/75")}
        style={{ fontSize }}
      >
        <Money v={v} code={it.code} digits={digits} big={big} />
      </div>
    </div>
  );
}

function loadCalc() {
  try {
    const v = JSON.parse(localStorage.getItem(CALC_STORE) || "null");
    if (v && typeof v.from === "string" && typeof v.to === "string" && typeof v.amount === "string") return v;
  } catch {
    /* corrompido ⇒ padrão */
  }
  return { amount: "1", from: "USD", to: "BRL" };
}

function CurrencySelect({ id, label, value, onChange, options, regions }) {
  const it = value === BRL.code ? BRL : options.find((o) => o.code === value);
  return (
    <div className="min-w-0 flex-1">
      <label htmlFor={id} className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">
        {label}
      </label>
      <div className="flex items-center gap-2 border border-ink/30 bg-paper px-2.5 py-1.5 focus-within:border-ink">
        {it && <Flag cc={it.flag} />}
        <select
          id={id}
          value={value}
          onChange={(ev) => onChange(ev.target.value)}
          className="min-w-0 flex-1 bg-transparent text-[13px] outline-none"
        >
          <option value="BRL">Real brasileiro (BRL)</option>
          {regions.map((r) => (
            <optgroup key={r} label={r}>
              {options
                .filter((o) => o.region === r)
                .map((o) => (
                  <option key={o.code} value={o.code} disabled={o.value == null}>
                    {o.name} ({o.code}){o.value == null ? " — indisponível" : ""}
                  </option>
                ))}
            </optgroup>
          ))}
        </select>
      </div>
    </div>
  );
}

function Calculator({ fx, failed, onClose }) {
  const [st, setSt] = useState(loadCalc);
  useEffect(() => savePrefs(CALC_STORE, st), [st]);
  const items = fx?.items || [];
  const all = [BRL, ...items];
  const regions = (fx?.regions || []).filter((r) => items.some((i) => i.region === r));
  const find = (c) => all.find((i) => i.code === c);
  const from = find(st.from);
  const to = find(st.to);
  const amount = parseAmount(st.amount);
  const ok = from?.value != null && to?.value != null;
  const rate = ok ? from.value / to.value : null; // 1 origem = rate destino
  const result = ok && amount != null ? amount * rate : null;
  // casas do próprio valor digitado (mín. 2, máx. 8): 250,75 ⇒ 2; 0,125 ⇒ 3
  const amountDigits = amount == null ? 2 : Math.min(8, Math.max(2, /e/.test(String(amount)) ? 8 : (String(amount).split(".")[1] || "").length));
  const used = [from, to].filter((i) => i && i.code !== "BRL" && i.value != null);
  const set = (k) => (v) => setSt((s) => ({ ...s, [k]: v }));

  return (
    <Dialog id="fx-calc-title" kicker="Câmbio · cotações oficiais" title="Calculadora" onClose={onClose} size="max-w-xl">
      {!items.some((i) => i.value != null) ? (
        <p className="py-8 text-center text-[12.5px] text-ink/55">
          {failed || fx ? "Cotações indisponíveis no momento (fontes oficiais não responderam)." : "Carregando cotações oficiais…"}
        </p>
      ) : (
        <div className="py-4">
          <label htmlFor="fx-calc-amount" className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">
            Valor
          </label>
          <input
            id="fx-calc-amount"
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={st.amount}
            onChange={(ev) => set("amount")(ev.target.value)}
            aria-invalid={amount == null}
            className={
              "w-full border bg-paper px-2.5 py-1.5 text-[18px] font-semibold tabular-nums outline-none " +
              (amount == null ? "border-down" : "border-ink/30 focus:border-ink")
            }
          />
          {amount == null && <p className="mt-1 text-[11px] text-down">Informe um valor numérico (ex.: 1, 250 ou 1.500,75).</p>}

          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
            <CurrencySelect id="fx-calc-from" label="De" value={st.from} onChange={set("from")} options={items} regions={regions} />
            <button
              type="button"
              onClick={() => setSt((s) => ({ ...s, from: s.to, to: s.from }))}
              aria-label="Inverter moedas"
              title="Inverter moedas"
              className="self-center border border-ink/30 px-3 py-1.5 text-[15px] leading-none text-ink/70 hover:border-ink hover:text-ink sm:self-auto sm:py-2"
            >
              ⇄
            </button>
            <CurrencySelect id="fx-calc-to" label="Para" value={st.to} onChange={set("to")} options={items} regions={regions} />
          </div>

          <div className="mt-6" aria-live="polite">
            {!ok ? (
              <p className="border-2 border-ink/20 px-4 py-6 text-center text-[13px] italic text-ink/50">
                Cotação indisponível para a moeda escolhida.
              </p>
            ) : (
              <div className="border-2 border-ink">
                <Leg label="Você converte" it={from} v={amount} digits={amountDigits} />
                <div className="relative border-t border-ink/25" aria-hidden="true">
                  <span className="absolute left-1/2 top-0 flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center border border-ink bg-paper text-[13px] leading-none">
                    ↓
                  </span>
                </div>
                <Leg label="Valor equivalente" it={to} v={result} digits={result != null ? resultDigits(result) : 2} big />
                <dl className="grid grid-cols-1 border-t-2 border-ink text-[12px] tabular-nums sm:grid-cols-2">
                  <div className="border-b border-ink/20 px-4 py-2.5 sm:border-b-0 sm:border-r sm:px-5">
                    <dt className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-ink/45">Taxa</dt>
                    <dd className="mt-0.5 text-ink/75">
                      1 {from.code} = <span className="font-semibold text-ink">{fmtRate(rate)}</span> {to.code}
                    </dd>
                  </div>
                  <div className="px-4 py-2.5 sm:px-5">
                    <dt className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-ink/45">Inversa</dt>
                    <dd className="mt-0.5 text-ink/75">
                      1 {to.code} = <span className="font-semibold text-ink">{fmtRate(1 / rate)}</span> {from.code}
                    </dd>
                  </div>
                </dl>
              </div>
            )}
          </div>

          {ok && (
            <div className="mt-3 space-y-1 text-[10.5px] leading-snug text-ink/50">
              {used.length > 0 && (
                <p className="tabular-nums">
                  Cotações usadas:{" "}
                  {used.map((i, n) => (
                    <span key={i.code}>
                      {n > 0 && " · "}
                      <span className="font-semibold text-ink/65">{i.code}</span> R$ {fmtRate(i.value)} (
                      {(fx.sources[i.source]?.name || i.source).split(" · ")[0]}, {fmtDay(i.date)})
                      {i.stale && <span className="text-down"> desatualizada</span>}
                    </span>
                  ))}
                </p>
              )}
              <p>Conversão cruzada pelas cotações oficiais em reais. Valores de referência, sem spread, tarifas ou IOF.</p>
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
