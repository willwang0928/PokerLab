import "@fontsource-variable/inter";
import "@fontsource-variable/playfair-display";
import "@fontsource-variable/playfair-display/wght-italic.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { handleStaleBuild } from "./lib/staleBuild";

// A tab opened before a deploy fetches the new build instead of failing (see staleBuild).
window.addEventListener("vite:preloadError", (event) => handleStaleBuild(event));

/** Tell the Mac app, whose loading screen covers the page, that there is something to see. */
async function announceReady(): Promise<void> {
  const host = (window as { webkit?: { messageHandlers?: { pokerlab?: { postMessage: (m: string) => void } } } }).webkit;
  const app = host?.messageHandlers?.pokerlab;
  if (!app) return;
  // The menu's fonts, but never for long.
  await Promise.race([document.fonts?.ready, new Promise((r) => setTimeout(r, 500))]);
  app.postMessage("ready");
}
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
// Once React has had its turn.
setTimeout(() => void announceReady(), 0);
