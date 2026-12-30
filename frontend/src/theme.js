// Tema claro/escuro: atributo data-theme no <html> (cores em index.css). A escolha fica no navegador (`ns.theme.v1`) e,
// no aplicativo desktop, também em desktop.json: é por ele que o widget (outra janela) acompanha a troca.
import { useEffect, useState } from "react";
import { desktopInfo, saveSettings } from "./desktop.js";

const KEY = "ns.theme.v1"; // lido também em index.html, antes da primeira pintura
const EVENT = "ns-theme";
let desktop = false;

export const currentTheme = () => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

export function applyTheme(theme) {
  const t = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = t;
  try {
    localStorage.setItem(KEY, t);
  } catch {
    /* armazenamento indisponível: vale só nesta sessão */
  }
  window.dispatchEvent(new Event(EVENT));
}

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);
  useEffect(() => {
    const on = () => setTheme(currentTheme());
    window.addEventListener(EVENT, on);
    desktopInfo().then((i) => {
      desktop = !!i.desktop;
      if (i.settings?.theme) applyTheme(i.settings.theme);
    }, () => {});
    return () => window.removeEventListener(EVENT, on);
  }, []);
  const pick = (t) => {
    applyTheme(t);
    if (desktop) saveSettings({ theme: t }).catch(() => {}); // sem gravar no host, vale nesta janela
  };
  return [theme, pick];
}
