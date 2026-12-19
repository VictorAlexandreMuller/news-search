/* Painéis editoriais da tela inicial (Tempo, Agenda, Google Doodles) e o resumo de uma linha da tela de resultados.
   Os dados externos vêm só do servidor local (/api/weather, /api/agenda, /api/doodles), carregados depois da
   interface, com atualização periódica; falha de um painel não afeta os demais nem a pesquisa. */
import { useEffect, useRef, useState } from "react";
import { Tick } from "./Dialog.jsx";
import { Flag, Globe } from "./flags.jsx";

const SP = "America/Sao_Paulo";
const LINK = { target: "_blank", rel: "noopener noreferrer nofollow" };
// v2: padrão passou a Itu - SP; escolhas salvas antes (padrão Brasília) são descartadas uma vez
const WEATHER_CITY_KEY = "ns.weatherCity.v2";

const fmtDM = (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7);
const weekday = (iso) =>
  new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { weekday: "short", timeZone: "UTC" }).replace(".", "");
const weekdayLong = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { weekday: "long", timeZone: "UTC" });
const monthShort = (iso) =>
  new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { month: "short", timeZone: "UTC" }).replace(".", "");
const monthLong = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { month: "long", timeZone: "UTC" });
const stamp = (iso) =>
  iso ? new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: SP }) : "—";
const todaySP = () => new Date().toLocaleDateString("en-CA", { timeZone: SP });
const daysBetween = (a, b) => Math.round((Date.parse(b + "T12:00:00Z") - Date.parse(a + "T12:00:00Z")) / 86400000);
let countryNames;
const countryName = (cc) => {
  try {
    countryNames ||= new Intl.DisplayNames(["pt-BR"], { type: "region" });
    return countryNames.of(cc) || cc;
  } catch {
    return cc;
  }
};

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
function WeatherIcon({ kind, className = "h-8 w-8 text-ink" }) {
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
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      {kind === "sun" && sun(12, 12, 4.2)}
      {kind === "partly" && (
        <>
          {sun(9, 9, 3)}
          <path d="M8.5 19h9a3 3 0 0 0 .3-6 4.3 4.3 0 0 0-8.2-1A3.5 3.5 0 0 0 8.5 19z" fill="var(--wi-fill, var(--color-paper))" {...s} />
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

function Note({ children }) {
  return <div className="mt-3 border-t border-ink/15 pt-2 text-[10px] leading-snug tracking-wide text-ink/45">{children}</div>;
}

const linkCls = "underline decoration-ink/25 underline-offset-2 hover:decoration-ink";

function useWeather() {
  const [city, setCity] = useState(() => {
    try {
      return localStorage.getItem(WEATHER_CITY_KEY) || "";
    } catch {
      return "";
    }
  });
  const panel = usePanel(`/api/weather${city ? `?city=${encodeURIComponent(city)}` : ""}`, 30 * 60 * 1000);
  const pick = (v) => {
    setCity(v);
    try {
      localStorage.setItem(WEATHER_CITY_KEY, v);
    } catch {
      /* armazenamento indisponível */
    }
  };
  return { ...panel, city, pick };
}

/* Wallpapers (public/clima, manifest.json): código WMO da Open-Meteo + dia/noite → paisagem. Só há paisagens noturnas
   de chuva e tempestade; céu limpo, nuvens, nevoeiro ou neve à noite, neve de dia e código ausente ⇒ fundo neutro
   (ausência de dado nunca vira "céu aberto"). kind "now" = condição atual; "day" = resumo do dia (o código diário da
   Open-Meteo é o tempo mais severo do dia: nublado ⇒ "muitas nuvens", trovoada ⇒ "sol e temporal"). */
export function weatherArt(code, night, kind) {
  if (code == null || code === "" || Number.isNaN(Number(code))) return null;
  const c = Number(code);
  if (night) {
    if ([51, 53, 55, 56, 57, 61, 80].includes(c)) return "noite-chuva-isolada";
    if ([63, 65, 66, 67, 81, 82].includes(c)) return "noite-nublada-chuva";
    if (c >= 95 && c <= 99) return "noite-tempestade";
    return null;
  }
  if (c === 0) return "ceu-claro";
  if (c === 1) return "poucas-nuvens";
  if (c === 2) return "parcialmente-nublado";
  if (c === 3) return kind === "now" ? "encoberto" : "muitas-nuvens";
  if (c === 45 || c === 48) return "nevoeiro-abrindo";
  if (c >= 51 && c <= 57) return "chuvisco";
  if (c >= 61 && c <= 67) return "chuva";
  if (c === 80) return "sol-chuva-passageira";
  if (c === 81 || c === 82) return "nuvens-pancadas";
  if (c >= 95 && c <= 99) return kind === "now" ? "tempestade" : "sol-temporal";
  return null;
}

/** "AAAA-MM-DDTHH:MM" no fuso da cidade (mesmo formato de sunrise/sunset da Open-Meteo, que já vêm em hora local). */
const localStamp = (tz) => new Date().toLocaleString("sv-SE", { timeZone: tz || SP }).replace(" ", "T").slice(0, 16);

/** Noite na cidade: nascer/pôr do sol do dia quando disponíveis; senão is_day da Open-Meteo; senão 6 h–18 h. */
function isNight(day, current, tz) {
  const now = localStamp(tz);
  if (day?.sunrise && day?.sunset && day.date === now.slice(0, 10)) return now < day.sunrise || now >= day.sunset;
  if (current?.is_day === 0 || current?.is_day === 1) return current.is_day === 0;
  const h = Number(now.slice(11, 13));
  return h < 6 || h >= 18;
}

/** Fundo com troca suave (800 ms): a imagem nova só entra depois de carregada; falha ⇒ fundo neutro. */
function Backdrop({ src }) {
  const [layers, setLayers] = useState([]);
  useEffect(() => {
    let alive = true;
    const add = (url) => {
      if (!alive) return;
      const id = Date.now() + Math.random();
      setLayers((ls) => (ls.length && ls[ls.length - 1].url === url ? ls : [...ls.slice(-1), { id, url }]));
      setTimeout(() => alive && setLayers((ls) => ls.filter((l, i) => i === ls.length - 1 || l.id === id)), 850);
    };
    if (!src) add(null);
    else {
      const img = new Image();
      img.src = src;
      (img.decode ? img.decode() : Promise.resolve()).then(() => add(src), () => add(null));
    }
    return () => {
      alive = false;
    };
  }, [src]);
  return (
    <div className="absolute inset-0 -z-10 bg-[#2a2c31]" aria-hidden="true">
      {layers.map((l) => (
        <div
          key={l.id}
          className="wx-fade absolute inset-0 bg-cover bg-center"
          style={l.url ? { backgroundImage: `url(${l.url})` } : { background: "linear-gradient(160deg,#3a3d44 0%,#24262b 60%,#1b1c20 100%)" }}
        />
      ))}
      <div className="absolute inset-0 bg-[linear-gradient(180deg,rgba(10,10,12,.55)_0%,rgba(10,10,12,.15)_38%,rgba(10,10,12,.35)_62%,rgba(10,10,12,.82)_100%)]" />
    </div>
  );
}

/** "i" ao lado do título do painel: balão com a fonte (atribuição CC BY 4.0) e a hora da atualização. Abre ao passar o
 * mouse ou ao clicar/tocar; Esc ou clique fora fecha. */
function WeatherSource({ data }) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = () => {
      setOpen(false);
      setPinned(false);
    };
    const out = (e) => ref.current && !ref.current.contains(e.target) && close();
    const esc = (e) => e.key === "Escape" && close();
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
      className="relative inline-flex"
      onPointerEnter={(e) => e.pointerType === "mouse" && setOpen(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && !pinned && setOpen(false)}
    >
      <button
        type="button"
        aria-label="Fonte da previsão do tempo"
        aria-expanded={open}
        onClick={() => {
          setPinned(!pinned || !open);
          setOpen(!(pinned && open));
        }}
        className="inline-flex h-[15px] w-[15px] items-center justify-center border border-white/60 font-sans text-[10px] font-bold normal-case leading-none tracking-normal text-white/85 hover:border-white hover:text-white"
      >
        i
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Fonte da previsão do tempo"
          className="absolute left-0 top-full z-40 mt-2 w-[17rem] max-w-[calc(100vw-2rem)] border border-ink bg-paper p-2.5 text-left font-sans text-[11.5px] font-normal normal-case leading-snug tracking-normal text-ink/75 shadow-[4px_4px_0_rgb(20_20_20/0.12)]"
        >
          Fonte:{" "}
          <a href={data.source_url} {...LINK} className="font-semibold text-ink underline decoration-ink/30 underline-offset-2 hover:decoration-ink">
            {data.source}
          </a>{" "}
          · atualizado em {stamp(data.fetched_at)}
          {data.stale ? " · fonte indisponível agora: última previsão obtida" : ""}
        </div>
      )}
    </span>
  );
}

const hm = (iso) => (iso ? iso.slice(11, 16) : "—");
const deg = (v) => (v != null ? Math.round(v) + "°" : "—");

/** Tempo: paisagem da condição atual de fundo; os três dias da previsão podem ser escolhidos para ver a condição e a
 * paisagem de cada um. A cidade escolhida fica salva no navegador. */
export function Weather({ compact = false }) {
  const { data, failed, city, pick } = useWeather();
  const [sel, setSel] = useState(null); // null = agora; 0..2 = dia da previsão
  const [, setTick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 60_000); // reavalia dia/noite (nascer e pôr do sol)
    return () => clearInterval(t);
  }, []);
  const days = data?.days || [];
  const cur = data?.current?.code != null ? data.current : null;
  const tz = data?.city?.tz;
  const mode = sel == null && !cur ? 0 : sel; // sem condição atual confiável: mostra o resumo de hoje
  const day = mode == null ? days[0] : days[mode];
  const night = mode == null || mode === 0 ? isNight(days[0], data?.current, tz) : false;
  const code = mode == null ? cur?.code : day?.code;
  const key = days.length ? weatherArt(code, night, mode == null ? "now" : "day") : null;
  const [desc] = wmo(code);
  const label = (i) => (i === 0 ? "Hoje" : i === 1 ? "Amanhã" : weekdayLong(days[i].date));

  return (
    <div data-panel="weather" data-art={key || "neutro"} className={"relative isolate flex flex-1 flex-col overflow-hidden text-white " + (compact ? "min-h-[15rem]" : "min-h-[21rem]")}>
      <Backdrop src={key ? `/clima/${key}.webp` : null} />
      <div className="flex items-start justify-between gap-3 px-4 pt-3.5">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.24em] text-white/75">
            {mode == null ? "Tempo agora" : `Previsão · ${label(mode)}`}
            {data?.source && <WeatherSource data={data} />}
            {data?.stale && <span className="normal-case tracking-normal text-white/60">· última previsão obtida</span>}
          </div>
          {data?.cities ? (
            <select
              aria-label="Cidade da previsão"
              value={data.city?.id || city}
              onChange={(e) => pick(e.target.value)}
              className="-ml-0.5 max-w-full cursor-pointer border-0 border-b border-white/40 bg-transparent py-0 font-display text-[1.35rem] font-bold text-white outline-none focus-visible:border-white"
            >
              {data.cities.map((c) => (
                <option key={c.id} value={c.id} className="bg-paper text-ink">
                  {c.name}
                </option>
              ))}
            </select>
          ) : (
            <div className="font-display text-[1.35rem] font-bold">Tempo</div>
          )}
        </div>
        {sel != null && cur && (
          <button
            type="button"
            onClick={() => setSel(null)}
            className="mt-1 shrink-0 border border-white/50 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.16em] hover:bg-white hover:text-ink"
          >
            Ver agora
          </button>
        )}
      </div>

      <div className="flex flex-1 flex-col justify-end px-4 pb-3 pt-4" aria-live="polite">
        {!days.length ? (
          <p className="text-[13px] text-white/80">
            {failed || data?.error ? "Previsão indisponível no momento (fonte não respondeu)." : "Carregando previsão…"}
          </p>
        ) : (
          <>
            <div className="flex items-end gap-4">
              <div className="font-display text-[clamp(3.4rem,6vw,4.6rem)] font-black leading-[0.85] tabular-nums [text-shadow:0_2px_18px_rgba(0,0,0,.35)]">
                {mode == null ? deg(cur.temp) : deg(day?.tmax)}
              </div>
              <div className="min-w-0 pb-1">
                <div className="font-display text-[1.2rem] font-bold italic leading-tight [text-shadow:0_1px_10px_rgba(0,0,0,.4)]">{desc}</div>
                <div className="text-[11.5px] text-white/80 tabular-nums">
                  {mode == null
                    ? `Hoje: máx. ${deg(days[0]?.tmax)} · mín. ${deg(days[0]?.tmin)}`
                    : `Máxima ${deg(day?.tmax)} · mínima ${deg(day?.tmin)}`}
                  {day?.rain_pct != null && ` · chuva ${day.rain_pct}%`}
                </div>
              </div>
            </div>
            <div className="mt-1.5 text-[10.5px] uppercase tracking-[0.14em] text-white/70">
              {mode == null && cur ? `Dados das ${hm(cur.time)} (hora local) · ` : ""}
              {day?.sunrise ? `Nascer do sol ${hm(day.sunrise)} · pôr ${hm(day.sunset)}` : ""}
              {mode != null && !cur && mode === 0 ? " · condição atual indisponível" : ""}
            </div>
          </>
        )}
      </div>

      {days.length > 0 && (
        <div className="grid grid-cols-3 border-t border-white/25 bg-black/25 backdrop-blur-[2px]" role="group" aria-label="Escolher o dia da previsão">
          {days.map((d, i) => {
            const on = mode === i;
            return (
              <button
                key={d.date}
                type="button"
                aria-pressed={on}
                onClick={() => setSel(on && cur ? null : i)}
                title={`${label(i)}: ${wmo(d.code)[0]}, máxima ${deg(d.tmax)}, mínima ${deg(d.tmin)}${d.rain_pct != null ? `, chuva ${d.rain_pct}%` : ""}`}
                className={
                  "flex min-w-0 items-center gap-2 border-l border-white/20 px-2.5 py-2 text-left first:border-l-0 sm:px-3 " +
                  (on ? "bg-white/20 shadow-[inset_0_-2px_0_var(--color-gold)]" : "hover:bg-white/10")
                }
              >
                <WeatherIcon kind={wmo(d.code)[1]} className="hidden h-7 w-7 shrink-0 text-white sm:block" />
                <span className="min-w-0">
                  <span className="block truncate text-[9.5px] font-semibold uppercase tracking-[0.14em] text-white/80">
                    {i === 0 ? "Hoje" : weekday(d.date)} <span className="font-normal text-white/55">{fmtDM(d.date)}</span>
                  </span>
                  <span className="block whitespace-nowrap text-[14px] tabular-nums">
                    <span className="font-semibold">{deg(d.tmax)}</span>
                    <span className="text-white/60"> / {deg(d.tmin)}</span>
                    <span className="ml-1.5 inline-flex items-center gap-0.5 text-[10.5px] text-white/75">
                      <Drop /> {d.rain_pct != null ? `${d.rain_pct}%` : "—"}
                    </span>
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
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
// o que cada tipo significa, dito por extenso ao lado de cada data
const KIND_HELP = {
  feriado: "dia sem expediente em todo o país, definido em lei",
  folga: "feriado federal que caiu no fim de semana e é observado num dia útil",
  ponte: "dia útil entre o feriado e o fim de semana, também sem expediente (lei angolana)",
  ponto_facultativo: "o governo federal dispensa o expediente; não é feriado",
  celebracao: "comemoração oficial, sem feriado",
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

function AgendaEvent({ e, lead }) {
  const intl = !e.country;
  const what = intl
    ? `${e.end ? "Semana ou período internacional" : "Dia internacional"} proclamado pela ${e.org === "ONU" ? "ONU" : `${orgLabel(e.org)}, agência da ONU`}`
    : `${KIND[e.kind] || "Data nacional"} · ${e.org}: ${KIND_HELP[e.kind] || "data oficial"}`;
  return (
    <li className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2.5">
      <span className="mt-[3px] inline-flex h-fit items-center gap-1">
        {intl ? <Globe className="h-3 w-3" /> : <Flag cc={e.country} title={e.org} />}
        <Tag strong={e.kind === "feriado" || e.kind === "folga"}>{intl ? orgLabel(e.org) : KIND[e.kind] || e.kind}</Tag>
      </span>
      <div className="min-w-0">
        <a
          href={e.url}
          {...LINK}
          className={
            "leading-snug hover:underline " +
            (lead ? "font-display text-[17px] font-bold " : "text-[13px] font-semibold ") +
            (e.name_source === "original" ? "italic" : "")
          }
          title={intl && e.name_source !== "original" ? `Nome oficial em inglês: ${e.original}` : undefined}
        >
          {e.name}
        </a>
        <p className="mt-0.5 text-[11px] leading-snug text-ink/55">
          {what}
          {e.end && ` · de ${fmtDM(e.start)} a ${fmtDM(e.end)}`}
          {e.note && ` · ${e.note}`}
          {e.name_source === "original" && " · nome oficial em inglês (a ONU ainda não publicou o nome em português)"}
          {!intl && e.source && <span className="block text-[10px] text-ink/40">Base legal: {e.source}</span>}
        </p>
      </div>
    </li>
  );
}

/** Agenda: hoje em destaque (numeral grande) e os 6 dias seguintes numa linha do tempo; cada data diz o que é. */
export function Agenda() {
  const { data, failed } = usePanel("/api/agenda", 60 * 60 * 1000);
  const events = data?.events || [];
  const days = data?.start
    ? Array.from({ length: data.days }, (_, i) => {
        const d = new Date(data.start + "T12:00:00Z");
        d.setUTCDate(d.getUTCDate() + i);
        return d.toISOString().slice(0, 10);
      })
    : [];
  const on = (day) => events.filter((e) => e.date === day);
  return (
    <div data-panel="agenda">
      <p className="max-w-prose text-[12px] leading-relaxed text-ink/70">
        Datas oficiais dos próximos sete dias que podem virar pauta: dias e semanas internacionais proclamados pela ONU e
        por suas agências (UNESCO, OMS, FAO…) e feriados e datas comemorativas definidos em lei no Brasil, em Angola, na
        Espanha e nos EUA. Cada nome leva à página oficial.
      </p>
      {!data?.start ? (
        <p className="py-3 text-xs text-ink/50">{failed || data?.error ? "Agenda indisponível no momento." : "Carregando agenda…"}</p>
      ) : (
        <div className="mt-3">
          {days.map((day, i) => {
            const list = on(day);
            const lead = i === 0;
            return (
              <div
                key={day}
                data-day={day}
                className={
                  "grid grid-cols-[4.25rem_minmax(0,1fr)] gap-x-4 border-t py-2.5 sm:grid-cols-[5rem_minmax(0,1fr)] " +
                  (lead ? "border-ink bg-gold/5 py-4" : "border-ink/15")
                }
              >
                <div className={"text-right " + (lead ? "pr-1" : "")}>
                  {lead ? (
                    <>
                      <div className="text-[9px] font-semibold uppercase tracking-[0.2em] text-gold">Hoje</div>
                      <div className="font-display text-[2.6rem] font-black leading-none lining-nums">{day.slice(8, 10)}</div>
                      <div className="text-[10px] uppercase tracking-[0.12em] text-ink/55">{monthLong(day)}</div>
                    </>
                  ) : (
                    <>
                      <span className="font-display text-[1.2rem] font-bold leading-none lining-nums">{day.slice(8, 10)}</span>
                      <span className="ml-1 text-[10px] uppercase tracking-[0.1em] text-ink/50">{monthShort(day)}</span>
                      <div className="text-[10px] uppercase tracking-[0.12em] text-ink/45">{i === 1 ? "amanhã" : weekday(day)}</div>
                    </>
                  )}
                </div>
                <div className="min-w-0">
                  {lead && <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55">{weekdayLong(day)}</div>}
                  {!list.length ? (
                    <p className="pt-0.5 text-[11.5px] italic text-ink/35">Nenhuma data oficial neste dia.</p>
                  ) : (
                    <ul className={lead ? "space-y-2.5" : "space-y-1.5"}>
                      {list.map((e) => (
                        <AgendaEvent key={e.kind + e.name + (e.country || "")} e={e} lead={lead} />
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {data?.start && (
        <Note>
          Fontes oficiais:{" "}
          <a href={data.sources?.onu} {...LINK} className={linkCls}>
            lista de dias internacionais da ONU
          </a>
          , nomes em português do{" "}
          <a href={data.sources?.unric} {...LINK} className={linkCls}>
            Centro de Informação da ONU (UNRIC)
          </a>{" "}
          e as leis de cada país (citadas em cada data). Feriados estaduais e municipais não entram. Atualizado em {stamp(data.fetched_at)}
          {Object.keys(data.errors || {}).length ? " · lista da ONU indisponível agora: só datas nacionais" : ""}
          {data.stale ? " · fontes indisponíveis agora: última agenda obtida" : ""}
        </Note>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- Doodles */

const PRIORITY = ["BR", "AO", "ES", "US"];
const byPriority = (a, b) => {
  const pa = PRIORITY.indexOf(a), pb = PRIORITY.indexOf(b);
  return (pa < 0 ? 9 : pa) - (pb < 0 ? 9 : pb) || countryName(a).localeCompare(countryName(b), "pt-BR");
};

/** Onde o Doodle apareceu: até 4 países por extenso; acima disso, total + os países cobertos pela busca. */
function Where({ list }) {
  if (!list.length) return <span className="italic text-ink/40">países não informados pela página oficial</span>;
  const sorted = [...list].sort(byPriority);
  if (list.length <= 4)
    return (
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
        {sorted.map((c) => (
          <span key={c} className="inline-flex items-center gap-1">
            <Flag cc={c} /> {countryName(c)}
          </span>
        ))}
      </span>
    );
  const ours = sorted.filter((c) => PRIORITY.includes(c));
  return (
    <span title={sorted.map(countryName).join(", ")} className="cursor-help">
      <span className="font-semibold text-ink/75">{list.length} países</span>
      {ours.length > 0 && (
        <>
          , entre eles{" "}
          <span className="inline-flex flex-wrap items-center gap-x-2">
            {ours.map((c) => (
              <span key={c} className="inline-flex items-center gap-1">
                <Flag cc={c} /> {countryName(c)}
              </span>
            ))}
          </span>
        </>
      )}
    </span>
  );
}

function DoodleItem({ d, today }) {
  const ago = d.date ? daysBetween(d.date, today) : null;
  const when = ago == null ? "data não informada" : ago === 0 ? "hoje" : ago === 1 ? "ontem" : ago > 0 ? `há ${ago} dias` : `em ${-ago} dias`;
  return (
    <li data-doodle={d.status} className="grid grid-cols-[3.25rem_minmax(0,1fr)] gap-x-3 border-t border-ink/15 py-2.5 first:border-t-0">
      <div className="text-center">
        {d.date ? (
          <>
            <div className="font-display text-[1.55rem] font-black leading-none lining-nums">{d.date.slice(8, 10)}</div>
            <div className="text-[9.5px] uppercase tracking-[0.14em] text-ink/50">{monthShort(d.date)}</div>
          </>
        ) : (
          <div className="text-[10px] text-ink/40">—</div>
        )}
      </div>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-ink/50">
          {d.status !== "publicado" && <Tag strong>{d.status === "anunciado" ? "Anunciado" : "No ar hoje"}</Tag>}
          <span>lançado {when}</span>
        </div>
        <a href={d.url} {...LINK} className="mt-0.5 block font-display text-[15px] font-bold leading-snug hover:underline" title="Abrir a página oficial do Doodle">
          {d.title} <span className="font-sans text-[11px] font-normal text-ink/40">↗</span>
        </a>
        <div className="mt-0.5 text-[11px] leading-snug text-ink/60">
          <span className="text-ink/45">Exibido em: </span>
          <Where list={d.countries} />
        </div>
      </div>
    </li>
  );
}

/** Google Doodles: explicação curta, os mais recentes do arquivo oficial e os futuros só se anunciados oficialmente. */
export function Doodles() {
  const { data, failed } = usePanel("/api/doodles", 3 * 60 * 60 * 1000);
  const items = (data?.items || []).filter((d) => d.status !== "anunciado");
  const upcoming = data?.upcoming || [];
  const today = todaySP();
  return (
    <div data-panel="doodles">
      <p className="max-w-prose text-[12px] leading-relaxed text-ink/70">
        Doodles são as versões comemorativas do logotipo que o Google exibe na página de busca em datas especiais, às
        vezes no mundo todo, às vezes em poucos países. Abaixo, os mais recentes do arquivo oficial, com a data de
        lançamento e onde cada um apareceu (títulos oficiais, em inglês).
      </p>
      {!data?.items ? (
        <p className="py-3 text-xs text-ink/50">{failed || data?.error ? "Doodles indisponíveis no momento." : "Carregando Doodles…"}</p>
      ) : (
        <>
          <ul className="mt-3 border-t border-ink">
            {items.map((d) => (
              <DoodleItem key={d.url} d={d} today={today} />
            ))}
          </ul>
          <div className="mt-2 border-t border-ink pt-2">
            <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/60">Próximos</div>
            {upcoming.length ? (
              <ul>
                {upcoming.map((d) => (
                  <DoodleItem key={d.url} d={d} today={today} />
                ))}
              </ul>
            ) : (
              <p className="mt-0.5 text-[11px] leading-snug text-ink/50">
                Nenhum anunciado. O Google não divulga calendário de Doodles: um futuro só aparece aqui se a página oficial
                já trouxer a data.
              </p>
            )}
          </div>
        </>
      )}
      {data?.items && (
        <Note>
          Fonte:{" "}
          <a href={data.source} {...LINK} className={linkCls}>
            doodles.google
          </a>{" "}
          (título, data de lançamento e países de cada Doodle). As imagens não são reproduzidas: abra o link oficial para vê-las.
          Atualizado em {stamp(data.fetched_at)}
          {data.stale ? " · fonte indisponível agora: última lista obtida" : ""}
        </Note>
      )}
    </div>
  );
}

/* ------------------------------------------------- resumo de uma linha */

/** Tela de resultados: tempo de hoje, a primeira data oficial do dia e o Doodle mais recente, numa linha. */
export function AlmanacTicker({ weather = true }) {
  const { data: w } = useWeather();
  const { data: a } = usePanel("/api/agenda", 60 * 60 * 1000);
  const { data: g } = usePanel("/api/doodles", 3 * 60 * 60 * 1000);
  const d0 = w?.days?.[0];
  const cur = w?.current?.code != null ? w.current : null;
  const desc = wmo(cur ? cur.code : d0?.code)[0];
  const todays = (a?.events || []).filter((e) => e.date === a.start);
  const doodle = (g?.items || []).find((d) => d.status !== "anunciado");
  return (
    <>
      {weather && d0 && (
        <Tick label="Tempo" title={`${w.city?.name}: ${cur ? `agora ${desc}, ${deg(cur.temp)}; ` : `${desc}; `}hoje máxima ${deg(d0.tmax)}, mínima ${deg(d0.tmin)}`}>
          <span>
            {w.city?.name} {cur && <span className="font-semibold tabular-nums">{deg(cur.temp)} </span>}
            <span className="tabular-nums text-ink/45">
              {cur ? "· " : ""}
              {deg(d0.tmax)} / {deg(d0.tmin)}
            </span>
            <span className="text-ink/55"> · {desc.toLowerCase()}</span>
          </span>
        </Tick>
      )}
      {todays.length > 0 && (
        <Tick label="Hoje" title={todays.map((e) => e.name).join("\n")}>
          <a href={todays[0].url} {...LINK} className={"max-w-[22rem] truncate hover:underline " + (todays[0].name_source === "original" ? "italic" : "")}>
            {todays[0].name}
          </a>
          {todays.length > 1 && <span className="text-ink/45">+{todays.length - 1}</span>}
        </Tick>
      )}
      {doodle && (
        <Tick label="Doodle">
          <a href={doodle.url} {...LINK} className="max-w-[16rem] truncate hover:underline">
            {doodle.title}
          </a>
          {doodle.date && <span className="text-ink/45">{fmtDM(doodle.date)}</span>}
        </Tick>
      )}
    </>
  );
}
