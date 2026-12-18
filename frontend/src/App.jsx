import { useEffect, useMemo, useRef, useState } from "react";
import { UpdateLayer, VersionLine, useUpdate } from "./Update.jsx";
import { ACCESS, AccessBadge, AccessIcon, AccessLegend } from "./Access.jsx";
import {
  ACCESS_ORDER,
  EMPTY_FILTERS,
  SPECIAL,
  applyFilters,
  eventKeys,
  facet,
  isFiltered,
  isActive,
  sortRows,
  toggle as toggleSel,
} from "./filters.js";

const FLAG_URLS = import.meta.glob("../node_modules/flag-icons/flags/4x3/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});
const flagUrl = (cc) => FLAG_URLS[`../node_modules/flag-icons/flags/4x3/${String(cc).toLowerCase()}.svg`];
const PAGE = 50;
const NONE = "__none__";
const FX_REFRESH_MS = 30 * 60 * 1000;
const STATE_ORDER = [
  ["parcial", "Parciais"],
  ["sem notícias", "Sem notícias no período"],
  ["sem cobertura", "Sem cobertura para o período"],
  ["bloqueada", "Bloqueadas"],
  ["temporária", "Temporariamente indisponíveis"],
  ["sem método", "Sem método autorizado"],
];

const fmtDateLong = (d) =>
  d.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "America/Sao_Paulo" });
const fmtTime = (d) => d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });
const fmtDay = (iso) => (iso ? iso.split("-").reverse().slice(0, 2).join("/") : "");
const fmtNum = (n) => n.toLocaleString("pt-BR");

function addDays(iso, n) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

function Flag({ cc }) {
  const u = flagUrl(cc);
  return u ? (
    <img
      src={u}
      alt=""
      className="inline-block h-[11px] w-[15px] shrink-0 outline outline-1 outline-black/15"
    />
  ) : null;
}

function Globe() {
  return (
    <svg viewBox="0 0 16 16" className="inline-block h-3.5 w-3.5 shrink-0 text-ink/50" aria-hidden="true">
      <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.2" />
      <path d="M1.5 8h13M8 1.5c2 2 2.8 4.2 2.8 6.5S10 12.5 8 14.5M8 1.5C6 3.5 5.2 5.7 5.2 8S6 12.5 8 14.5" fill="none" stroke="currentColor" strokeWidth="1" />
    </svg>
  );
}

/** Marcador quadrado (caixa de seleção editorial). */
function Box({ on }) {
  return (
    <span
      aria-hidden="true"
      className={
        "inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center border " +
        (on ? "border-ink bg-ink text-paper" : "border-ink/40 bg-paper")
      }
    >
      {on && (
        <svg viewBox="0 0 10 10" className="h-2.5 w-2.5">
          <path d="M1.5 5.2 4 7.6 8.6 2.4" fill="none" stroke="currentColor" strokeWidth="1.6" />
        </svg>
      )}
    </span>
  );
}

function Kicker({ children, className = "" }) {
  return <div className={"text-[10.5px] font-semibold uppercase tracking-[0.18em] text-ink/55 " + className}>{children}</div>;
}

function SectionTitle({ children, aside }) {
  return (
    <div className="mb-4 flex items-end justify-between gap-4 border-b border-ink pb-1.5">
      <h2 className="font-display text-xl font-bold italic leading-none sm:text-2xl">{children}</h2>
      {aside}
    </div>
  );
}

/* ---------------------------------------------------------------- câmbio */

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

/** Precisão dinâmica: ≥ 4 algarismos significativos (PYG, KRW, COP… nunca aparecem como R$ 0,00). */
function fmtRate(v) {
  const digits = v >= 1 ? 4 : Math.min(8, Math.max(4, Math.ceil(-Math.log10(v)) + 3));
  return v.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

const fmtStamp = (iso) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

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
    <span className={"whitespace-nowrap text-[11px] font-medium tabular-nums " + (up ? "text-up" : down ? "text-down" : "text-ink/40")}>
      {it.change_pct == null
        ? "—"
        : `${up ? "▲" : down ? "▼" : "■"} ${Math.abs(it.change_pct).toLocaleString("pt-BR", { maximumFractionDigits: 2, minimumFractionDigits: 2 })}%`}
    </span>
  );
}

function FxStatus({ fx, failed }) {
  return (
    <div className="px-4 py-2.5 text-xs text-ink/50">
      {failed || fx ? "Cotações indisponíveis no momento (fontes oficiais não responderam)." : "Carregando cotações oficiais…"}
    </div>
  );
}

function FxNote({ fx, className = "" }) {
  const items = (fx?.items || []).filter((i) => i.value != null);
  if (!items.length) return null;
  const dates = [...new Set(items.map((i) => i.date))].sort();
  const srcUsed = [...new Set(items.map((i) => i.source))];
  const down = Object.keys(fx.errors || {}).map((k) => fx.sources[k]?.name.split(" · ")[0] || k);
  const missing = fx.items.filter((i) => i.value == null).length;
  const stale = fx.items.filter((i) => i.stale).length;
  return (
    <div className={"text-[10px] leading-snug tracking-wide text-ink/45 " + className}>
      Cotações oficiais reais, 1 unidade em reais · {srcUsed.map((s) => fx.sources[s]?.name).join(" · ")} · referência{" "}
      {dates.map(fmtDay).join(", ")} · atualizado em {fmtStamp(fx.fetched_at)} (a cada 30 min)
      {down.length ? ` · fonte indisponível agora: ${down.join(", ")}` : ""}
      {missing ? ` · ${missing} sem cotação` : ""}
      {stale ? ` · ${stale} desatualizada${stale > 1 ? "s" : ""}` : ""}
      {fx.stale ? " · fontes indisponíveis agora: última cotação obtida" : ""}
    </div>
  );
}

function FxRow({ it, fx, compact }) {
  const off = it.value == null;
  return (
    <div data-fx={it.code} className="border-b border-ink/15 py-2 last:border-b-0" title={fxTitle(it, fx)}>
      <div className="flex items-center justify-between gap-2 text-[10.5px] uppercase tracking-[0.1em]">
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <Flag cc={it.flag} />
          <span className="truncate font-semibold text-ink/80">{it.name}</span>
        </span>
        <span className="shrink-0 text-ink/45">{compact ? it.code : `${it.code}/BRL`}</span>
      </div>
      <div className="mt-0.5 flex items-baseline justify-between gap-2">
        {off ? (
          <span className="text-[12px] italic text-ink/40">indisponível</span>
        ) : (
          <span className={"whitespace-nowrap text-[14.5px] font-semibold tabular-nums " + (it.stale ? "text-ink/50" : "")}>
            R$ {fmtRate(it.value)}
            {it.stale && <span className="ml-1.5 text-[9.5px] font-medium uppercase tracking-[0.1em] text-down">desatualizada</span>}
          </span>
        )}
        {!off && <FxChange it={it} />}
      </div>
    </div>
  );
}

/** Câmbio em seções regionais: coluna fixa à direita no desktop; grade compacta abaixo do título em telas menores. */
function FxStack({ fx, failed, compact = false }) {
  const [all, setAll] = useState(false);
  const items = fx?.items || [];
  const regions = (fx?.regions || []).filter((r) => items.some((i) => i.region === r));
  const shown = compact && !all ? regions.slice(0, 1) : regions;
  return (
    <section aria-label="Câmbio em reais" className={compact ? "border-b border-ink pb-3" : "border-y-2 border-ink"}>
      <div className="flex items-baseline gap-2 border-b border-ink/20 py-2">
        <span className="font-display text-[17px] font-bold italic">Câmbio</span>
        <span className="text-[10px] uppercase tracking-[0.15em] text-ink/50">em reais</span>
        {compact && regions.length > 1 && (
          <button
            type="button"
            onClick={() => setAll(!all)}
            aria-expanded={all}
            className="ml-auto text-[11px] font-semibold uppercase tracking-[0.14em]"
          >
            {all ? "Principais −" : `Todas as moedas (${items.length}) +`}
          </button>
        )}
      </div>
      {!items.some((i) => i.value != null) ? (
        <FxStatus fx={fx} failed={failed} />
      ) : (
        shown.map((r) => (
          <div key={r} data-fx-region={r}>
            <div className="border-b border-ink/30 pb-1 pt-3 text-[10px] font-semibold uppercase tracking-[0.18em] text-ink/60">{r}</div>
            <div className={compact ? "grid grid-cols-2 gap-x-5 sm:grid-cols-4" : ""}>
              {items
                .filter((i) => i.region === r)
                .map((it) => (
                  <FxRow key={it.code} it={it} fx={fx} compact={compact} />
                ))}
            </div>
          </div>
        ))
      )}
      <FxNote fx={fx} className={compact ? "pt-2" : "border-t border-ink/20 py-2"} />
    </section>
  );
}

/* ------------------------------------------------------------- aplicação */

export default function App() {
  const [catalog, setCatalog] = useState(null);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [countries, setCountries] = useState([]);
  const [sources, setSources] = useState([]); // vazio = todas as fontes dos países
  const [cats, setCats] = useState([]);
  const [sort, setSort] = useState("relevance");
  const [freeOnly, setFreeOnly] = useState(false);
  const [job, setJob] = useState(null);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [now, setNow] = useState(() => new Date());
  const timer = useRef(null);
  const { fx, failed: fxFailed } = useFx();
  const upd = useUpdate();

  useEffect(() => {
    fetch("/api/catalog")
      .then((r) => r.json())
      .then((c) => {
        setCatalog(c);
        setTo(c.today);
        setFrom(addDays(c.today, -6));
        setCountries(c.countries.map((x) => x.code));
        setCats(c.categories.map((x) => x.id));
      })
      .catch(() => setError("Não foi possível conectar ao servidor (backend em http://127.0.0.1:8000)."));
    const clock = setInterval(() => setNow(new Date()), 60_000);
    return () => {
      clearTimeout(timer.current);
      clearInterval(clock);
    };
  }, []);

  const visibleSources = useMemo(
    () => (catalog ? catalog.sources.filter((s) => countries.includes(s.country)) : []),
    [catalog, countries]
  );
  // sources: [] = todos os veículos dos países; [NONE] = nenhum ("limpar"); senão, os ids escolhidos
  const noSources = sources.length === 1 && sources[0] === NONE;
  const allSources = !noSources && (sources.length === 0 || visibleSources.every((s) => sources.includes(s.id)));
  const pickedSources = allSources ? visibleSources.length : visibleSources.filter((s) => sources.includes(s.id)).length;

  const toggle = (list, set, v) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  function toggleSource(id) {
    const base = noSources ? [] : sources.length === 0 ? visibleSources.map((s) => s.id) : sources;
    const next = base.includes(id) ? base.filter((x) => x !== id) : [...base, id];
    setSources(next.length === visibleSources.length ? [] : next.length === 0 ? [NONE] : next);
  }

  async function poll(id, rev) {
    try {
      const r = await fetch(`/api/search/${id}${rev != null ? `?rev=${rev}` : ""}`);
      const j = await r.json();
      // resultado só vem quando muda (rev): mantém o último recebido
      setJob((prev) => (j.result == null && prev?.result ? { ...j, result: prev.result } : j));
      if (j.result) setUpdatedAt(new Date());
      if (j.status === "running") timer.current = setTimeout(() => poll(id, j.result ? j.rev : rev), 900);
      if (j.status === "error") setError("Falha na pesquisa: " + j.error);
    } catch {
      timer.current = setTimeout(() => poll(id, rev), 1500);
    }
  }

  async function search(e) {
    e.preventDefault();
    clearTimeout(timer.current);
    setError("");
    setJob({ status: "running", stage: "iniciando", done: 0, total: 0, sources: [] });
    setFilters(EMPTY_FILTERS);
    const body = {
      date_from: from,
      date_to: to,
      countries,
      sources: sources.filter((id) => visibleSources.some((s) => s.id === id)),
      categories: cats,
      sort,
      free_only: freeOnly,
    };
    const r = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!r.ok) {
      setJob(null);
      setError(typeof j.detail === "string" ? j.detail : "Parâmetros inválidos.");
      return;
    }
    poll(j.job_id);
  }

  const running = job?.status === "running";
  const result = job?.result;
  const names = { ...(catalog ? Object.fromEntries(catalog.countries.map((c) => [c.code, c.name])) : {}), ...(result?.country_names || {}), ...SPECIAL };
  const srcName = useMemo(() => Object.fromEntries((catalog?.sources || []).map((s) => [s.id, s.name])), [catalog]);
  const catName = useMemo(() => Object.fromEntries((catalog?.categories || []).map((c) => [c.id, c.name])), [catalog]);

  // linhas planas do resultado (originais preservadas; os filtros só escolhem o que é exibido)
  const rows = useMemo(
    () => (result ? result.categories.flatMap((c) => c.items.map((it) => ({ ...it, cat: c.id }))) : []),
    [result]
  );
  const shown = useMemo(() => sortRows(applyFilters(rows, filters), sort), [rows, filters, sort]);
  const facets = useMemo(
    () => ({
      origin: facet(rows, filters, "origin"),
      event: facet(rows, filters, "event"),
      source: facet(rows, filters, "source"),
      category: facet(rows, filters, "category"),
      access: facet(rows, filters, "access"),
    }),
    [rows, filters]
  );
  const byCatAll = useMemo(() => countBy(rows, (r) => r.cat), [rows]);
  const byCatShown = useMemo(() => groupBy(shown, (r) => r.cat), [shown]);
  const filtered = isFiltered(filters);

  const states = useMemo(() => {
    const g = {};
    for (const s of job?.sources || []) (g[s.state] ||= []).push(s);
    return g;
  }, [job]);
  const okCount = (states["operacional"] || []).length;
  const engine = !catalog
    ? error
      ? "Motor offline"
      : "Conectando…"
    : running
      ? `Pesquisando · ${job.done}/${job.total || "…"} fontes`
      : job?.status === "done"
        ? "Pesquisa concluída"
        : job?.status === "error"
          ? "Falha na pesquisa"
          : "Motor pronto";

  return (
    <div className="min-h-screen bg-paper font-sans text-ink">
      {/* faixa institucional */}
      <div className="border-b border-ink/15">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-x-6 gap-y-1 px-4 py-1.5 text-[10.5px] uppercase tracking-[0.14em] text-ink/60 sm:px-6">
          <span className="first-letter:uppercase">{fmtDateLong(now)}</span>
          <span className="flex flex-wrap gap-x-5 gap-y-1">
            <span>Atualizado {updatedAt ? `às ${fmtTime(updatedAt)}` : "—"}</span>
            <span>{fmtNum(rows.length)} notícias carregadas</span>
            <span className="inline-flex items-center gap-1.5">
              <span
                className={
                  "inline-block h-1.5 w-1.5 " +
                  (!catalog ? (error ? "bg-down" : "bg-ink/30") : running ? "animate-pulse bg-gold" : "bg-up")
                }
              />
              {engine}
            </span>
          </span>
        </div>
      </div>

      <div className="mx-auto max-w-[1440px] px-4 sm:px-6">
        {/* masthead */}
        <header className="border-b-[3px] border-double border-ink pb-4 pt-7 text-center sm:pb-5 sm:pt-10">
          <Kicker className="mb-2 sm:mb-3">Inteligência jornalística · Busca internacional de notícias</Kicker>
          <h1 className="font-display text-[clamp(2.4rem,9vw,5.6rem)] font-black leading-[0.95] tracking-[-0.01em]">
            News Search
          </h1>
        </header>

        {/* sem coluna direita (< 1280 px): câmbio em grade compacta abaixo do título */}
        <div className="xl:hidden">
          <FxStack fx={fx} failed={fxFailed} compact />
        </div>

        <div
          className={
            "mt-6 grid grid-cols-1 gap-6 sm:mt-8 lg:grid-cols-[16.5rem_minmax(0,1fr)] lg:grid-rows-[auto_1fr] lg:gap-x-8 " +
            "xl:grid-cols-[16.5rem_minmax(0,1fr)_14.5rem]"
          }
        >
        {/* pesquisa principal (mesmo visual do "Refinar resultados") */}
        <form onSubmit={search} className="min-w-0 border-y-2 border-ink lg:col-start-2 lg:row-start-1" aria-label="Pesquisa">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2">
            <h2 className="font-display text-lg font-bold italic">Pesquisa</h2>
            <span className="text-[11px] text-ink/45">
              {countries.length} {countries.length === 1 ? "país" : "países"} · {cats.length}{" "}
              {cats.length === 1 ? "editoria" : "editorias"} · {pickedSources} de {visibleSources.length} fontes de busca
            </span>
          </div>
          <div className="grid grid-cols-2 items-end gap-x-5 gap-y-3 border-t border-ink pb-3 pt-2 sm:grid-cols-[1fr_1fr_1fr_auto]">
            <label className="block min-w-0">
              <span className="mb-1 block font-display text-[15px] font-bold">De</span>
              <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} required className="field" />
            </label>
            <label className="block min-w-0">
              <span className="mb-1 block font-display text-[15px] font-bold">Até</span>
              <input
                type="date"
                value={to}
                min={from || undefined}
                max={catalog?.today}
                onChange={(e) => setTo(e.target.value)}
                required
                className="field"
              />
            </label>
            <label className="block min-w-0">
              <span className="mb-1 block font-display text-[15px] font-bold">Ordenar por</span>
              <select value={sort} onChange={(e) => setSort(e.target.value)} className="field">
                <option value="relevance">Relevância</option>
                <option value="date">Publicação</option>
              </select>
            </label>
            <button
              type="submit"
              disabled={running || !catalog || countries.length === 0 || cats.length === 0 || pickedSources === 0}
              className="border border-ink bg-ink px-6 py-1.5 text-[11px] font-semibold uppercase tracking-[0.15em] text-paper hover:bg-paper hover:text-ink disabled:border-ink/25 disabled:bg-transparent disabled:text-ink/30"
            >
              {running ? "Pesquisando…" : "Pesquisar"}
            </button>
          </div>
          <div className="grid gap-4 pb-3 sm:grid-cols-3">
            <PickGroup
              title="País de origem"
              onAll={() => {
                setCountries(catalog.countries.map((c) => c.code));
                setSources([]);
              }}
              onNone={() => {
                setCountries([]);
                setSources([]);
              }}
            >
              {catalog?.countries.map((c) => (
                <PickRow
                  key={c.code}
                  on={countries.includes(c.code)}
                  count={catalog.sources.filter((x) => x.country === c.code).length}
                  onClick={() => {
                    toggle(countries, setCountries, c.code);
                    setSources([]);
                  }}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <Flag cc={c.code} />
                    {c.name}
                  </span>
                </PickRow>
              ))}
            </PickGroup>
            <PickGroup
              title="Editoria"
              onAll={() => setCats(catalog.categories.map((c) => c.id))}
              onNone={() => setCats([])}
            >
              {catalog?.categories.map((c) => (
                <PickRow key={c.id} on={cats.includes(c.id)} onClick={() => toggle(cats, setCats, c.id)}>
                  {c.name}
                </PickRow>
              ))}
            </PickGroup>
            <PickGroup title="Fontes de Busca" onAll={() => setSources([])} onNone={() => setSources([NONE])}>
              {countries.map((cc, i) => (
                <div key={cc} className={"mb-1" + (i > 0 ? " mt-3" : "")}>
                  <div className="mt-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/50">
                    <Flag cc={cc} />
                    {names[cc] || cc}
                  </div>
                  {visibleSources
                    .filter((x) => x.country === cc)
                    .map((x) => (
                      <PickRow key={x.id} on={!noSources && (sources.length === 0 || sources.includes(x.id))} onClick={() => toggleSource(x.id)}>
                        {x.name}
                      </PickRow>
                    ))}
                </div>
              ))}
              {countries.length === 0 && <span className="text-xs text-ink/40">Escolha ao menos um país.</span>}
            </PickGroup>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-ink py-2">
            <button
              type="button"
              role="checkbox"
              aria-checked={freeOnly}
              data-testid="free-only"
              onClick={() => setFreeOnly(!freeOnly)}
              className={"flex items-center gap-2 text-[12.5px] " + (freeOnly ? "font-semibold text-ink" : "text-ink/75 hover:text-ink")}
            >
              <Box on={freeOnly} />
              <AccessBadge k="gratuita" />
              Somente notícias gratuitas
            </button>
            <span className="text-[11px] text-ink/45">exclui matérias pagas, limitadas, com cadastro obrigatório ou de acesso indeterminado</span>
          </div>
        </form>

        {/* coluna lateral esquerda: status da pesquisa + filtros dinâmicos (fixa no desktop) */}
        <aside
          className="side-scroll min-w-0 space-y-4 lg:sticky lg:top-4 lg:col-start-1 lg:row-span-2 lg:row-start-1 lg:max-h-[calc(100vh-2rem)] lg:self-start lg:overflow-y-auto"
          aria-label="Status e filtros dos resultados"
        >
          {job && (
            <div className="space-y-1.5 border-t-2 border-ink pt-2 text-xs text-ink/60" data-testid="search-status">
              {running && (
                <div className="mb-2 h-[2px] w-full bg-ink/10">
                  <div
                    className="h-full bg-ink transition-all"
                    style={{ width: job.total ? `${Math.max(5, (100 * job.done) / job.total)}%` : "5%" }}
                  />
                </div>
              )}
              <div>
                {running
                  ? `${job.stage}${job.total ? ` · ${job.done}/${job.total} fontes` : ""}${rows.length ? ` · ${fmtNum(rows.length)} notícias até agora` : ""}`
                  : job.status === "done"
                    ? `Concluído em ${result?.stats?.elapsed ?? job.elapsed}s${job.cached ? " (cache)" : ""} · ${okCount} fontes consultadas com sucesso${result?.stats?.free_only ? " · somente notícias gratuitas" : ""}`
                    : ""}
              </div>
              {!running && job.status === "done" && (
                <div className="flex flex-wrap gap-x-4 gap-y-0.5 lg:flex-col">
                  {STATE_ORDER.filter(([k]) => states[k]?.length).map(([k, label]) => (
                    <span
                      key={k}
                      className="cursor-help underline decoration-ink/30 decoration-dotted underline-offset-2"
                      title={states[k].map((s) => `${s.name}: ${sourceDetail(s)}`).join("\n")}
                    >
                      {label}: {states[k].length}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {result ? (
              <FilterBar
                rows={rows}
                shown={shown}
                filters={filters}
                setFilters={setFilters}
                facets={facets}
                names={names}
                srcName={srcName}
                catName={catName}
                filtered={filtered}
              />
          ) : (
            !job && (
              <div className="hidden border-t-2 border-ink pt-2 lg:block">
                <h2 className="font-display text-lg font-bold italic">Refinar resultados</h2>
                <p className="mt-1 text-xs text-ink/50">Os filtros por origem do veículo, país do acontecimento, fonte, editoria e acesso aparecem aqui depois da pesquisa.</p>
              </div>
            )
          )}
        </aside>

        <div className="min-w-0 lg:col-start-2 lg:row-start-2">
          {error && <p className="mb-6 border-l-2 border-down pl-3 text-sm text-down">{error}</p>}
          {result && (
            <main className="space-y-12">
              {result.categories.map((cat) => {
                const list = byCatShown[cat.id] || [];
                if (filters.category instanceof Set && !filters.category.has(cat.id)) return null;
                return (
                  <CategoryTable
                    key={cat.id}
                    cat={cat}
                    list={list}
                    total={byCatAll[cat.id] || 0}
                    names={names}
                    filtered={filtered}
                  />
                );
              })}
            </main>
          )}
        </div>

        <aside className="side-scroll hidden min-w-0 xl:sticky xl:top-4 xl:col-start-3 xl:row-span-2 xl:row-start-1 xl:block xl:max-h-[calc(100vh-2rem)] xl:self-start xl:overflow-y-auto xl:pr-1">
          <FxStack fx={fx} failed={fxFailed} />
        </aside>
        </div>

        <footer className="mt-16 border-t-[3px] border-double border-ink py-4 text-center text-[10.5px] uppercase tracking-[0.16em] text-ink/45">
          News Search · títulos e links dos próprios veículos · sem resumos nem conteúdo gerado
          <VersionLine u={upd} version={catalog?.version} />
        </footer>
        <UpdateLayer u={upd} />
      </div>
    </div>
  );
}

function countBy(rows, key) {
  const o = {};
  for (const r of rows) o[key(r)] = (o[key(r)] || 0) + 1;
  return o;
}

function groupBy(rows, key) {
  const o = {};
  for (const r of rows) (o[key(r)] ||= []).push(r);
  return o;
}

function sourceDetail(s) {
  const bad = Object.entries(s.collectors || {})
    .filter(([, c]) => !c.ok && !c.pending)
    .map(([k, c]) => `${k} — ${c.error}`);
  const site = s.site_access && s.site_access.kind !== "ok" ? [`site: ${s.site_access.status}`] : [];
  return [s.label, ...site, ...bad, s.error].filter(Boolean).join("; ");
}

/* ------------------------------------------------------ filtros dinâmicos */

/** Grupo de seleção da pesquisa principal: mesmo desenho dos grupos do "Refinar resultados". */
function PickGroup({ title, onAll, onNone, children }) {
  return (
    <div className="min-w-0 border-t border-ink pt-2">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-display text-[15px] font-bold">{title}</span>
        <span className="ml-auto flex gap-3 text-[11px]">
          <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={onAll}>
            todos
          </button>
          <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={onNone}>
            limpar
          </button>
        </span>
      </div>
      <div className="side-scroll max-h-52 overflow-y-auto pr-1">{children}</div>
    </div>
  );
}

function PickRow({ on, onClick, count, children }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={on}
      onClick={onClick}
      className={"flex w-full items-center gap-2 py-[3px] text-left text-[12.5px] " + (on ? "font-semibold text-ink" : "text-ink/75 hover:text-ink")}
    >
      <Box on={on} />
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {count != null && <span className={"tabular-nums text-[11px] " + (on ? "text-ink" : "text-ink/45")}>{count}</span>}
    </button>
  );
}

function FilterGroup({ title, dim, options, sel, setSel, label, text, extra, hint }) {
  const keys = options.map(([k]) => k);
  return (
    <div className="min-w-0 border-t border-ink pt-2">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="inline-flex items-center gap-2 font-display text-[15px] font-bold">
          {title}
          {hint}
        </span>
        <span className="ml-auto flex gap-3 text-[11px]">
          <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={() => setSel("ALL")}>
            todos
          </button>
          <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={() => setSel(null)}>
            limpar
          </button>
        </span>
        {extra && <div className="w-full">{extra}</div>}
      </div>
      <div className="side-scroll max-h-52 overflow-y-auto pr-1">
        {options.map(([k, n]) => {
          const active = isActive(sel, k);
          return (
            <button
              key={k}
              type="button"
              data-filter={dim}
              data-key={k}
              role="checkbox"
              aria-checked={active}
              aria-label={`${text(k)}: ${n}`}
              onClick={() => setSel(toggleSel(sel, k, keys))}
              className={
                "flex w-full items-center gap-2 py-[3px] text-left text-[12.5px] " +
                (active ? "font-semibold text-ink" : n ? "text-ink/75 hover:text-ink" : "text-ink/30")
              }
            >
              <Box on={active} />
              <span className="min-w-0 flex-1 truncate">{label(k)}</span>
              <span className={"tabular-nums text-[11px] " + (active ? "text-ink" : "text-ink/45")}>{n}</span>
            </button>
          );
        })}
        {options.length === 0 && <span className="text-xs text-ink/40">—</span>}
      </div>
    </div>
  );
}

function FilterBar({ rows, shown, filters, setFilters, facets, names, srcName, catName, filtered }) {
  const [open, setOpen] = useState(false); // só tem efeito abaixo de lg (no desktop fica sempre aberto)
  // somente opções existentes nos resultados (contagem > 0 com os demais filtros) + as já marcadas
  const opts = (dim) => {
    const m = facets[dim];
    const sel = filters[dim];
    const ks = new Set([...m.keys(), ...(sel instanceof Set ? sel : [])]);
    return [...ks].map((k) => [k, m.get(k) || 0]).sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
  };
  const set = (dim) => (v) => setFilters((f) => ({ ...f, [dim]: v }));
  const countryLabel = (k) => (
    <span className="inline-flex items-center gap-1.5">
      {k === "INTL" ? <Globe /> : k === "ND" ? null : <Flag cc={k} />}
      {names[k] || k}
    </span>
  );
  return (
    <section className="border-y-2 border-ink" aria-label="Filtros dos resultados">
      <div className="py-2">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className="flex w-full items-center justify-between gap-3 text-left lg:pointer-events-none"
        >
          <h2 className="font-display text-lg font-bold italic">Refinar resultados</h2>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] lg:hidden">{open ? "Fechar −" : "Abrir +"}</span>
        </button>
        <div className="mt-1 text-xs text-ink/70">
          <span className="font-semibold text-ink" data-testid="shown-count">{fmtNum(shown.length)}</span> exibidas de{" "}
          <span className="font-semibold text-ink" data-testid="total-count">{fmtNum(rows.length)}</span> encontradas
        </div>
        <div className="text-[11px] text-ink/45">filtros locais, sem nova pesquisa</div>
        <button
          type="button"
          disabled={!filtered}
          onClick={() => setFilters(EMPTY_FILTERS)}
          className="mt-2 w-full border border-ink px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.15em] hover:bg-ink hover:text-paper disabled:border-ink/25 disabled:text-ink/30 disabled:hover:bg-transparent"
        >
          Limpar filtros
        </button>
      </div>
      <div className={(open ? "grid" : "hidden") + " gap-4 pb-3 sm:grid-cols-2 lg:grid lg:grid-cols-1"}>
        <FilterGroup
          title="Origem do veículo"
          dim="origin"
          options={opts("origin")}
          sel={filters.origin}
          setSel={set("origin")}
          label={countryLabel}
          text={(k) => names[k] || k}
        />
        <FilterGroup
          title="País do acontecimento"
          dim="event"
          options={opts("event")}
          sel={filters.event}
          setSel={set("event")}
          label={countryLabel}
          text={(k) => names[k] || k}
        />
        <FilterGroup title="Fonte" dim="source" options={opts("source")} sel={filters.source} setSel={set("source")} label={(k) => srcName[k] || k} text={(k) => srcName[k] || k} />
        <FilterGroup title="Editoria" dim="category" options={opts("category")} sel={filters.category} setSel={set("category")} label={(k) => catName[k] || k} text={(k) => catName[k] || k} />
        <FilterGroup
          title="Acesso"
          dim="access"
          options={opts("access").sort((a, b) => ACCESS_ORDER.indexOf(a[0]) - ACCESS_ORDER.indexOf(b[0]))}
          sel={filters.access}
          setSel={set("access")}
          label={(k) => (
            <span className="inline-flex items-center gap-1.5">
              <AccessBadge k={k} />
              {ACCESS[k]?.label || k}
            </span>
          )}
          text={(k) => ACCESS[k]?.label || k}
          hint={<AccessLegend align="left" />}
        />
      </div>
    </section>
  );
}

/* ------------------------------------------------------------ resultados */

function eventText(it, names) {
  const ks = eventKeys(it);
  if (ks[0] === "ND") return "não identificado";
  const list = (it.event_countries || []).map((c) => names[c] || c).join(", ");
  return ks[0] === "INTL" ? `internacional${list ? " (" + list + ")" : ""}` : list;
}

/** Origem = país cadastrado do veículo (fixo por fonte). O país do acontecimento fica só como informação auxiliar. */
function OriginCell({ it, names }) {
  const cc = it.source_country;
  return (
    <span
      className="inline-flex min-w-0 items-center gap-1.5"
      data-origin={cc}
      title={`Origem do veículo (${it.source}): ${names[cc] || cc}. Acontecimento: ${eventText(it, names)}${it.event_basis ? ` (por ${it.event_basis})` : ""}.`}
    >
      <Flag cc={cc} />
      <span className="truncate">{names[cc] || cc}</span>
    </span>
  );
}

// Larguras compartilhadas pelo cabeçalho fixo e pelo corpo (tabelas separadas, mesmas colunas ⇒ alinhamento exato)
const COLS = (
  <colgroup>
    <col />
    <col className="w-36" />
    <col className="w-36" />
    <col className="w-[6.5rem]" />
  </colgroup>
);
const TH = ["Notícia", "Origem", "Fonte"];

/** Editoria com cabeçalho fixo (position: sticky, sem listeners de rolagem): título, contador e cabeçalho da
 * tabela ficam no topo enquanto a editoria é lida; ao fim da seção, o da próxima assume naturalmente. */
function CategoryTable({ cat, list, total, names, filtered }) {
  const [limit, setLimit] = useState(PAGE);
  const visible = list.slice(0, limit);
  return (
    <section data-category={cat.id}>
      <div className="sticky top-0 z-20 bg-paper has-[[role=dialog]]:z-30" data-sticky-header={cat.id}>
        <div className="flex items-end justify-between gap-4 border-t-[3px] border-ink pb-1 pt-2">
          <h2 className="font-display text-[1.65rem] font-black leading-tight sm:text-3xl">{cat.name}</h2>
          <span className="flex items-center gap-3 pb-1 text-[11px] uppercase tracking-[0.14em] text-ink/50">
            <span data-testid={`count-${cat.id}`}>
              {filtered ? `${fmtNum(list.length)} de ${fmtNum(total)}` : fmtNum(total)} {total === 1 ? "notícia" : "notícias"}
            </span>
            {/* celular: sem cabeçalho de colunas (linhas empilhadas); a legenda de acesso fica aqui */}
            <span className="inline-flex items-center gap-1.5 border-l border-ink/25 pl-3 sm:hidden">
              Acesso <AccessLegend />
            </span>
          </span>
        </div>
        <div className="h-px bg-ink" />
        {list.length > 0 && (
          <table className="hidden w-full table-fixed border-collapse sm:table" role="presentation">
            {COLS}
            <thead>
              <tr className="border-b border-ink/25 text-left text-[10.5px] uppercase tracking-[0.16em] text-ink/50">
                <th className="py-2 pr-4 font-semibold">Notícia</th>
                <th className="py-2 pr-3 font-semibold">Origem</th>
                <th className="py-2 pr-3 font-semibold">Fonte</th>
                <th className="py-2 font-semibold">
                  <span className="inline-flex items-center gap-1.5">
                    Acesso <AccessLegend />
                  </span>
                </th>
              </tr>
            </thead>
          </table>
        )}
      </div>
      {list.length === 0 ? (
        <p className="py-4 text-sm italic text-ink/50">
          {total ? "Nenhuma notícia com os filtros atuais." : "Nenhuma notícia relevante encontrada no período."}
        </p>
      ) : (
        <>
          {/* celular: linhas empilhadas (tabela em bloco, sem larguras de coluna) */}
          <table className="block w-full border-collapse sm:table sm:table-fixed">
            {COLS}
            <thead className="sr-only">
              <tr>
                {[...TH, "Acesso"].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="block sm:table-row-group">
              {visible.map((it) => (
                <tr key={it.url} className="block border-b border-ink/15 py-3 align-top sm:table-row sm:py-0">
                  <td className="block sm:table-cell sm:py-3 sm:pr-6">
                    <a
                      href={it.url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      title={it.title_original || undefined}
                      className="font-display text-[17px] font-semibold leading-snug text-ink decoration-1 underline-offset-[3px] hover:underline"
                    >
                      {it.title}
                    </a>
                    {it.free_alt && (
                      <div className="mt-1 text-[11.5px] text-ink/55" data-free-alt>
                        Alternativa gratuita:{" "}
                        <a
                          href={it.free_alt.url}
                          target="_blank"
                          rel="noopener noreferrer nofollow"
                          title={it.free_alt.title}
                          className="font-semibold text-up underline decoration-up/40 underline-offset-2 hover:decoration-up"
                        >
                          {it.free_alt.source}
                        </a>
                      </div>
                    )}
                  </td>
                  <td className="mt-1.5 inline-block pr-4 text-[12px] text-ink/70 sm:mt-0 sm:table-cell sm:py-3.5 sm:pr-3">
                    <OriginCell it={it} names={names} />
                  </td>
                  <td className="inline-block text-[11px] font-semibold uppercase tracking-[0.1em] text-ink/55 sm:table-cell sm:py-3.5 sm:pr-3">
                    <span className="sm:hidden">· </span>
                    {it.source}
                  </td>
                  <td className="inline-block pl-2 align-middle sm:table-cell sm:py-3 sm:pl-0 sm:align-top">
                    <AccessIcon it={it} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {list.length > limit && (
            <div className="flex flex-wrap items-center justify-center gap-x-6 gap-y-1 border-b border-ink/15 py-3 text-[12px]">
              <span className="text-ink/45">
                {fmtNum(limit)} de {fmtNum(list.length)}
              </span>
              <button type="button" className="font-semibold underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={() => setLimit(limit + PAGE)}>
                mostrar mais {Math.min(PAGE, list.length - limit)}
              </button>
              <button type="button" className="font-semibold underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={() => setLimit(list.length)}>
                mostrar todas
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
