import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, labApi } from "./api";
import { CLIENT_HEADER, CLIENT_KEY_STORAGE, clientKey, resetClientKeyForTests } from "./client";

const VALID = /^[A-Za-z0-9_-]{32,128}$/;

beforeEach(() => {
  localStorage.clear();
  resetClientKeyForTests();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("client key", () => {
  it("is created once, well formed, and kept", () => {
    const key = clientKey();
    expect(key).toMatch(VALID);
    expect(key.length).toBeGreaterThanOrEqual(43); // 256 bits in base64url
    expect(localStorage.getItem(CLIENT_KEY_STORAGE)).toBe(key);
    resetClientKeyForTests(); // a reload
    expect(clientKey()).toBe(key);
  });

  it("is shared by every tab of the browser", () => {
    const first = clientKey();
    resetClientKeyForTests(); // a second tab: same storage, its own module state
    expect(clientKey()).toBe(first);
  });

  it("is different in another browser (another storage)", () => {
    const one = clientKey();
    localStorage.clear();
    resetClientKeyForTests();
    expect(clientKey()).not.toBe(one);
  });

  it("replaces a corrupted stored value", () => {
    localStorage.setItem(CLIENT_KEY_STORAGE, "short");
    expect(clientKey()).toMatch(VALID);
  });

  it("falls back to a per-tab key when storage is unavailable", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    const key = clientKey();
    expect(key).toMatch(VALID);
    expect(clientKey()).toBe(key); // stable for this tab
  });

  it("goes in a header on every request and never in the URL", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const key = clientKey();
    await api.getSession("abc");
    await labApi.list();
    await labApi.deals("job1").catch(() => undefined);
    for (const [url, init] of fetchMock.mock.calls as unknown as [string, RequestInit][]) {
      expect((init.headers as Record<string, string>)[CLIENT_HEADER]).toBe(key);
      expect(url).not.toContain(key);
    }
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("is sent alongside the profile key, not instead of it", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const { profileApi } = await import("./api");
    await profileApi.get("tok");
    const headers = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer tok");
    expect(headers[CLIENT_HEADER]).toBe(clientKey());
  });
});
