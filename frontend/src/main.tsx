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

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
