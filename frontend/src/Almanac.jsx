/* Painéis editoriais: relógios internacionais, previsão do tempo, agenda de datas comemorativas e Google Doodles.
   Os dados externos vêm só do servidor local (/api/weather, /api/agenda, /api/doodles), carregados depois da
   interface, com atualização periódica; falha de um painel não afeta os demais nem a pesquisa. */
import { useEffect, useState } from "react";
import { Flag, Globe } from "./flags.jsx";

const SP = "America/Sao_Paulo";
const CLOCKS = [
  { label: "Brasília", tz: "America/Sao_Paulo", cc: "br" },
  { label: "Mato Grosso", sub: "Cuiabá", tz: "America/Cuiaba", cc: "br" },
  { label: "UTC", tz: "UTC" },
  { label: "Angola", sub: "Luanda", tz: "Africa/Luanda", cc: "ao" },
  { label: "Espanha", sub: "Madri", tz: "Europe/Madrid", cc: "es" },
];
const LINK = { target: "_blank", rel: "noopener noreferrer nofollow" };
const WEATHER_CITY_KEY = "ns.weatherCity";

const dayKey = (d, tz) => d.toLocaleDateString("en-CA", { timeZone: tz }); // AAAA-MM-DD no fuso
const fmtDM = (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7);
const fmtDMY = (iso) => iso.split("-").reverse().join("/");
const weekday = (iso) =>
  new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { weekday: "short", timeZone: "UTC" }).replace(".", "");
const stamp = (iso) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: SP }) : "—";
let countryNames;
const countryName = (cc) => {
  try {
    countryNames ||= new Intl.DisplayNames(["pt-BR"], { type: "region" });
    return countryNames.of(cc) || cc;
  } catch {
    return cc;
  }
};

const WIDE = "(min-width: 1280px)";
function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  useEffect(() => {
    const mq = window.matchMedia(WIDE);
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return wide;
}

/** Busca periódica de um painel; mantém o último dado válido se a atualização falhar. */
function usePanel(url, everyMs) {
  const [state, setState] = useState({ data: null, failed: false });
  useEffect(() => {
    if (!url) return undefined;
    let t;
    let alive = true;
    const load = () =>
      fetch(url)
        .then((r) => (r.ok ? r.json() : Promise.reject()))
        .then((d) => alive && setState({ data: d, failed: false }))
        .catch(() => alive && setState((s) => ({ ...s, failed: true })))
        .finally(() => alive && (t = setTimeout(load, everyMs)));
    load();
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [url, everyMs]);
  return state;
}

/* ---------------------------------------------------------------- relógios */

function offsetLabel(now, tz) {
  if (tz === "UTC") return "UTC±0";
  const part = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "shortOffset" })
    .formatToParts(now)
    .find((p) => p.type === "timeZoneName");
  return (part?.value || "GMT").replace("GMT", "UTC").replace("-", "−").replace(/^UTC$/, "UTC±0");
}

/** Faixa de relógios digitais (fusos IANA via Intl: horário de verão automático, sem serviço externo). */
export function Clocks() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    let t;
    const tick = () => {
      setNow(new Date());
      t = setTimeout(tick, 1000 - (Date.now() % 1000) + 5);
    };
    tick();
    return () => clearTimeout(t);
  }, []);
  const ref = dayKey(now, SP);
  return (
    <div className="border-b border-ink/15" role="group" aria-label="Relógios internacionais">
      <div className="mx-auto grid max-w-[1440px] grid-cols-2 gap-x-4 px-4 sm:gap-x-6 sm:px-6 md:grid-cols-3 xl:grid-cols-5 xl:gap-x-0">
        {CLOCKS.map((c, i) => {
          const time = now.toLocaleTimeString("pt-BR", { timeZone: c.tz, hour: "2-digit", minute: "2-digit", second: "2-digit" });
          const day = dayKey(now, c.tz);
          return (
            <div
              key={c.label}
              data-clock={c.tz}
              className={"flex items-center justify-between gap-2 border-ink/15 py-1.5 xl:px-3 " + (i ? "xl:border-l" : "xl:pl-0")}
              title={`${c.label}${c.sub ? ` (${c.sub})` : ""} · ${c.tz} · ${offsetLabel(now, c.tz)}`}
            >
              <span className="inline-flex min-w-0 items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-ink/60">
                {c.cc ? <Flag cc={c.cc} /> : <Globe className="h-3 w-3" />}
                <span className="truncate">
                  <span className="font-semibold text-ink/80">{c.label}</span>
                  {c.sub && <span className="hidden xl:inline"> · {c.sub}</span>}
                </span>
              </span>
              <span className="flex items-baseline gap-1.5 whitespace-nowrap">
                <span className="text-[13px] font-semibold tabular-nums">{time}</span>
                <span className="hidden text-[9.5px] tracking-wide text-ink/45 sm:inline">
                  {offsetLabel(now, c.tz)}
                  {day !== ref ? ` · ${day > ref ? "+1 dia" : "−1 dia"}` : ""}
                </span>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- tempo */

// Códigos WMO (Open-Meteo) → descrição e ícone
function wmo(code) {
  const c = Number(code);
  if (c === 0) return ["Céu limpo", "sun"];
  if (c === 1) return ["Predomínio de sol", "partly"];
  if (c === 2) return ["Parcialmente nublado", "partly"];
  if (c === 3) return ["Nublado", "cloud"];
  if (c === 45 || c === 48) return ["Nevoeiro", "fog"];
  if (c >= 51 && c <= 55) return ["Garoa", "drizzle"];
  if (c === 56 || c === 57) return ["Garoa congelante", "drizzle"];
  if (c === 61) return ["Chuva fraca", "rain"];
  if (c === 63) return ["Chuva moderada", "rain"];
  if (c === 65) return ["Chuva forte", "rain"];
  if (c === 66 || c === 67) return ["Chuva congelante", "rain"];
  if (c >= 71 && c <= 77) return ["Neve", "snow"];
  if (c >= 80 && c <= 82) return [c === 82 ? "Pancadas fortes de chuva" : "Pancadas de chuva", "rain"];
  if (c === 85 || c === 86) return ["Pancadas de neve", "snow"];
  if (c >= 95) return [c === 95 ? "Trovoadas" : "Trovoadas com granizo", "storm"];
  return ["Condição não informada", "cloud"];
}

const CLOUD = "M6.5 17.5h10a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.6-1.2A4 4 0 0 0 6.5 17.5z";
function WeatherIcon({ kind }) {
  const s = { fill: "none", stroke: "currentColor", strokeWidth: 1.4, strokeLinecap: "square" };
  const sun = (cx, cy, r) => (
    <g {...s}>
      <circle cx={cx} cy={cy} r={r} />
      {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
        const k = (a * Math.PI) / 180;
        return <line key={a} x1={cx + Math.cos(k) * (r + 2)} y1={cy + Math.sin(k) * (r + 2)} x2={cx + Math.cos(k) * (r + 3.6)} y2={cy + Math.sin(k) * (r + 3.6)} />;
      })}
    </g>
  );
  const drops = (n, len) => (
    <g {...s}>
      {[8, 12, 16].slice(0, n).map((x) => (
        <line key={x} x1={x} y1="19.5" x2={x - 1} y2={19.5 + len} />
      ))}
    </g>
  );
  return (
    <svg viewBox="0 0 24 24" className="h-8 w-8 text-ink" aria-hidden="true">
      {kind === "sun" && sun(12, 12, 4.2)}
      {kind === "partly" && (
        <>
          {sun(9, 9, 3)}
          <path d="M8.5 19h9a3 3 0 0 0 .3-6 4.3 4.3 0 0 0-8.2-1A3.5 3.5 0 0 0 8.5 19z" fill="var(--color-paper)" {...s} />
        </>
      )}
      {["cloud", "drizzle", "rain", "snow", "storm"].includes(kind) && <path d={kind === "cloud" ? "M6.5 18.5h10a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.6-1.2A4 4 0 0 0 6.5 18.5z" : CLOUD} {...s} />}
      {kind === "drizzle" && drops(3, 1.5)}
      {kind === "rain" && drops(3, 3)}
      {kind === "snow" && (
        <g fill="currentColor">
          {[8, 12, 16].map((x, i) => (
            <rect key={x} x={x - 0.8} y={i % 2 ? 21 : 19.6} width="1.6" height="1.6" />
          ))}
        </g>
      )}
      {kind === "storm" && <path d="M12.5 17.5l-2 3.2h2.6l-1.6 2.8" {...s} />}
      {kind === "fog" && (
        <g {...s}>
          <line x1="4" y1="9" x2="20" y2="9" />
          <line x1="6" y1="13" x2="18" y2="13" />
          <line x1="4" y1="17" x2="20" y2="17" />
        </g>
      )}
    </svg>
  );
}

function Drop() {
  return (
    <svg viewBox="0 0 10 12" className="inline-block h-2.5 w-2" aria-hidden="true">
      <path d="M5 1L1.8 6.6A3.3 3.3 0 1 0 8.2 6.6z" fill="none" stroke="currentColor" strokeWidth="1.2" />
    </svg>
  );
}

function PanelHead({ title, sub, children }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b border-ink/20 py-2">
      <span className="font-display text-[17px] font-bold italic">{title}</span>
      {sub && <span className="text-[10px] uppercase tracking-[0.15em] text-ink/50">{sub}</span>}
      {children}
    </div>
  );
}

function Note({ children }) {
  return <div className="border-t border-ink/20 py-2 text-[10px] leading-snug tracking-wide text-ink/45">{children}</div>;
}

function Weather() {
  const [city, setCity] = useState(() => {
    try {
      return localStorage.getItem(WEATHER_CITY_KEY) || "";
    } catch {
      return "";
    }
  });
  const { data, failed } = usePanel(`/api/weather${city ? `?city=${encodeURIComponent(city)}` : ""}`, 30 * 60 * 1000);
  const pick = (v) => {
    setCity(v);
    try {
      localStorage.setItem(WEATHER_CITY_KEY, v);
    } catch {
      /* armazenamento indisponível */
    }
  };
  const days = data?.days || [];
  const today = days[0]?.date;
  return (
    <section aria-label="Previsão do tempo" data-panel="weather" className="border-y-2 border-ink">
      <PanelHead title="Tempo" sub="3 dias">
        {data?.cities && (
          <select
            aria-label="Cidade da previsão"
            value={data.city?.id || city}
            onChange={(e) => pick(e.target.value)}
            className="field ml-auto w-auto max-w-[9.5rem] cursor-pointer py-0 text-[12px]"
          >
            {data.cities.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}
      </PanelHead>
      {!days.length ? (
        <p className="py-3 text-xs text-ink/50">
          {failed || data?.error ? "Previsão indisponível no momento (fonte não respondeu)." : "Carregando previsão…"}
        </p>
      ) : (
        <div className="grid grid-cols-3 divide-x divide-ink/15 py-2.5">
          {days.map((d) => {
            const [desc, icon] = wmo(d.code);
            return (
              <div key={d.date} className="flex flex-col items-center gap-1 px-1 text-center" title={desc}>
                <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-ink/70">
                  {d.date === today ? "Hoje" : weekday(d.date)}
                  <span className="ml-1 font-normal text-ink/45">{fmtDM(d.date)}</span>
                </span>
                <WeatherIcon kind={icon} />
                <span className="text-[9.5px] leading-tight text-ink/55">{desc}</span>
                <span className="whitespace-nowrap text-[13px] tabular-nums">
                  <span className="font-semibold">{d.tmax != null ? Math.round(d.tmax) + "°" : "—"}</span>
                  <span className="text-ink/45"> / {d.tmin != null ? Math.round(d.tmin) + "°" : "—"}</span>
                </span>
                <span className="inline-flex items-center gap-1 text-[10.5px] tabular-nums text-ink/60" title="Probabilidade máxima de chuva no dia">
                  <Drop /> {d.rain_pct != null ? `${d.rain_pct}%` : "—"}
                </span>
              </div>
            );
          })}
        </div>
      )}
      {data?.source && (
        <Note>
          Fonte:{" "}
          <a href={data.source_url} {...LINK} className="underline decoration-ink/25 underline-offset-2">
            {data.source}
          </a>{" "}
          · {data.city?.name} · atualizado em {stamp(data.fetched_at)}
          {data.stale ? " · fonte indisponível agora: última previsão obtida" : ""}
        </Note>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- agenda */

const KIND = {
  feriado: "Feriado nacional",
  folga: "Folga federal",
  ponte: "Ponte",
  ponto_facultativo: "Ponto facultativo",
  celebracao: "Data nacional",
};
const ORG = { WHO: "OMS", ITU: "UIT", UNEP: "PNUMA", UNESCO: "UNESCO", FAO: "FAO", ONU: "ONU", IMO: "OMI", WMO: "OMM", ILO: "OIT" };
const orgLabel = (o) => ORG[o] || o;

function Tag({ children, strong }) {
  return (
    <span
      className={
        "inline-block border px-1 py-px text-[8.5px] font-semibold uppercase leading-none tracking-[0.12em] " +
        (strong ? "border-ink bg-ink text-paper" : "border-ink/35 text-ink/65")
      }
    >
      {children}
    </span>
  );
}

function Agenda() {
  const { data, failed } = usePanel("/api/agenda", 60 * 60 * 1000);
  const events = data?.events || [];
  const days = data?.start ? Array.from({ length: data.days }, (_, i) => {
    const d = new Date(data.start + "T12:00:00Z");
    d.setUTCDate(d.getUTCDate() + i);
    return d.toISOString().slice(0, 10);
  }) : [];
  return (
    <section aria-label="Agenda de datas comemorativas" data-panel="agenda" className="border-y-2 border-ink">
      <PanelHead title="Agenda" sub="hoje e próximos 6 dias" />
      {!data?.start ? (
        <p className="py-3 text-xs text-ink/50">{failed || data?.error ? "Agenda indisponível no momento." : "Carregando agenda…"}</p>
      ) : (
        days.map((day, i) => {
          const list = events.filter((e) => e.date === day);
          return (
            <div key={day} data-day={day} className="border-b border-ink/15 py-1.5 last:border-b-0">
              <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ink/70">
                {i === 0 ? "Hoje" : i === 1 ? "Amanhã" : weekday(day)}
                <span className="ml-1.5 font-normal text-ink/45">{fmtDM(day)}</span>
              </div>
              {!list.length ? (
                <div className="py-0.5 text-[11px] italic text-ink/35">Sem datas oficiais</div>
              ) : (
                <ul className="mt-0.5 space-y-1">
                  {list.map((e) => (
                    <li key={e.kind + e.name + (e.country || "")} className="text-[12px] leading-snug">
                      <span className="mr-1.5 inline-flex translate-y-[-1px] items-center gap-1 align-middle">
                        {e.country ? <Flag cc={e.country} title={e.org} /> : <Globe className="h-3 w-3" />}
                        <Tag strong={e.kind === "feriado" || e.kind === "folga"}>{e.country ? KIND[e.kind] || e.kind : orgLabel(e.org)}</Tag>
                      </span>
                      <a
                        href={e.url}
                        {...LINK}
                        className={"hover:underline " + (e.name_source === "original" ? "italic" : "")}
                        title={
                          e.scope === "nacional"
                            ? `${e.org} · ${e.source}${e.note ? ` · ${e.note}` : ""}`
                            : e.name_source === "original"
                              ? "Nome oficial em inglês (sem versão oficial em português da ONU)"
                              : `${e.original} · lista oficial da ONU`
                        }
                      >
                        {e.name}
                      </a>
                      {e.end && <span className="text-[10.5px] text-ink/45"> · {fmtDM(e.start)} a {fmtDM(e.end)}</span>}
                      {e.note && <span className="text-[10.5px] text-ink/45"> · {e.note}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })
      )}
      {data?.start && (
        <Note>
          Datas confirmadas em fontes oficiais:{" "}
          <a href={data.sources?.onu} {...LINK} className="underline decoration-ink/25 underline-offset-2">
            lista de dias internacionais da ONU
          </a>{" "}
          (inclui UNESCO, OMS, FAO…), nomes em português da{" "}
          <a href={data.sources?.unric} {...LINK} className="underline decoration-ink/25 underline-offset-2">
            UNRIC
          </a>{" "}
          e legislações de Brasil, Angola, Espanha e EUA (passe o mouse para ver a lei). Atualizado em {stamp(data.fetched_at)}
          {Object.keys(data.errors || {}).length ? " · fonte da ONU indisponível agora: só datas nacionais" : ""}
          {data.stale ? " · fontes indisponíveis agora: última agenda obtida" : ""}
        </Note>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- Doodles */

const PRIORITY = ["BR", "AO", "ES", "US"];

function Countries({ list }) {
  if (!list.length) return <span className="italic text-ink/40">países não informados</span>;
  const sorted = [...list].sort((a, b) => {
    const pa = PRIORITY.indexOf(a), pb = PRIORITY.indexOf(b);
    return (pa < 0 ? 9 : pa) - (pb < 0 ? 9 : pb) || countryName(a).localeCompare(countryName(b), "pt-BR");
  });
  const names = sorted.map(countryName);
  if (list.length > 6) {
    const shown = sorted.filter((c) => PRIORITY.includes(c));
    return (
      <span className="inline-flex flex-wrap items-center gap-1" title={names.join(", ")}>
        {shown.map((c) => (
          <Flag key={c} cc={c} title={countryName(c)} />
        ))}
        <span>{list.length} países</span>
      </span>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
      {sorted.map((c, i) => (
        <span key={c} className="inline-flex items-center gap-1">
          <Flag cc={c} /> {names[i]}
        </span>
      ))}
    </span>
  );
}

function DoodleItem({ d }) {
  return (
    <li data-doodle={d.status} className="border-b border-ink/15 py-1.5 last:border-b-0">
      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-ink/55">
        <Tag strong={d.status !== "publicado"}>{d.status === "anunciado" ? "Anunciado" : d.status === "hoje" ? "Publicado hoje" : "Publicado"}</Tag>
        <span className="tabular-nums">{d.date ? fmtDMY(d.date) : "data não informada"}</span>
      </div>
      <a href={d.url} {...LINK} className="mt-0.5 block font-display text-[14px] font-bold leading-snug hover:underline">
        {d.title}
      </a>
      <div className="mt-0.5 text-[10.5px] text-ink/60">
        <Countries list={d.countries} />
      </div>
    </li>
  );
}

function Doodles() {
  const { data, failed } = usePanel("/api/doodles", 3 * 60 * 60 * 1000);
  const items = (data?.items || []).filter((d) => d.status !== "anunciado");
  const upcoming = data?.upcoming || [];
  return (
    <section aria-label="Google Doodles" data-panel="doodles" className="border-y-2 border-ink">
      <PanelHead title="Google Doodles" sub="oficiais" />
      {!data?.items ? (
        <p className="py-3 text-xs text-ink/50">{failed || data?.error ? "Doodles indisponíveis no momento." : "Carregando Doodles…"}</p>
      ) : (
        <>
          <div className="pt-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/60">Publicados recentemente</div>
          <ul>
            {items.map((d) => (
              <DoodleItem key={d.url} d={d} />
            ))}
          </ul>
          <div className="border-t border-ink/30 pt-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/60">
            Futuros anunciados oficialmente
          </div>
          {upcoming.length ? (
            <ul>
              {upcoming.map((d) => (
                <DoodleItem key={d.url} d={d} />
              ))}
            </ul>
          ) : (
            <p className="pb-2 pt-0.5 text-[11px] italic text-ink/45">Nenhum anunciado: o Google não publica calendário de Doodles futuros.</p>
          )}
        </>
      )}
      {data?.items && (
        <Note>
          Fonte:{" "}
          <a href={data.source} {...LINK} className="underline decoration-ink/25 underline-offset-2">
            doodles.google
          </a>{" "}
          (página oficial: título, data de lançamento e países de exibição). Imagens não reproduzidas: abra o link oficial.
          Atualizado em {stamp(data.fetched_at)}
          {data.stale ? " · fonte indisponível agora: última lista obtida" : ""}
        </Note>
      )}
    </section>
  );
}

/** Tempo, agenda e Doodles: na coluna direita (≥ 1280 px; `part` "top" = tempo acima do câmbio, "bottom" = agenda
    e Doodles abaixo dele) ou em grade recolhível nas telas menores. */
export function AlmanacPanels({ compact = false, part = "bottom" }) {
  // só a variante visível é montada (evita buscas duplicadas entre a coluna direita e a grade compacta)
  const wide = useWide();
  if (wide === compact) return null;
  if (compact) {
    return (
      <details className="group border-b border-ink" data-almanac="compact">
        <summary className="flex cursor-pointer list-none items-baseline gap-2 py-2">
          <span className="font-display text-[17px] font-bold italic">Tempo, agenda e Doodles</span>
          <span className="ml-auto text-[11px] font-semibold uppercase tracking-[0.14em]">
            <span className="group-open:hidden">Mostrar +</span>
            <span className="hidden group-open:inline">Ocultar −</span>
          </span>
        </summary>
        <div className="grid gap-x-6 gap-y-4 pb-4 md:grid-cols-3">
          <Weather />
          <Agenda />
          <Doodles />
        </div>
      </details>
    );
  }
  return part === "top" ? (
    <div className="mb-6">
      <Weather />
    </div>
  ) : (
    <div className="mt-6 space-y-6">
      <Agenda />
      <Doodles />
    </div>
  );
}
