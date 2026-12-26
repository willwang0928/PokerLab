/**
 * The anonymous client key: how the server tells this browser's games and Lab
 * experiments apart from everyone else's (no accounts).
 *
 * A random 256-bit key is created on first use and kept in localStorage, so every tab of
 * this browser shares it (one owner, several games). It is a credential: it is only ever
 * sent in the ``X-PokerLab-Client`` header, never in a URL, and never logged or shown.
 * The server stores only its hash.
 *
 * If localStorage is unavailable (some private modes), a key is kept in memory for this
 * tab only. If the stored key is lost (site data cleared), a new one is made: games and
 * experiments started under the old key can no longer be reached, and the app reports
 * them as expired, exactly as after a server restart.
 */
export const CLIENT_HEADER = "X-PokerLab-Client";
export const CLIENT_KEY_STORAGE = "pokerlab.client.v1";
const VALID = /^[A-Za-z0-9_-]{32,128}$/;

let current: string | null = null; // stable for the life of this tab

function generate(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** This browser's client key (created and stored on first use). */
export function clientKey(): string {
  if (current) return current;
  let key: string | null = null;
  try {
    const stored = localStorage.getItem(CLIENT_KEY_STORAGE);
    if (stored && VALID.test(stored)) key = stored;
    else {
      key = generate();
      localStorage.setItem(CLIENT_KEY_STORAGE, key);
    }
  } catch {
    key = key ?? generate(); // storage unavailable: this tab only
  }
  current = key;
  return key;
}

/** Forget the key held by this tab (tests; simulates a fresh page load). */
export function resetClientKeyForTests(): void {
  current = null;
}
