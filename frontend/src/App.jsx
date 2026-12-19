import { useEffect, useMemo, useRef, useState } from "react";
import { UpdateLayer, VersionLine, useUpdate } from "./Update.jsx";
import { Settings } from "./Settings.jsx";
import { ACCESS, AccessBadge, AccessIcon, AccessLegend } from "./Access.jsx";
import { Flag, Globe } from "./flags.jsx";
import { LAYOUTS, PanelExtras, PanelStrip, PanelTop } from "./Panel.jsx";
import { Marquee } from "./Marquee.jsx";
import { FxMarquee } from "./Currencies.jsx";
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

const PAGE = 50;
const NONE = "__none__";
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
const fmtNum = (n) => n.toLocaleString("pt-BR");
const fmtShort = (iso) =>
  new Date(iso + "T12:00:00").toLocaleDateString("pt-BR", { day: "numeric", month: "short" }).replace(".", "").replace(" de ", " ");
const fmtRange = (a, b) => (a === b ? fmtShort(a) : `${fmtShort(a)} a ${fmtShort(b)}`) + " de " + b.slice(0, 4);
const plural = (n, one, many) => `${fmtNum(n)} ${n === 1 ? one : many}`;
const RESULTS = "#/resultados";
// atalhos de período: últimos n dias contando hoje
const RANGES = [
  [1, "Hoje"],
  [3, "3 dias"],
  [7, "7 dias"],
  [30, "30 dias"],
];

function addDays(iso, n) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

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

const reduceMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const smooth = () => (reduceMotion() ? "auto" : "smooth");
const LAYOUT_KEY = "ns.layout.v1";

/** Mensagens do carregamento: "Aproveite!" (2 s) e o aviso de redirecionamento (6 s), em ciclo de 8 s com fade.
 * Desmontar o componente (fim da pesquisa) interrompe o ciclo na hora. */
const MSGS = [
  ["Aproveite!", 2000],
  ["Você será redirecionado quando a busca terminar.", 6000],
];
function LoadingMessages() {
  const [i, setI] = useState(0);
  const [on, setOn] = useState(true);
  useEffect(() => {
    const fade = reduceMotion() ? 0 : 400;
    const out = setTimeout(() => setOn(false), MSGS[i][1] - fade);
    const next = setTimeout(() => {
      setI((i + 1) % MSGS.length);
      setOn(true);
    }, MSGS[i][1]);
    return () => {
      clearTimeout(out);
      clearTimeout(next);
    };
  }, [i]);
  return (
    <p className="msg-fade mt-2 min-h-[2.5em] text-center font-display text-[15px] italic leading-snug" style={{ opacity: on ? 1 : 0 }}>
      {MSGS[i][0]}
    </p>
  );
}

/** Barra de progresso: percentual real (fontes processadas ÷ total) enquanto as fontes são consultadas; nas etapas
 * sem medida (modelos, GDELT, deduplicação, tradução, links), barra indeterminada. */
function SearchProgress({ job }) {
  const total = job.total || 0;
  const measurable = job.stage === "pesquisando fontes" && total > 0;
  const pct = measurable ? Math.round((100 * job.done) / total) : null;
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between gap-3 text-[11px]">
        <span className="font-semibold uppercase tracking-[0.14em] first-letter:uppercase">{job.stage || "iniciando"}</span>
        {pct != null && <span className="font-display text-[1.35rem] font-black tabular-nums leading-none">{pct}%</span>}
      </div>
      <div
        role="progressbar"
        aria-label="Progresso da pesquisa"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
        aria-valuetext={pct != null ? `${pct}% · ${job.done} de ${total} fontes` : `${job.stage || "iniciando"} (etapa sem medida de progresso)`}
        className="relative h-1.5 w-full overflow-hidden bg-ink/10"
      >
        {pct != null ? (
          <div className="h-full bg-ink transition-[width] duration-500" style={{ width: `${pct}%` }} />
        ) : (
          <div className="bar-indet absolute inset-y-0 w-1/3 bg-ink" />
        )}
      </div>
      <div className="mt-1 text-[11px] tabular-nums text-ink/60">
        {total ? `${fmtNum(job.done)} de ${fmtNum(total)} fontes processadas` : "preparando as fontes…"}
        {pct == null && total > 0 && job.done >= total ? " · etapa final, sem percentual" : ""}
      </div>
    </div>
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
  const [view, setView] = useState("home"); // "home" (painel + pauta) | "results" (tela da busca)
  const [query, setQuery] = useState(null); // parâmetros da última busca enviada (resumo da tela de resultados)
  const [pautaOpen, setPautaOpen] = useState(true); // grupos 1 a 5 abertos; recolhidos durante o carregamento
  const timer = useRef(null);
  const jobId = useRef(null); // pesquisa atual: respostas de pesquisas anteriores/canceladas são ignoradas
  const pending = useRef(null); // rolagem a fazer depois da troca de tela: "results" | "pauta"
  const pautaRef = useRef(null);
  const loadRef = useRef(null);
  const resultsRef = useRef(null);
  const upd = useUpdate();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const navRef = useRef(null);
  // layout da tela inicial: "classico" (três colunas) | "tempo" (tempo em destaque, moedas na tarja)
  const [layout, setLayout] = useState(() => {
    try {
      const v = localStorage.getItem(LAYOUT_KEY);
      return LAYOUTS.some(([id]) => id === v) ? v : "classico";
    } catch {
      return "classico";
    }
  });
  const pickLayout = (v) => {
    setLayout(v);
    try {
      localStorage.setItem(LAYOUT_KEY, v);
    } catch {
      /* armazenamento indisponível: vale só nesta sessão */
    }
  };
  // barra do topo fixa: a altura real (quebra em telas estreitas) vira --nav-h para os elementos fixos e a rolagem
  useEffect(() => {
    const el = navRef.current;
    if (!el || typeof ResizeObserver !== "function") return;
    const set = () => document.documentElement.style.setProperty("--nav-h", `${el.offsetHeight}px`);
    set();
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const wantLast = useRef(false); // #/noticias (aplicativo desktop): abrir a última pesquisa quando o catálogo chegar

  // Duas telas com o histórico do navegador: Buscar abre #/resultados; Voltar retorna ao painel.
  useEffect(() => {
    if ("scrollRestoration" in history) history.scrollRestoration = "manual"; // a rolagem entre telas é nossa
    if (location.hash === RESULTS) history.replaceState(null, "", location.pathname + location.search);
    const onPop = () => setView(location.hash === RESULTS ? "results" : "home");
    // rotas do aplicativo desktop (bandeja, widget, segunda instância): ações, não telas
    const onRoute = () => {
      const h = location.hash;
      if (h !== "#/configuracoes" && h !== "#/noticias" && h !== "#/atualizacao") return;
      history.replaceState(history.state, "", location.pathname + location.search + (view === "results" ? RESULTS : ""));
      if (h === "#/configuracoes") setSettingsOpen(true);
      else if (h === "#/atualizacao") upd.refresh(true);
      else {
        wantLast.current = true;
        setLastTick((n) => n + 1);
      }
    };
    onRoute();
    addEventListener("popstate", onPop);
    addEventListener("hashchange", onRoute);
    return () => {
      removeEventListener("popstate", onPop);
      removeEventListener("hashchange", onRoute);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // troca de tela: vai ao topo e, se pedido, rola suavemente até o início dos resultados ou até a pauta
  useEffect(() => {
    window.scrollTo(0, 0); // em navegadores recentes devolve uma Promise: não pode virar a limpeza do efeito
    const target = pending.current === "results" ? resultsRef : pending.current === "pauta" ? pautaRef : null;
    pending.current = null;
    if (!target) return undefined;
    const raf = requestAnimationFrame(() => target.current?.scrollIntoView({ behavior: smooth(), block: "start" }));
    return () => cancelAnimationFrame(raf);
  }, [view]);
  const goResults = () => {
    if (location.hash !== RESULTS) history.pushState({ ns: "results" }, "", RESULTS);
    setView("results");
  };
  const [lastTick, setLastTick] = useState(0);
  useEffect(() => {
    if (!wantLast.current || !catalog) return;
    wantLast.current = false;
    fetch("/api/search/last")
      .then((r) => r.json())
      .then((j) => {
        if (j.status !== "done" || !j.result) {
          setError("Ainda não há pesquisa concluída para mostrar. Monte a pauta e clique em Pesquisar.");
          return;
        }
        const q = j.query || {};
        clearTimeout(timer.current);
        jobId.current = null;
        setError("");
        setFilters(EMPTY_FILTERS);
        setJob({ ...j, status: "done", cached: true, done: (j.sources || []).length, total: (j.sources || []).length });
        setQuery({ from: q.date_from, to: q.date_to, countries: q.countries || 0, cats: (q.categories || []).length, sources: q.sources || 0, freeOnly: !!q.free_only });
        setUpdatedAt(new Date(j.created_at * 1000));
        pending.current = "results";
        goResults();
      })
      .catch(() => setError("Não foi possível abrir a última pesquisa."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog, lastTick]);

  const goHome = () => {
    if (history.state?.ns === "results") history.back();
    else {
      history.replaceState(null, "", location.pathname + location.search);
      setView("home");
    }
  };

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
      if (jobId.current !== id) return; // cancelada ou substituída por outra pesquisa
      if (j.status === "running") {
        // parciais não são exibidas (a tela de resultados só abre no fim): guarda só o progresso
        setJob({ ...j, result: null });
        timer.current = setTimeout(() => poll(id, j.result ? j.rev : rev), 900);
        return;
      }
      if (j.status === "done" && !j.result) return poll(id); // corrida rara: a revisão final já tinha vindo
      setJob(j);
      if (j.status === "done") {
        setUpdatedAt(new Date());
        const n = j.result.categories.reduce((a, c) => a + c.items.length, 0);
        if (n > 0) {
          setPautaOpen(true); // ao voltar ao painel, a pauta está pronta para editar
          pending.current = "results";
          goResults();
        }
      } else if (j.status === "error") setError("Falha na pesquisa: " + (j.error || "erro desconhecido"));
    } catch {
      if (jobId.current === id) timer.current = setTimeout(() => poll(id, rev), 1500);
    }
  }

  const scrollTo = (ref, block = "start") =>
    requestAnimationFrame(() => requestAnimationFrame(() => ref.current?.scrollIntoView({ behavior: smooth(), block })));

  async function search(e) {
    e.preventDefault();
    clearTimeout(timer.current);
    const seq = {};
    jobId.current = seq;
    setError("");
    setJob({ status: "running", stage: "iniciando", done: 0, total: pickedSources, sources: [] });
    setFilters(EMPTY_FILTERS);
    setQuery({ from, to, countries: countries.length, cats: cats.length, sources: pickedSources, freeOnly });
    setPautaOpen(false);
    scrollTo(pautaRef); // leva ao título "Pauta da busca" (o andamento aparece logo abaixo dele)
    const body = {
      date_from: from,
      date_to: to,
      countries,
      sources: sources.filter((id) => visibleSources.some((s) => s.id === id)),
      categories: cats,
      sort,
      free_only: freeOnly,
    };
    try {
      const r = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const j = await r.json();
      if (jobId.current !== seq) return;
      if (!r.ok) {
        setJob({ status: "error", stage: "", done: 0, total: 0, sources: [] });
        setError(typeof j.detail === "string" ? j.detail : "Parâmetros inválidos.");
        return;
      }
      jobId.current = j.job_id;
      poll(j.job_id);
    } catch {
      if (jobId.current !== seq) return;
      setJob({ status: "error", stage: "", done: 0, total: 0, sources: [] });
      setError("Não foi possível iniciar a pesquisa: o servidor local não respondeu.");
    }
  }

  /** Cancelar: interrompe a pesquisa no servidor, ignora respostas atrasadas e devolve a pauta aberta. */
  function cancelSearch() {
    const id = jobId.current;
    jobId.current = null;
    clearTimeout(timer.current);
    if (typeof id === "string")
      fetch(`/api/search/${id}/cancel`, { method: "POST", headers: { "X-News-Search": "1" } }).catch(() => {});
    setJob(null);
    setError("");
    setPautaOpen(true);
    scrollTo(pautaRef);
  }

  /** Editar: reabre os grupos 1 a 5 com as mesmas seleções (de qualquer tela). */
  function editSearch() {
    setPautaOpen(true);
    if (view === "results") {
      pending.current = "pauta";
      goHome();
    } else scrollTo(pautaRef);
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

  const canSearch = !!catalog && countries.length > 0 && cats.length > 0 && pickedSources > 0 && !running;
  const folded = !pautaOpen && !!job; // grupos recolhidos: carregamento, erro ou busca sem resultados
  const empty = job?.status === "done" && rows.length === 0;
  const range = (n) => {
    setTo(catalog.today);
    setFrom(addDays(catalog.today, 1 - n));
  };

  /* Pauta da busca: coluna fixa à direita no desktop (rolagem própria, botão sempre à vista). Nada é pesquisado até o
     clique em Buscar; aí os grupos 1 a 5 recolhem (seleções preservadas) e só a área de carregamento fica à vista. */
  const pauta = (
    <form
      ref={pautaRef}
      onSubmit={search}
      aria-label="Pauta da busca"
      className="min-w-0 scroll-mt-4 lg:sticky lg:top-[calc(var(--nav-h,0px)+1rem)] lg:col-start-2 lg:row-start-1 lg:flex lg:max-h-[calc(100vh-var(--nav-h,0px)-2rem)] lg:flex-col lg:self-start"
    >
      <div className="bg-ink px-4 pb-3.5 pt-3 text-paper">
        <div className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-gold">Nova busca</div>
        <h2 className="font-display text-[1.75rem] font-black italic leading-tight">Pauta da busca</h2>
        <p className="mt-1 text-[11.5px] leading-snug text-paper/70">
          Defina o período, os países, as editorias e as fontes. Nada é pesquisado até você clicar em Buscar; os
          resultados abrem numa tela própria.
        </p>
      </div>
      <div className="fold-y min-h-0 lg:flex-1" data-collapsed={folded} inert={folded}>
      <div className="flex flex-col">
      <div className="side-scroll min-h-0 flex-1 space-y-4 border-x border-ink/25 px-4 pb-4 pt-3 lg:overflow-y-auto">
        <PickGroup n="01" title="Período">
          <div className="mb-2.5 flex flex-wrap gap-1.5">
            {RANGES.map(([n, label]) => {
              const on = catalog && to === catalog.today && from === addDays(catalog.today, 1 - n);
              return (
                <button
                  key={n}
                  type="button"
                  disabled={!catalog}
                  onClick={() => range(n)}
                  aria-pressed={!!on}
                  className={
                    "border px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.12em] " +
                    (on ? "border-ink bg-ink text-paper" : "border-ink/30 text-ink/70 hover:border-ink hover:text-ink")
                  }
                >
                  {label}
                </button>
              );
            })}
          </div>
          <div className="grid grid-cols-2 gap-4">
            <label className="block min-w-0">
              <span className="mb-0.5 block text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">De</span>
              <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} required className="field" />
            </label>
            <label className="block min-w-0">
              <span className="mb-0.5 block text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">Até</span>
              <input type="date" value={to} min={from || undefined} max={catalog?.today} onChange={(e) => setTo(e.target.value)} required className="field" />
            </label>
          </div>
        </PickGroup>
        <PickGroup
          n="02"
          title="Países de origem"
          note="onde o veículo está sediado"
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
        <PickGroup n="03" title="Editorias" onAll={() => setCats(catalog.categories.map((c) => c.id))} onNone={() => setCats([])}>
          {catalog?.categories.map((c) => (
            <PickRow key={c.id} on={cats.includes(c.id)} onClick={() => toggle(cats, setCats, c.id)}>
              {c.name}
            </PickRow>
          ))}
        </PickGroup>
        <PickGroup n="04" title="Fontes de busca" note={`${pickedSources} de ${visibleSources.length}`} scroll onAll={() => setSources([])} onNone={() => setSources([NONE])}>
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
        <PickGroup n="05" title="Preferências">
          <button
            type="button"
            role="checkbox"
            aria-checked={freeOnly}
            data-testid="free-only"
            onClick={() => setFreeOnly(!freeOnly)}
            className={"flex items-center gap-2 text-left text-[12.5px] " + (freeOnly ? "font-semibold text-ink" : "text-ink/75 hover:text-ink")}
          >
            <Box on={freeOnly} />
            <AccessBadge k="gratuita" />
            Somente notícias gratuitas
          </button>
          <p className="mb-2.5 mt-0.5 pl-[1.375rem] text-[10.5px] leading-snug text-ink/45">
            exclui matérias pagas, limitadas, com cadastro obrigatório ou de acesso indeterminado
          </p>
          <label className="flex items-baseline gap-3">
            <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">Ordenar por</span>
            <select value={sort} onChange={(e) => setSort(e.target.value)} className="field w-auto flex-1">
              <option value="relevance">Relevância</option>
              <option value="date">Publicação</option>
            </select>
          </label>
        </PickGroup>
      </div>
      </div>
      </div>
      <div ref={loadRef} className="scroll-mt-24 border-2 border-ink bg-paper p-3" data-testid="search-box">
        <div className="mb-2 text-[11px] leading-snug text-ink/60">
          {from && to ? <span className="font-semibold text-ink">{fmtRange(from, to)}</span> : "—"} ·{" "}
          {plural(countries.length, "país", "países")} · {plural(cats.length, "editoria", "editorias")} ·{" "}
          {plural(pickedSources, "fonte", "fontes")}
        </div>
        {running ? (
          <div aria-live="polite" data-testid="search-loading">
            <SearchProgress job={job} />
            <LoadingMessages />
            <button
              type="button"
              onClick={cancelSearch}
              className="mt-2 w-full border border-ink/40 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-ink/80 hover:border-ink hover:bg-ink hover:text-paper"
            >
              Cancelar pesquisa
            </button>
          </div>
        ) : folded ? (
          <div role="alert" data-testid="search-problem">
            <p className={"border-l-2 pl-2 text-[12.5px] leading-snug " + (empty ? "border-gold text-ink" : "border-down text-down")}>
              {empty
                ? "Nenhuma notícia encontrada com esses filtros no período. Amplie o período, as editorias ou as fontes."
                : error || "A pesquisa não pôde ser concluída."}
            </p>
            <button
              type="button"
              onClick={editSearch}
              className="mt-2.5 flex w-full items-center justify-between border border-ink bg-ink px-4 py-2 text-[11.5px] font-semibold uppercase tracking-[0.18em] text-paper hover:bg-paper hover:text-ink"
            >
              Editar pesquisa <span aria-hidden="true">↺</span>
            </button>
            {empty && (
              <button type="button" onClick={goResults} className="mt-2 w-full text-left text-[11.5px] font-semibold underline decoration-ink/30 underline-offset-4 hover:decoration-ink">
                Ver a situação de cada fonte →
              </button>
            )}
          </div>
        ) : (
          <>
            <button
              type="submit"
              disabled={!canSearch}
              className="group flex w-full items-center justify-between border border-ink bg-ink px-4 py-2.5 text-[12px] font-semibold uppercase tracking-[0.2em] text-paper hover:bg-paper hover:text-ink disabled:border-ink/25 disabled:bg-transparent disabled:text-ink/30"
            >
              Pesquisar
              <span aria-hidden="true" className="transition-transform group-enabled:group-hover:translate-x-1">→</span>
            </button>
            {error && <p className="mt-2 border-l-2 border-down pl-2 text-[12px] text-down">{error}</p>}
            {job?.status === "done" && rows.length > 0 && (
              <button type="button" onClick={goResults} className="mt-2 w-full text-left text-[11.5px] font-semibold underline decoration-ink/30 underline-offset-4 hover:decoration-ink">
                Ver os resultados da última busca ({fmtNum(rows.length)}) →
              </button>
            )}
          </>
        )}
      </div>
    </form>
  );

  return (
    <div className="min-h-screen bg-paper font-sans text-ink">
      {/* faixa institucional: fixa no topo */}
      <div ref={navRef} className="sticky top-0 z-[45] border-b border-ink/15 bg-paper" data-testid="topbar">
        <div className="mx-auto flex max-w-[2000px] flex-wrap items-center justify-between gap-x-6 gap-y-1 px-4 py-1.5 text-[10.5px] uppercase tracking-[0.14em] text-ink/60 sm:px-6">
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
            {view === "home" && (
              <span className="inline-flex items-center gap-1.5" role="group" aria-label="Layout do painel">
                <span className="text-ink/40">Layout</span>
                {LAYOUTS.map(([id, name]) => (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={layout === id}
                    onClick={() => pickLayout(id)}
                    className={"px-1.5 uppercase tracking-[0.14em] " + (layout === id ? "bg-ink text-paper" : "hover:text-ink hover:underline")}
                  >
                    {name}
                  </button>
                ))}
              </span>
            )}
            <button type="button" onClick={() => setSettingsOpen(true)} className="uppercase tracking-[0.14em] underline-offset-2 hover:text-ink hover:underline">
              Configurações
            </button>
          </span>
        </div>
      </div>

      <div className="mx-auto max-w-[2000px] px-4 sm:px-6">
        {view === "home" ? (
          <>
            {/* tarja (sobre o News Search ou, no layout "tempo", as moedas) + nome centralizado, painéis do layout
                escolhido e, abaixo, a agenda ao lado da pauta */}
            <header className="border-b-[3px] border-double border-ink pb-4 pt-4 text-center sm:pb-5 sm:pt-5">
              {layout === "tempo" ? (
                <FxMarquee />
              ) : (
                <Marquee
                  items={[
                    "Inteligência jornalística",
                    catalog
                      ? `Notícias de ${plural(catalog.sources.length, "veículo", "veículos")} de ${plural(catalog.countries.length, "país", "países")}, organizadas em ${plural(catalog.categories.length, "editoria", "editorias")}`
                      : "Busca internacional de notícias",
                    "Títulos e links dos próprios veículos · sem resumos nem conteúdo gerado",
                  ]}
                />
              )}
              <h1 className="mt-5 font-display text-[clamp(2.4rem,9vw,5.6rem)] font-black leading-[0.95] tracking-[-0.01em] sm:mt-7">
                News Search
              </h1>
            </header>
            <div className="mt-6">
              <PanelTop layout={layout} />
            </div>
            <div className="mt-10 grid grid-cols-1 gap-x-10 gap-y-10 lg:grid-cols-[minmax(0,1fr)_22.5rem]">
              {pauta}
              <main className="min-w-0 lg:col-start-1 lg:row-start-1">
                <PanelExtras />
              </main>
            </div>
          </>
        ) : (
          <>
            {/* tela da busca: nome no topo, resumo do que foi pedido e o painel reduzido a uma linha */}
            <header className="flex flex-wrap items-end gap-x-8 gap-y-2 border-b-[3px] border-double border-ink pb-3 pt-5">
              <button
                type="button"
                onClick={goHome}
                title="Voltar ao painel"
                className="font-display text-[clamp(2rem,6vw,2.9rem)] font-black leading-[0.9] tracking-[-0.02em] hover:text-ink/70"
              >
                News Search
              </button>
              {query && (
                <p className="min-w-0 flex-1 pb-1 text-[12px] leading-snug text-ink/60" data-testid="query-summary">
                  <span className="mr-1 text-[9.5px] font-semibold uppercase tracking-[0.2em] text-ink/40">Busca</span>
                  <span className="font-semibold text-ink">{query.from && query.to ? fmtRange(query.from, query.to) : "período não registrado"}</span> · {plural(query.countries, "país", "países")} ·{" "}
                  {plural(query.cats, "editoria", "editorias")} · {plural(query.sources, "fonte", "fontes")}
                  {query.freeOnly && " · somente gratuitas"}
                </p>
              )}
              <button
                type="button"
                onClick={editSearch}
                className="mb-1 border border-ink px-4 py-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] hover:bg-ink hover:text-paper"
              >
                ↺ Editar pesquisa
              </button>
            </header>
            <PanelStrip />

            {!job ? (
              <p className="py-16 text-center text-sm text-ink/55">
                Nenhuma busca nesta sessão.{" "}
                <button type="button" onClick={goHome} className="font-semibold underline underline-offset-4">
                  Voltar ao painel
                </button>
              </p>
            ) : (
              <div ref={resultsRef} className="mt-6 grid scroll-mt-0 grid-cols-1 gap-6 sm:mt-8 lg:grid-cols-[16.5rem_minmax(0,1fr)] lg:gap-x-10" data-testid="results">
                {/* coluna lateral: status da pesquisa + filtros dinâmicos (fixa no desktop) */}
                <aside
                  className="side-scroll min-w-0 space-y-4 lg:sticky lg:top-[calc(var(--nav-h,0px)+1rem)] lg:max-h-[calc(100vh-var(--nav-h,0px)-2rem)] lg:self-start lg:overflow-y-auto"
                  aria-label="Status e filtros dos resultados"
                >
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
                  {result && (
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
                  )}
                </aside>

                <div className="min-w-0">
                  {error && <p className="mb-6 border-l-2 border-down pl-3 text-sm text-down">{error}</p>}
                  {result && (
                    <main className="space-y-12">
                      {result.categories.map((cat) => {
                        const list = byCatShown[cat.id] || [];
                        if (filters.category instanceof Set && !filters.category.has(cat.id)) return null;
                        return (
                          <CategoryTable key={cat.id} cat={cat} list={list} total={byCatAll[cat.id] || 0} names={names} filtered={filtered} />
                        );
                      })}
                    </main>
                  )}
                </div>
              </div>
            )}
          </>
        )}

        <footer className="mt-16 border-t-[3px] border-double border-ink py-4 text-center text-[10.5px] uppercase tracking-[0.16em] text-ink/45">
          News Search · títulos e links dos próprios veículos · sem resumos nem conteúdo gerado
          <VersionLine u={upd} version={catalog?.version} onSettings={() => setSettingsOpen(true)} />
        </footer>
        {settingsOpen && <Settings u={upd} onClose={() => setSettingsOpen(false)} />}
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
function PickGroup({ n, title, note, onAll, onNone, scroll, children }) {
  return (
    <fieldset className="min-w-0 border-t border-ink pt-2">
      <legend className="sr-only">{title}</legend>
      <div className="mb-1.5 flex flex-wrap items-baseline gap-x-2 gap-y-1" aria-hidden="true">
        {n && <span className="font-display text-[13px] font-black text-gold lining-nums">{n}</span>}
        <span className="font-display text-[15px] font-bold">{title}</span>
        {note && <span className="text-[10.5px] text-ink/45">{note}</span>}
        {onAll && (
          <span className="ml-auto flex gap-3 text-[11px]">
            <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={onAll}>
              todos
            </button>
            <button type="button" className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink" onClick={onNone}>
              limpar
            </button>
          </span>
        )}
      </div>
      <div className={scroll ? "side-scroll max-h-56 overflow-y-auto pr-1" : ""}>{children}</div>
    </fieldset>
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
      <div className="sticky top-[var(--nav-h,0px)] z-20 bg-paper has-[[role=dialog]]:z-30" data-sticky-header={cat.id}>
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
