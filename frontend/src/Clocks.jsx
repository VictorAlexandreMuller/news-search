/* Faixa de relógios por fuso + modal com todos os países e territórios (IANA zone.tab, tzdata local).
   Cada país aparece em todos os deslocamentos UTC em que tem território (ex.: Brasil em −5, −4, −3 e −2); a
   caixa de seleção fixa aquele país/fuso na faixa principal. O destaque (borda dourada) é escolhido por fuso.
   Tudo local: Intl + fusos IANA (horário de verão automático), preferências em localStorage. */
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Flag, Globe } from "./flags.jsx";
import { COUNTRY_ZONES, TZ_VERSION } from "./tzcountries.js";

const SP = "America/Sao_Paulo";
const STORE = "ns.clocks.v1";
const UTC = "UTC"; // pseudo-entrada do Marco Zero: só aparece na faixa se nenhum país fixado estiver em UTC±0
const DEFAULTS = {
  pins: ["BR|America/Rio_Branco", "BR|America/Cuiaba", "BR|America/Sao_Paulo", "UTC|UTC", "GB|Europe/London",
    "AO|Africa/Luanda", "ES|Europe/Madrid"],
  highlight: [-300, -240, -180],
};

// Brasil: estados por fuso IANA (zone.tab traz só siglas/inglês). A ordem define a ordem de exibição.
const BR_REGIONS = {
  "America/Rio_Branco": ["Acre"],
  "America/Eirunepe": ["Sudoeste/Oeste do Amazonas"],
  "America/Campo_Grande": ["Mato Grosso do Sul"],
  "America/Cuiaba": ["Mato Grosso"],
  "America/Porto_Velho": ["Rondônia"],
  "America/Boa_Vista": ["Roraima"],
  "America/Manaus": ["Amazonas"],
  "America/Sao_Paulo": ["Distrito Federal", "São Paulo", "Rio de Janeiro", "Minas Gerais", "Espírito Santo", "Goiás",
    "Paraná", "Santa Catarina", "Rio Grande do Sul"],
  "America/Bahia": ["Bahia"],
  "America/Maceio": ["Alagoas", "Sergipe"],
  "America/Recife": ["Pernambuco"],
  "America/Fortaleza": ["Ceará", "Rio Grande do Norte", "Paraíba", "Maranhão", "Piauí"],
  "America/Araguaina": ["Tocantins"],
  "America/Belem": ["Pará", "Amapá"],
  "America/Santarem": ["Pará"],
  "America/Noronha": ["Fernando de Noronha"],
};
const BR_ORDER = Object.keys(BR_REGIONS);

const dayKey = (d, tz) => d.toLocaleDateString("en-CA", { timeZone: tz });
const fold = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

let names;
function countryName(cc) {
  if (cc === UTC) return "UTC";
  try {
    names ||= new Intl.DisplayNames(["pt-BR"], { type: "region" });
    return names.of(cc) || cc;
  } catch {
    return cc;
  }
}

const offsetFmt = {};
/** Deslocamento UTC do fuso no instante, em minutos; null se o navegador não conhece o fuso. */
function offsetMinutes(now, tz) {
  try {
    offsetFmt[tz] ||= new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "shortOffset" });
  } catch {
    return null;
  }
  const v = offsetFmt[tz].formatToParts(now).find((p) => p.type === "timeZoneName")?.value || "GMT";
  const m = v.match(/GMT([+-])(\d{1,2})(?::(\d{2}))?/);
  return m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3] || 0)) : 0;
}

export function offsetText(min) {
  if (!min) return "UTC±0";
  const h = Math.floor(Math.abs(min) / 60);
  const mm = Math.abs(min) % 60;
  return `UTC${min < 0 ? "−" : "+"}${h}${mm ? ":" + String(mm).padStart(2, "0") : ""}`;
}

/** Hora e dia (AAAA-MM-DD) num deslocamento fixo. */
function clockAt(now, off) {
  const d = new Date(now.getTime() + off * 60000);
  return {
    time: d.toLocaleTimeString("pt-BR", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit" }),
    day: d.toISOString().slice(0, 10),
  };
}

function brRegions(zones) {
  const out = [];
  for (const z of [...zones].sort((a, b) => BR_ORDER.indexOf(a) - BR_ORDER.indexOf(b)))
    for (const r of BR_REGIONS[z] || []) if (!out.includes(r)) out.push(r);
  return out;
}

/** Resumo elegante para a faixa: no fuso de Brasília a lista é longa ⇒ "Horário de Brasília · DF e n estados". */
function brSummary(e) {
  if (!e.zones.includes(SP)) return e.regions.join(" · ");
  const states = e.regions.filter((r) => r !== "Distrito Federal").length;
  return `Horário de Brasília · DF e ${states} estados`;
}

/** Todos os países por deslocamento atual: [{off, entries:[{cc, name, zones, notes, regions, key}]}]. */
function buildWorld(now) {
  const map = new Map();
  for (const [cc, tz, note] of [...COUNTRY_ZONES, [UTC, UTC, "Tempo Universal Coordenado"]]) {
    const off = offsetMinutes(now, tz);
    if (off === null) continue;
    const k = `${cc}|${off}`;
    if (!map.has(k)) map.set(k, { cc, off, name: countryName(cc), zones: [], notes: [] });
    const e = map.get(k);
    e.zones.push(tz);
    if (note) e.notes.push(note);
  }
  const groups = new Map();
  for (const e of map.values()) {
    e.regions = e.cc === "BR" ? brRegions(e.zones) : [];
    e.search = fold([e.name, e.cc, ...e.regions].join(" "));
    if (!groups.has(e.off)) groups.set(e.off, []);
    groups.get(e.off).push(e);
  }
  const rank = (e) => (e.cc === "BR" ? 0 : e.cc === UTC ? 2 : 1);
  return [...groups.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([off, entries]) => ({
      off,
      entries: entries.sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, "pt-BR")),
    }));
}

const isPinned = (e, pins) => e.zones.some((z) => pins.has(`${e.cc}|${z}`));

function loadPrefs() {
  try {
    const v = JSON.parse(localStorage.getItem(STORE) || "null");
    if (v && Array.isArray(v.pins) && Array.isArray(v.highlight)) return v;
  } catch {
    /* preferências corrompidas ⇒ padrão */
  }
  return DEFAULTS;
}

export function Clocks() {
  const [now, setNow] = useState(() => new Date());
  const [prefs, setPrefs] = useState(loadPrefs);
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);

  useEffect(() => {
    let t;
    const tick = () => {
      setNow(new Date());
      t = setTimeout(tick, 1000 - (Date.now() % 1000) + 5);
    };
    tick();
    return () => clearTimeout(t);
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(STORE, JSON.stringify(prefs));
    } catch {
      /* armazenamento indisponível */
    }
  }, [prefs]);

  const minute = Math.floor(now.getTime() / 60000);
  const world = useMemo(() => buildWorld(new Date(minute * 60000)), [minute]);
  const pins = useMemo(() => new Set(prefs.pins), [prefs.pins]);
  const highlight = useMemo(() => new Set(prefs.highlight), [prefs.highlight]);

  const togglePin = useCallback(
    (e) =>
      setPrefs((p) => {
        const keys = e.zones.map((z) => `${e.cc}|${z}`);
        const on = keys.some((k) => p.pins.includes(k));
        return { ...p, pins: on ? p.pins.filter((k) => !keys.includes(k)) : [...p.pins, keys[0]] };
      }),
    [],
  );
  const toggleHighlight = useCallback(
    (off) =>
      setPrefs((p) => ({
        ...p,
        highlight: p.highlight.includes(off) ? p.highlight.filter((o) => o !== off) : [...p.highlight, off],
      })),
    [],
  );
  const close = useCallback(() => {
    setOpen(false);
    btnRef.current?.focus();
  }, []);

  // Faixa: só o que está fixado; o Marco Zero ("UTC") só aparece sozinho.
  const strip = world
    .map((g) => {
      let entries = g.entries.filter((e) => isPinned(e, pins));
      if (entries.some((e) => e.cc !== UTC)) entries = entries.filter((e) => e.cc !== UTC);
      return { off: g.off, entries };
    })
    .filter((g) => g.entries.length);
  const ref = dayKey(now, SP);

  return (
    <div className="border-b border-ink/15" role="group" aria-label="Relógios internacionais por fuso horário">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-1.5 px-4 py-1.5 sm:flex-row sm:px-6">
        {strip.length ? (
          <div className="grid flex-1 auto-rows-fr grid-cols-[repeat(auto-fit,minmax(9.5rem,1fr))] gap-1.5">
            {strip.map((g) => (
              <ClockBox key={g.off} g={g} now={now} ref0={ref} hl={highlight.has(g.off)} />
            ))}
          </div>
        ) : (
          <p className="flex flex-1 items-center text-[10.5px] uppercase tracking-[0.12em] text-ink/45">
            Nenhum fuso fixado na faixa · escolha os países em “Fusos”
          </p>
        )}
        <button
          ref={btnRef}
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          aria-expanded={open}
          title="Fusos horários de todos os países: fixar na faixa e escolher o destaque"
          className="flex shrink-0 items-center justify-center gap-1.5 border border-ink/30 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/75 hover:border-ink hover:text-ink sm:w-[4.75rem] sm:flex-col sm:gap-1 sm:px-1"
        >
          <Globe className="h-4 w-4" />
          <span>Fusos</span>
          <span className="sm:hidden">· todos os países</span>
        </button>
      </div>
      {open && (
        <ZonesModal
          world={world}
          now={now}
          ref0={ref}
          pins={pins}
          highlight={highlight}
          onPin={togglePin}
          onHighlight={toggleHighlight}
          onReset={() => setPrefs(DEFAULTS)}
          onClose={close}
        />
      )}
    </div>
  );
}

function DayTag({ day, ref0 }) {
  if (day === ref0) return null;
  return <span className="ml-1 text-[9px] font-normal text-ink/45">{day > ref0 ? "+1 dia" : "−1 dia"}</span>;
}

function ClockBox({ g, now, ref0, hl }) {
  const { time, day } = clockAt(now, g.off);
  const br = g.entries.find((e) => e.cc === "BR");
  const others = g.entries.filter((e) => e.cc !== "BR");
  return (
    <div
      data-clock={offsetText(g.off)}
      className={"min-w-0 px-2.5 py-1.5 " + (hl ? "bg-gold/5 inset-ring-2 inset-ring-gold" : "inset-ring-1 inset-ring-ink/15")}
      title={g.entries.map((e) => `${e.name}${e.regions.length ? ` — ${e.regions.join(", ")}` : ""}`).join("\n")}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-1.5 whitespace-nowrap">
        <span className={"text-[9.5px] font-semibold tracking-wide " + (hl ? "text-gold" : "text-ink/50")}>
          {offsetText(g.off)}
          {!g.off && " (Marco Zero)"}
        </span>
        <span className="text-[13px] font-semibold tabular-nums">
          {time}
          <DayTag day={day} ref0={ref0} />
        </span>
      </div>
      {br && (
        <div className="mt-0.5">
          <span className="inline-flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-[0.08em] text-ink/80">
            <Flag cc="br" />
            Brasil
          </span>
          <p className="mt-0.5 text-[10.5px] leading-snug text-ink/65">{brSummary(br)}</p>
        </div>
      )}
      {others.length > 0 && (
        <ul className="mt-0.5 flex flex-wrap gap-x-2 gap-y-0.5 text-[9.5px] uppercase tracking-[0.08em] text-ink/70">
          {others.map((e) => (
            <li key={e.cc} className="inline-flex min-w-0 items-center gap-1">
              {e.cc === UTC ? <Globe className="h-3 w-3" /> : <Flag cc={e.cc} />}
              <span className="min-w-0 break-words">{e.name}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- modal */

function ZonesModal({ world, now, ref0, pins, highlight, onPin, onHighlight, onReset, onClose }) {
  const [q, setQ] = useState("");
  const inputRef = useRef(null);
  const boxRef = useRef(null);

  useEffect(() => {
    inputRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const key = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      } else if (ev.key === "Tab" && boxRef.current) {
        // foco preso no diálogo
        const f = boxRef.current.querySelectorAll("button, input");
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

  const fq = fold(q.trim());
  const shown = fq ? world.map((g) => ({ ...g, entries: g.entries.filter((e) => e.search.includes(fq)) })).filter((g) => g.entries.length) : world;
  const countries = new Set(world.flatMap((g) => g.entries.map((e) => e.cc)).filter((c) => c !== UTC)).size;
  const pinnedCount = world.reduce((n, g) => n + g.entries.filter((e) => isPinned(e, pins)).length, 0);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-ink/55 p-3 sm:items-center sm:p-6"
      onMouseDown={(ev) => ev.target === ev.currentTarget && onClose()}
    >
      <div
        ref={boxRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="tz-title"
        className="flex max-h-[92vh] w-full max-w-6xl flex-col border border-ink bg-paper shadow-[6px_6px_0_0_rgba(20,20,20,0.85)]"
      >
        <div className="flex items-start justify-between gap-4 border-b-[3px] border-double border-ink px-5 pb-3 pt-4 sm:px-6">
          <div>
            <div className="text-[10.5px] font-semibold uppercase tracking-[0.18em] text-ink/55">
              Relógios · {countries} países e territórios · {world.length} fusos · tzdata {TZ_VERSION}
            </div>
            <h2 id="tz-title" className="mt-1 font-display text-[26px] font-bold leading-tight sm:text-[28px]">
              Fusos horários do mundo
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

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-ink/15 px-5 py-2.5 sm:px-6">
          <input
            ref={inputRef}
            type="search"
            value={q}
            onChange={(ev) => setQ(ev.target.value)}
            placeholder="Filtrar país, território ou estado…"
            aria-label="Filtrar países"
            className="w-full max-w-xs border border-ink/30 bg-paper px-2.5 py-1.5 text-[12.5px] outline-none focus:border-ink"
          />
          <p className="flex-1 text-[11px] leading-snug text-ink/60">
            <span className="font-semibold text-ink/80">Caixa marcada</span> fixa o país na faixa de relógios ·{" "}
            <span className="font-semibold text-ink/80">Destaque</span> aplica a borda dourada ao fuso.
            <span className="ml-1 whitespace-nowrap">{pinnedCount} fixado{pinnedCount === 1 ? "" : "s"}.</span>
          </p>
          <button
            type="button"
            onClick={onReset}
            className="border border-ink/30 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/70 hover:border-ink hover:text-ink"
          >
            Restaurar padrão
          </button>
        </div>

        <div className="overflow-y-auto px-5 pb-5 sm:px-6">
          {shown.length === 0 && <p className="py-8 text-center text-[12.5px] text-ink/55">Nenhum país encontrado.</p>}
          {shown.map((g) => (
            <ZoneSection
              key={g.off}
              g={g}
              now={now}
              ref0={ref0}
              hl={highlight.has(g.off)}
              pins={pins}
              onPin={onPin}
              onHighlight={onHighlight}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

function ZoneSection({ g, now, ref0, hl, pins, onPin, onHighlight }) {
  const { time, day } = clockAt(now, g.off);
  return (
    <section className="border-b border-ink/15 py-3 last:border-b-0" aria-label={offsetText(g.off)}>
      <div className="sticky top-0 z-10 -mx-1 flex flex-wrap items-baseline gap-x-3 gap-y-1 bg-paper px-1 py-1">
        <h3 className={"font-display text-[19px] font-bold " + (hl ? "text-gold" : "")}>
          {offsetText(g.off)}
          {!g.off && <span className="ml-1 text-[14px] font-semibold">(Marco Zero)</span>}
        </h3>
        <span className="text-[14px] font-semibold tabular-nums">
          {time}
          <DayTag day={day} ref0={ref0} />
        </span>
        <span className="text-[10.5px] uppercase tracking-[0.12em] text-ink/45">{g.entries.length}</span>
        <button
          type="button"
          onClick={() => onHighlight(g.off)}
          aria-pressed={hl}
          title="Borda dourada de destaque neste fuso na faixa de relógios"
          className={
            "ml-auto inline-flex items-center gap-1.5 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.14em] " +
            (hl ? "bg-gold/10 text-gold inset-ring-2 inset-ring-gold" : "text-ink/55 inset-ring-1 inset-ring-ink/25 hover:text-ink")
          }
        >
          <span className={"inline-block h-2.5 w-2.5 " + (hl ? "bg-gold" : "inset-ring-1 inset-ring-ink/40")} aria-hidden="true" />
          Destaque
        </button>
      </div>
      <CountryGrid entries={g.entries} pins={pins} onPin={onPin} />
    </section>
  );
}

// A lista não depende do relógio: memo evita re-renderizar ~450 itens a cada segundo.
const CountryGrid = memo(function CountryGrid({ entries, pins, onPin }) {
  return (
    <ul className="mt-1.5 grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
      {entries.map((e) => {
        const on = isPinned(e, pins);
        const tip = [...e.zones, ...e.notes].join(" · ");
        return (
          <li key={e.cc} className={e.regions.length > 3 ? "sm:col-span-2" : ""}>
            <label className="flex cursor-pointer items-start gap-2 py-0.5 text-[12.5px] leading-snug" title={tip}>
              <input type="checkbox" checked={on} onChange={() => onPin(e)} className="mt-[3px] shrink-0 accent-[#141414]" />
              <span className="mt-[3px] shrink-0">{e.cc === UTC ? <Globe className="h-3 w-3" /> : <Flag cc={e.cc} />}</span>
              <span className="min-w-0">
                <span className={on ? "font-semibold" : ""}>{e.cc === UTC ? "UTC — Tempo Universal Coordenado" : e.name}</span>
                {e.regions.length > 0 && <span className="text-ink/60"> — {e.regions.join(", ")}</span>}
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
});
