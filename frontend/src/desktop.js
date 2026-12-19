// Ponte com o aplicativo desktop. No navegador (instalação por scripts) /api/desktop responde {desktop: false}.
export const POST_HEADERS = { "Content-Type": "application/json", "X-News-Search": "1" };

export async function desktopInfo() {
  const r = await fetch("/api/desktop", { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

export async function postJSON(url, body) {
  const r = await fetch(url, { method: "POST", headers: POST_HEADERS, body: JSON.stringify(body || {}) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `HTTP ${r.status}`);
  return j;
}

// Comando ao host (abrir notícias, configurações, widget, atualizar). Pela ponte do pywebview quando existe: o clique
// aconteceu nesta janela, que então autoriza o host a trazer a janela principal para a frente.
export async function command(cmd, arg = "") {
  const api = window.pywebview?.api;
  if (api?.command) {
    try {
      return await api.command(cmd, arg);
    } catch {
      /* cai para a API local */
    }
  }
  return postJSON("/api/desktop/command", { cmd, arg });
}

export const saveSettings = (patch) => postJSON("/api/desktop/settings", patch);
export const resetSettings = () => postJSON("/api/desktop/settings/reset");
