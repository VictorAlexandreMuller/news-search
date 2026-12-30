/* Widget da área de trabalho (#/widget): janela própria, sem moldura, fundo com transparência ajustável. Leve: não
   carrega modelos de IA (manchetes vêm da última pesquisa já gravada) e cada módulo pode ser desligado. Os painéis
   reutilizam os da tela inicial; "refresh_min" recria os módulos (nova busca de dados) na frequência escolhida. */
import { useCallback, useEffect, useState } from "react";
import { AlmanacTicker, Weather } from "./Almanac.jsx";
import { ClockTicker } from "./Clocks.jsx";
import { FxTicker } from "./Currencies.jsx";
import { Flag } from "./flags.jsx";
import { command, desktopInfo, saveSettings } from "./desktop.js";
import { applyTheme } from "./theme.js";

const LINK = { target: "_blank", rel: "noopener noreferrer nofollow" };
const DEFAULT = { opacity: 0.82, locked: false, refresh_min: 15, modules: { weather: true, clocks: true, fx: true, headlines: true, almanac: false } };

function Headlines() {
  const [data, setData] = useState(null);
  useEffect(() => {
    fetch("/api/headlines?limit=8")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setData, () => setData({ items: [], failed: true }));
  }, []);
  if (!data) return <p className="px-3 py-2 text-[11px] text-ink/50">Carregando manchetes…</p>;
  return (
    <div className="px-3 py-2">
      <div className="flex items-baseline justify-between">
        <span className="text-[9px] font-semibold uppercase tracking-[0.2em] text-ink/45">Manchetes da última pesquisa</span>
        {data.created_at && (
          <span className="text-[9.5px] text-ink/45">{new Date(data.created_at * 1000).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })}</span>
        )}
      </div>
      {data.items.length === 0 ? (
        <p className="mt-1 text-[11.5px] text-ink/60">{data.failed ? "Manchetes indisponíveis agora." : "Faça uma pesquisa no News Search para ver as manchetes aqui."}</p>
      ) : (
        <ol className="mt-1 divide-y divide-ink/10 @7xl:columns-2 @7xl:gap-6">
          {data.items.map((it) => (
            <li key={it.url} className="break-inside-avoid py-1.5">
              <a href={it.url} {...LINK} title={`${it.title}\n${it.source} · ${it.category}`} className="line-clamp-2 font-display text-[13.5px] font-semibold leading-snug hover:underline">
                {it.title}
              </a>
              <div className="mt-0.5 flex items-center gap-1 text-[9.5px] uppercase tracking-[0.1em] text-ink/50">
                {it.source_country && <Flag cc={it.source_country} />}
                <span className="truncate">{it.source}</span>
                <span aria-hidden>·</span>
                <span className="truncate">{it.category}</span>
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export default function Widget() {
  const [w, setW] = useState(null);
  const [gen, setGen] = useState(0); // muda a cada atualização periódica: os módulos buscam dados de novo
  const [upd, setUpd] = useState(null);

  const load = useCallback(() => {
    desktopInfo()
      .then((i) => {
        if (i.settings?.theme) applyTheme(i.settings.theme);
        setW(i.settings?.widget || DEFAULT);
      }, () => setW((x) => x || DEFAULT));
    fetch("/api/update/check")
      .then((r) => r.json())
      .then(setUpd, () => {});
  }, []);

  useEffect(() => {
    for (const el of [document.documentElement, document.body]) el.style.background = "transparent";
    document.documentElement.style.colorScheme = "light"; // "dark" na raiz pintaria um fundo opaco atrás da transparência
    document.title = "News Search — Widget";
    load();
    const onRefresh = () => {
      load();
      setGen((g) => g + 1);
    };
    window.addEventListener("ns-refresh", onRefresh);
    window.addEventListener("ns-settings", load); // preferências mudaram: relê sem recarregar os módulos
    return () => {
      window.removeEventListener("ns-refresh", onRefresh);
      window.removeEventListener("ns-settings", load);
    };
  }, [load]);

  useEffect(() => {
    if (!w) return undefined;
    const t = setInterval(() => {
      setGen((g) => g + 1);
      fetch("/api/update/check").then((r) => r.json()).then(setUpd, () => {});
    }, Math.max(5, w.refresh_min) * 60_000);
    return () => clearInterval(t);
  }, [w]);

  if (!w) return null;
  const m = w.modules;
  const bg = `color-mix(in srgb, var(--color-paper) ${Math.round(w.opacity * 100)}%, transparent)`;
  const both = m.weather && m.headlines; // widget largo: tempo e manchetes lado a lado
  const btn = "flex h-6 items-center border border-ink/30 px-1.5 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-ink/75 hover:border-ink hover:bg-ink hover:text-paper";
  const none = !Object.values(m).some(Boolean);

  return (
    <div className="flex h-screen flex-col overflow-hidden border border-ink/70 text-ink dark:scheme-dark" style={{ background: bg }} data-widget>
      <header
        className={"flex shrink-0 items-center justify-between gap-2 border-b-[3px] border-double border-ink px-3 py-1.5 " + (w.locked ? "" : "pywebview-drag-region cursor-move")}
        title={w.locked ? "Posição travada (Configurações → Widget)" : "Arraste para mover"}
      >
        <span className="font-display text-[17px] font-black leading-none tracking-[-0.01em]">News Search</span>
        <span className="flex items-center gap-1">
          <button type="button" className={btn} onClick={() => command("news")} title="Abrir o News Search nas notícias da última pesquisa">
            Notícias
          </button>
          <button type="button" className={btn} onClick={() => command("settings")} title="Configurações do widget e do aplicativo" aria-label="Configurações">
            <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
              <circle cx="8" cy="8" r="2.2" />
              <path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M3.4 12.6l1.4-1.4M11.2 4.8l1.4-1.4" />
            </svg>
          </button>
          <button
            type="button"
            className={btn}
            onClick={() => saveSettings({ widget_enabled: false }).catch(() => command("widget_off"))}
            title="Fechar o widget (reative em Configurações ou no ícone da bandeja)"
            aria-label="Fechar o widget"
          >
            ✕
          </button>
        </span>
      </header>

      <div className="@container side-scroll min-h-0 flex-1 overflow-y-auto" key={gen}>
        <div className={"grid grid-cols-1 " + (both ? "@3xl:grid-cols-2" : "")}>
        {m.clocks && (
          <div className="-order-2 col-span-full border-b border-ink/15 px-3 py-2 text-[11.5px]">
            <ClockTicker />
          </div>
        )}
        {m.weather && (
          <div className="flex border-b border-ink/15">
            <Weather compact />
          </div>
        )}
        {m.fx && (
          <div className={"col-span-full border-b border-ink/15 px-3 py-2 text-[11.5px] " + (both ? "@3xl:-order-1" : "")}>
            <FxTicker />
          </div>
        )}
        {m.headlines && (
          <div className="border-b border-ink/15">
            <Headlines />
          </div>
        )}
        {m.almanac && (
          <div className="col-span-full flex flex-col gap-1 border-b border-ink/15 px-3 py-2 text-[11.5px]">
            <AlmanacTicker weather={!m.weather} />
          </div>
        )}
        {none && <p className="px-3 py-4 text-[12px] text-ink/60">Nenhuma informação escolhida. Abra Configurações → Widget.</p>}
        </div>
      </div>

      {upd?.available && (
        <button
          type="button"
          onClick={() => command("update_prompt")}
          className="shrink-0 border-t border-ink bg-ink px-3 py-1.5 text-left text-[10.5px] font-semibold uppercase tracking-[0.12em] text-paper hover:bg-ink/85"
        >
          Nova versão {upd.latest} disponível · atualizar
        </button>
      )}
    </div>
  );
}
