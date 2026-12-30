import { useCallback, useEffect, useRef, useState } from "react";

// Atualização automática: notificação ao abrir, verificação manual, progresso real e mensagem de sucesso.
// O texto das novidades vem do GitHub: é exibido como texto puro (nunca como HTML).

const LATER_KEY = "news-search-update-later";
const POST = { method: "POST", headers: { "X-News-Search": "1" } };

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export function useUpdate() {
  const [info, setInfo] = useState(null); // resultado de /api/update/check
  const [modal, setModal] = useState(false);
  const [prog, setProg] = useState(null); // progresso da atualização em curso
  const [done, setDone] = useState(null); // resultado final (sucesso/falha) a mostrar
  const [checking, setChecking] = useState(false);
  const [note, setNote] = useState("");
  const timer = useRef(null);

  const poll = useCallback(() => {
    clearTimeout(timer.current);
    const tick = async () => {
      try {
        const p = await getJSON("/api/update/progress");
        if (p.state === "running") setProg(p);
        else if (p.state === "success") {
          setProg({ ...p, percent: 100 });
          setTimeout(() => location.reload(), 1200); // recarrega a interface da nova versão
          return;
        } else if (p.state === "failed" || p.state === "rolled_back") {
          setProg(null);
          setDone(p);
          return;
        }
      } catch {
        // motor reiniciando: o atualizador assume a porta em instantes
      }
      timer.current = setTimeout(tick, 700);
    };
    tick();
  }, []);

  // Verificação silenciosa: ao abrir, a cada 6 h e quando o aplicativo pede (bandeja, notificação, retorno da rede).
  const refresh = useCallback(async (openModal) => {
    try {
      const c = await getJSON("/api/update/check");
      setInfo(c);
      if (c.updating) return poll();
      if (c.available && (openModal || sessionStorage.getItem(LATER_KEY) !== c.latest)) setModal(true);
    } catch {
      /* falha de conexão não impede o uso */
    }
  }, [poll]);

  useEffect(() => {
    const onUpdate = () => refresh(true); // "Atualizar para…" na bandeja ou no widget
    const onOnline = () => refresh(false);
    window.addEventListener("ns-update", onUpdate);
    window.addEventListener("online", onOnline);
    const every = setInterval(() => refresh(false), 6 * 3600 * 1000);
    return () => {
      window.removeEventListener("ns-update", onUpdate);
      window.removeEventListener("online", onOnline);
      clearInterval(every);
    };
  }, [refresh]);

  useEffect(() => {
    (async () => {
      try {
        const p = await getJSON("/api/update/progress");
        if (p.state === "running") return poll();
        if (p.state && p.state !== "idle" && !p.seen) setDone(p);
      } catch {
        /* sem estado */
      }
      refresh(new URLSearchParams(location.search).has("update") || location.hash.includes("update=1"));
    })();
    return () => clearTimeout(timer.current);
  }, [poll, refresh]);

  const checkNow = async () => {
    setChecking(true);
    setNote("");
    try {
      const c = await getJSON("/api/update/check?force=true");
      setInfo(c);
      if (c.available) setModal(true);
      else setNote(statusText(c));
    } catch {
      setNote("Não foi possível verificar atualizações agora. O sistema continua funcionando normalmente.");
    }
    setChecking(false);
  };

  const later = () => {
    if (info?.latest) sessionStorage.setItem(LATER_KEY, info.latest);
    setModal(false);
  };

  const apply = async () => {
    setModal(false);
    setProg({ percent: 0, label: "Iniciando o atualizador", to: info?.latest, from: info?.current });
    try {
      const r = await fetch("/api/update/apply", POST);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
      poll();
    } catch (e) {
      setProg(null);
      setDone({ state: "failed", error: String(e.message || e), from: info?.current, to: info?.latest });
    }
  };

  const dismiss = async () => {
    setDone(null);
    try {
      await fetch("/api/update/ack", POST);
    } catch {
      /* ignora */
    }
  };

  return { info, modal, prog, done, checking, note, checkNow, later, apply, dismiss, refresh };
}

export function fmtWhen(ts) {
  if (!ts) return "nunca";
  return new Date(ts * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

// Nunca diz "atualizado" quando a consulta falhou (o servidor só marca "updated" após consulta bem-sucedida).
export function statusText(c) {
  if (!c) return "Verificando…";
  if (c.updating) return "Atualização em andamento.";
  if (c.status === "available") return `Nova versão disponível: ${c.latest}.`;
  if (c.status === "error") return `Não foi possível verificar atualizações. ${c.error || ""}`.trim();
  if (c.status === "pending") return `A versão ${c.unpackaged} foi anunciada, mas o pacote ainda não está disponível.`;
  if (c.status === "updated") return `Sistema atualizado (versão ${c.current}).`;
  return "Ainda não foi possível verificar atualizações.";
}

function Frame({ children, label }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-(--ns-scrim) p-4" role="dialog" aria-modal="true" aria-label={label}>
      <div className="w-full max-w-lg border border-ink bg-paper shadow-[6px_6px_0_0_var(--ns-shade-hard)]">{children}</div>
    </div>
  );
}

function Head({ kicker, title }) {
  return (
    <div className="border-b-[3px] border-double border-ink px-6 pb-3 pt-5">
      <div className="text-[10.5px] font-semibold uppercase tracking-[0.18em] text-ink/55">{kicker}</div>
      <h2 className="mt-1 font-display text-[28px] font-bold leading-tight">{title}</h2>
    </div>
  );
}

const btn = "px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.14em] border border-ink";

export function UpdateLayer({ u }) {
  if (u.prog) {
    const pct = Math.max(0, Math.min(100, Number(u.prog.percent) || 0));
    return (
      <Frame label="Atualizando">
        <Head kicker={`Versão ${u.prog.from || ""} → ${u.prog.to || ""}`} title="Atualizando o sistema" />
        <div className="px-6 py-5">
          <div className="flex items-baseline justify-between text-[12px]">
            <span className="font-semibold">{u.prog.label || "Atualizando"}</span>
            <span className="font-display text-[22px] font-bold tabular-nums">{Math.floor(pct)}%</span>
          </div>
          <div className="mt-2 h-3 border border-ink" role="progressbar" aria-valuenow={Math.floor(pct)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full bg-ink transition-[width] duration-500" style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-2 min-h-[1.2em] truncate text-[11px] text-ink/60">{u.prog.detail || ""}</p>
          <p className="mt-3 text-[11px] text-ink/60">
            Não feche esta página. O sistema reinicia sozinho; seus dados, modelos e o atalho são preservados.
          </p>
        </div>
      </Frame>
    );
  }
  if (u.done) {
    const ok = u.done.state === "success";
    return (
      <Frame label="Resultado da atualização">
        <Head
          kicker={ok ? "Atualização concluída" : "Atualização não aplicada"}
          title={ok ? `News Search ${u.done.to}` : "A versão anterior foi mantida"}
        />
        <div className="space-y-2 px-6 py-5 text-[13px]">
          {ok ? (
            <p>O sistema foi atualizado com sucesso e já está em uso na versão {u.done.to}.</p>
          ) : (
            <>
              <p>{u.done.state === "rolled_back" ? "Houve uma falha e a instalação foi restaurada automaticamente." : "A atualização foi interrompida antes de alterar a instalação."} Você pode continuar usando o sistema normalmente.</p>
              {u.done.error && <p className="break-words text-[11.5px] text-ink/65">Motivo: {u.done.error}</p>}
              {u.done.hint && <p className="break-words text-[11.5px] text-ink/65">Como resolver: {u.done.hint}</p>}
              {u.done.log_file && <p className="break-all text-[10.5px] text-ink/50">Registro detalhado: {u.done.log_file}</p>}
            </>
          )}
          {(u.done.notes_local || []).map((n) => (
            <p key={n} className="text-[11.5px] text-ink/65">{n}</p>
          ))}
        </div>
        <div className="flex justify-end border-t border-ink px-6 py-3">
          <button className={`${btn} bg-ink text-paper`} onClick={u.dismiss}>Fechar</button>
        </div>
      </Frame>
    );
  }
  if (u.modal && u.info?.available) {
    return (
      <Frame label="Nova atualização disponível">
        <Head kicker="News Search" title="Nova atualização disponível" />
        <div className="px-6 py-4">
          <div className="grid grid-cols-2 border border-ink text-center">
            <div className="border-r border-ink px-3 py-2">
              <div className="text-[10px] uppercase tracking-[0.16em] text-ink/55">Versão instalada</div>
              <div className="font-display text-[22px] font-bold">{u.info.current}</div>
            </div>
            <div className="px-3 py-2">
              <div className="text-[10px] uppercase tracking-[0.16em] text-ink/55">Nova versão</div>
              <div className="font-display text-[22px] font-bold">{u.info.latest}</div>
            </div>
          </div>
          <div className="mt-4 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-ink/55">Novidades</div>
          <div className="mt-1 max-h-56 overflow-y-auto whitespace-pre-wrap break-words border-l-2 border-ink pl-3 text-[12.5px] leading-relaxed">
            {u.info.notes?.trim() || "Correções e melhorias."}
          </div>
        </div>
        <div className="flex justify-end gap-2 border-t border-ink px-6 py-3">
          <button className={`${btn} bg-paper hover:bg-ink/5`} onClick={u.later}>Mais tarde</button>
          <button className={`${btn} bg-ink text-paper hover:bg-ink/85`} onClick={u.apply}>Atualizar agora</button>
        </div>
      </Frame>
    );
  }
  return null;
}

export function VersionLine({ u, version, onSettings }) {
  return (
    <div className="mt-2 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 normal-case tracking-normal">
      <span className="uppercase tracking-[0.16em]">Versão {u.info?.current || version || "—"}</span>
      <span aria-hidden>·</span>
      <button className="underline underline-offset-2 hover:text-ink disabled:opacity-50" onClick={u.checkNow} disabled={u.checking}>
        {u.checking ? "Verificando…" : "Verificar atualizações"}
      </button>
      {u.info?.available && !u.modal && (
        <button className="font-semibold text-ink underline underline-offset-2" onClick={u.checkNow}>
          Versão {u.info.latest} disponível
        </button>
      )}
      {onSettings && (
        <>
          <span aria-hidden>·</span>
          <button className="underline underline-offset-2 hover:text-ink" onClick={onSettings}>
            Configurações
          </button>
        </>
      )}
      {u.note && <span className="w-full text-center text-ink/60">{u.note}</span>}
    </div>
  );
}
