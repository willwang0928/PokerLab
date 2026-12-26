/**
 * After a deploy, a tab that was opened before it still runs the old build. Its views
 * are loaded on demand (``React.lazy``), and the old chunk files no longer exist on the
 * server, so opening a view would fail. Vite reports such a failure as a
 * ``vite:preloadError`` event; reloading fetches the new build (``index.html`` is never
 * cached), and the game continues because it lives on the server.
 *
 * At most one reload per ``WINDOW_MS``, so a chunk that is really missing (rather than
 * replaced) shows its error instead of reloading forever.
 */
export const STALE_BUILD_FLAG = "pokerlab.reloaded-for-update";
const WINDOW_MS = 10_000;

export function handleStaleBuild(
  event: Event,
  storage: Pick<Storage, "getItem" | "setItem"> = sessionStorage,
  reload: () => void = () => window.location.reload(),
  now: () => number = Date.now,
): boolean {
  try {
    const last = Number(storage.getItem(STALE_BUILD_FLAG)) || 0;
    if (now() - last < WINDOW_MS) return false;
    storage.setItem(STALE_BUILD_FLAG, String(now()));
  } catch {
    return false; // without storage there is no loop guard: let the error show
  }
  event.preventDefault();
  reload();
  return true;
}
