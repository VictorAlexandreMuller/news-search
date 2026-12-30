/* Configurações (#/configuracoes). No aplicativo desktop: inicialização, bandeja, widget, atualizações com diagnóstico e
   dados. No navegador (instalação por scripts): só a seção de atualizações. Tudo começa desligado e é gravado pelo
   host em desktop.json (pasta de dados do usuário). */
import { useCallback, useEffect, useState } from "react";
import { Dialog } from "./Dialog.jsx";
import { command, desktopInfo, postJSON, resetSettings, saveSettings } from "./desktop.js";
import { applyTheme } from "./theme.js";
import { fmtWhen, statusText } from "./Update.jsx";

const MODULES = [
  ["weather", "Tempo (com paisagens)"],
  ["clocks", "Relógios internacionais"],
  ["fx", "Câmbio"],
  ["headlines", "Principais manchetes"],
  ["almanac", "Agenda do dia"],
];

function Toggle({ on, onChange, label, hint, disabled }) {
  return (
    <label className={"flex cursor-pointer items-start gap-3 py-2 " + (disabled ? "opacity-45" : "")}>
      <input type="checkbox" className="peer sr-only" checked={!!on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span
        aria-hidden="true"
        className={
          "mt-0.5 flex h-[18px] w-8 shrink-0 border border-ink p-[2px] transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ink " +
          (on ? "justify-end bg-ink" : "justify-start bg-paper")
        }
      >
        <span className={"h-full w-3 " + (on ? "bg-paper" : "bg-ink/45")} />
      </span>
      <span className="min-w-0">
        <span className="block text-[13px] font-semibold leading-tight">{label}</span>
        {hint && <span className="mt-0.5 block text-[11px] leading-snug text-ink/55">{hint}</span>}
      </span>
    </label>
  );
}

function Section({ title, children, aside }) {
  return (
    <section className="border-t-2 border-ink pt-2">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-display text-[19px] font-bold">{title}</h3>
        {aside}
      </div>
      <div className="mt-1">{children}</div>
    </section>
  );
}

const small = "border border-ink px-3 py-1.5 text-[10.5px] font-semibold uppercase tracking-[0.14em] hover:bg-ink hover:text-paper disabled:opacity-40";
const label = "text-[10px] font-semibold uppercase tracking-[0.16em] text-ink/55";

function Range({ name, value, min, max, step, fmt, onChange }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <label className="block">
      <span className={label}>
        {name}: <span className="tabular-nums text-ink">{fmt(v)}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={v}
        onChange={(e) => setV(Number(e.target.value))}
        onPointerUp={() => v !== value && onChange(v)}
        onKeyUp={() => v !== value && onChange(v)}
        className="mt-1 block w-full accent-ink"
      />
    </label>
  );
}

export function Settings({ u, onClose }) {
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [diag, setDiag] = useState(null);
  const [legacy, setLegacy] = useState(null);
  const [path, setPath] = useState("");
  const [migr, setMigr] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    desktopInfo().then(setInfo, () => setInfo({ desktop: false }));
  }, []);
  useEffect(() => {
    if (info?.desktop) fetch("/api/desktop/legacy", { headers: { "X-News-Search": "1" } }).then((r) => r.json()).then(setLegacy, () => {});
  }, [info?.desktop]);

  const s = info?.settings;
  const save = useCallback(async (patch) => {
    setErr("");
    try {
      const r = await saveSettings(patch);
      setInfo((i) => ({ ...i, settings: r.settings }));
    } catch (e) {
      setErr(`Não foi possível salvar: ${e.message}`);
    }
  }, []);
  const setW = (patch) => save({ widget: patch }); // só o campo alterado: o servidor mescla com o salvo

  const reset = async () => {
    if (!confirm("Restaurar todas as configurações do aplicativo e do widget para o padrão (tudo desligado)?")) return;
    try {
      const r = await resetSettings();
      setInfo((i) => ({ ...i, settings: r.settings }));
      applyTheme(r.settings.theme);
    } catch (e) {
      setErr(`Não foi possível restaurar: ${e.message}`);
    }
  };

  const loadDiag = async () => {
    try {
      const r = await fetch("/api/desktop/diagnostics", { headers: { "X-News-Search": "1" } });
      setDiag(r.ok ? await r.json() : { error: `HTTP ${r.status}` });
    } catch (e) {
      setDiag({ error: String(e) });
    }
  };
  const diagText = diag
    ? [
        `News Search ${diag.version}`,
        `Instalação: ${diag.install || "—"}`,
        `Dados: ${diag.home}`,
        `Verificação: ${statusText(diag.check)} (última com sucesso: ${fmtWhen(diag.check?.last_ok)}; última tentativa: ${fmtWhen(diag.check?.checked_at)})`,
        `Última atualização: ${diag.last_update?.state || "nenhuma"} ${diag.last_update?.from ? `${diag.last_update.from} → ${diag.last_update.to}` : ""} ${diag.last_update?.error || ""}`,
        "",
        "— registro da atualização —",
        diag.update_log || "(vazio)",
        "",
        "— registro do aplicativo —",
        diag.desktop_log || "(vazio)",
      ].join("\n")
    : "";

  const migrate = async () => {
    setMigr("Importando…");
    try {
      const r = await postJSON("/api/desktop/migrate", { path });
      setMigr(`Importado: ${r.db ? `${r.db.articles.toLocaleString("pt-BR")} notícias do histórico` : "sem banco"}${r.configs?.length ? `, configurações editadas (${r.configs.join(", ")})` : ""}.`);
    } catch (e) {
      setMigr(`Não foi possível importar: ${e.message}`);
    }
  };

  const c = u.info;
  return (
    <Dialog id="settings-title" kicker="News Search" title="Configurações" onClose={onClose} size="max-w-3xl">
      <div className="space-y-7 pt-4">
        {err && <p className="border-l-2 border-down pl-3 text-[12px] text-down">{err}</p>}

        <Section
          title="Atualizações"
          aside={<span className="text-[11px] text-ink/55">Versão instalada <b className="text-ink">{c?.current || info?.version || "—"}</b></span>}
        >
          <div className={"border-l-2 py-1 pl-3 text-[13px] " + (c?.status === "error" ? "border-down text-down" : c?.status === "available" ? "border-gold" : "border-ink")} data-testid="update-status">
            {statusText(c)}
          </div>
          {c?.error && c.status !== "error" && (
            <p className="mt-1 text-[11px] text-down">Não foi possível verificar atualizações agora: {c.error}</p>
          )}
          <p className="mt-1 text-[11px] text-ink/55">
            Última verificação bem-sucedida: {fmtWhen(c?.last_ok)} · verificação automática ao abrir e a cada 6 horas
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className={small} onClick={u.checkNow} disabled={u.checking}>
              {u.checking ? "Verificando…" : "Verificar atualizações"}
            </button>
            {c?.available && (
              <button type="button" className={small + " bg-ink text-paper hover:bg-ink/85"} onClick={() => u.refresh(true)}>
                Atualizar para {c.latest}
              </button>
            )}
            {info?.desktop && (
              <button type="button" className={small} onClick={diag ? () => setDiag(null) : loadDiag}>
                {diag ? "Ocultar diagnóstico" : "Diagnóstico da atualização"}
              </button>
            )}
          </div>
          {u.note && <p className="mt-2 text-[12px] text-ink/70">{u.note}</p>}
          {diag && (
            <div className="mt-3">
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all border border-ink/25 bg-white/60 dark:bg-white/5 p-2 text-[10.5px] leading-snug">
                {diag.error || diagText}
              </pre>
              <button
                type="button"
                className={small + " mt-2"}
                onClick={() => navigator.clipboard?.writeText(diagText).then(() => setCopied(true), () => {})}
              >
                {copied ? "Copiado" : "Copiar diagnóstico"}
              </button>
            </div>
          )}
        </Section>

        {info && !info.desktop && (
          <p className="text-[12px] text-ink/60">
            As opções de inicialização, bandeja e widget existem no aplicativo instalado (NewsSearch-Setup.exe).
          </p>
        )}

        {s && (
          <>
            <Section title="Aplicativo">
              <Toggle on={s.autostart} onChange={(v) => save({ autostart: v })} label="Iniciar com o Windows" hint="Abre ao entrar na sua conta do Windows." />
              <Toggle
                on={s.start_minimized}
                onChange={(v) => save({ start_minimized: v })}
                label="Iniciar minimizado"
                hint="Ao iniciar com o Windows, fica só o ícone na bandeja (perto do relógio)."
              />
              <Toggle
                on={s.close_to_tray}
                onChange={(v) => save({ close_to_tray: v })}
                label="Minimizar para a bandeja ao fechar"
                hint="Fechar a janela mantém o News Search na bandeja. Para sair: clique com o botão direito no ícone → Sair."
              />
              <Toggle on={s.widget_enabled} onChange={(v) => save({ widget_enabled: v })} label="Ativar widget na área de trabalho" />
              <Toggle
                on={s.widget_only_autostart}
                onChange={(v) => save({ widget_only_autostart: v })}
                label="Iniciar somente o widget com o Windows"
                hint="Ao iniciar com o Windows, abre só o widget (a janela principal abre pelo widget ou pela bandeja)."
              />
              {s.autostart && info.autostart_registered === false && (
                <p className="mt-1 text-[11px] text-down">O registro de inicialização do Windows não foi confirmado. Desligue e ligue a opção de novo.</p>
              )}
              <div className="mt-2">
                <button type="button" className={small} onClick={reset}>
                  Restaurar configurações padrão
                </button>
              </div>
            </Section>

            <Section
              title="Widget"
              aside={
                <button type="button" className={small} onClick={() => command("widget_on")} disabled={!s.widget_enabled}>
                  Mostrar widget
                </button>
              }
            >
              <div className={"grid gap-x-8 gap-y-3 sm:grid-cols-2 " + (s.widget_enabled ? "" : "opacity-60")}>
                <div>
                  <div className={label}>Informações exibidas</div>
                  {MODULES.map(([k, name]) => (
                    <label key={k} className="flex items-center gap-2 py-1 text-[13px]">
                      <input type="checkbox" className="accent-ink" checked={!!s.widget.modules[k]} onChange={(e) => setW({ modules: { ...s.widget.modules, [k]: e.target.checked } })} />
                      {name}
                    </label>
                  ))}
                </div>
                <div className="space-y-3">
                  <Range name="Largura" value={s.widget.width} min={300} max={2000} step={10} fmt={(v) => `${v} px`} onChange={(v) => setW({ width: v })} />
                  <Range name="Altura" value={s.widget.height} min={220} max={1000} step={10} fmt={(v) => `${v} px`} onChange={(v) => setW({ height: v })} />
                  <Range
                    name="Opacidade do fundo"
                    value={Math.round(s.widget.opacity * 100)}
                    min={0}
                    max={100}
                    step={5}
                    fmt={(v) => `${v}%`}
                    onChange={(v) => setW({ opacity: v / 100 })}
                  />
                  <label className="block">
                    <span className={label}>Monitor</span>
                    <select className="field mt-1" value={s.widget.monitor} onChange={(e) => setW({ monitor: Number(e.target.value), x: null, y: null })}>
                      {(info.monitors || []).map((m) => (
                        <option key={m.index} value={m.index}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className={label}>Atualizar as informações a cada</span>
                    <select className="field mt-1" value={s.widget.refresh_min} onChange={(e) => setW({ refresh_min: Number(e.target.value) })}>
                      {[5, 15, 30, 60, 120].map((m) => (
                        <option key={m} value={m}>
                          {m < 60 ? `${m} minutos` : `${m / 60} hora${m > 60 ? "s" : ""}`}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>
              <div className="mt-2 grid gap-x-8 sm:grid-cols-2">
                <Toggle on={s.widget.locked} onChange={(v) => setW({ locked: v })} label="Travar posição" hint="Impede arrastar o widget sem querer." />
                <Toggle on={s.widget.on_top} onChange={(v) => setW({ on_top: v })} label="Sempre visível" hint="Fica acima das outras janelas." />
              </div>
              <p className="mt-1 text-[11px] text-ink/55">
                Arraste o widget pela barra superior para posicioná-lo. Posição, tamanho e preferências ficam salvos. A largura vai até 2000 px, limitada à do monitor.{" "}
                <button type="button" className="underline underline-offset-2" onClick={() => setW({ x: null, y: null })}>
                  Voltar à posição padrão
                </button>
              </p>
            </Section>

            <Section title="Dados">
              <dl className="grid gap-x-4 gap-y-1 text-[12px] sm:grid-cols-[9rem_1fr]">
                <dt className={label + " pt-0.5"}>Pasta de dados</dt>
                <dd className="break-all">{info.home}</dd>
                <dt className={label + " pt-0.5"}>Instalação</dt>
                <dd className="break-all">{info.install || "código-fonte (desenvolvimento)"}</dd>
              </dl>
              <p className="mt-2 text-[11px] text-ink/55">
                Histórico, pesquisas, configurações e modelos de IA ficam na pasta de dados e são preservados nas atualizações.
              </p>
              <div className="mt-3">
                <div className={label}>Importar histórico da instalação antiga (instalar.cmd)</div>
                {legacy?.migrated?.from && (
                  <p className="mt-1 text-[11.5px] text-ink/65">
                    Já importado de {legacy.migrated.from} em {new Date(legacy.migrated.at).toLocaleString("pt-BR")}
                    {legacy.migrated.db ? ` (${legacy.migrated.db.articles.toLocaleString("pt-BR")} notícias)` : ""}.
                  </p>
                )}
                <div className="mt-1 flex flex-wrap gap-2">
                  <input
                    value={path}
                    onChange={(e) => setPath(e.target.value)}
                    placeholder={legacy?.legacy || "C:\\caminho\\do\\News Search"}
                    aria-label="Pasta da instalação antiga"
                    className="min-w-0 flex-1 border border-ink/30 bg-paper px-2.5 py-1.5 text-[12.5px] outline-none focus:border-ink"
                  />
                  <button type="button" className={small} disabled={!path.trim() || busy} onClick={async () => { setBusy(true); await migrate(); setBusy(false); }}>
                    Importar
                  </button>
                </div>
                {migr && <p className="mt-1 text-[11.5px] text-ink/70">{migr}</p>}
                <p className="mt-1 text-[11px] text-ink/50">
                  A instalação antiga não é alterada. O histórico atual do aplicativo é guardado numa cópia antes da importação.
                </p>
              </div>
            </Section>
          </>
        )}
        {!info && <p className="text-[12px] text-ink/55">Carregando…</p>}
      </div>
    </Dialog>
  );
}
