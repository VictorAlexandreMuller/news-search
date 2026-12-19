import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";

// O widget do aplicativo desktop (#/widget) carrega só o que usa: a tela principal fica em outro pacote.
const Root = location.hash.startsWith("#/widget") ? lazy(() => import("./Widget.jsx")) : lazy(() => import("./App.jsx"));

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <Suspense fallback={null}>
      <Root />
    </Suspense>
  </StrictMode>
);
