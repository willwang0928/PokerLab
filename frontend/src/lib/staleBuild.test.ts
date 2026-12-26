import { describe, expect, it, vi } from "vitest";
import { STALE_BUILD_FLAG, handleStaleBuild } from "./staleBuild";

function memory(): Storage {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
  } as Storage;
}

describe("a tab left open across a deploy", () => {
  it("reloads once to fetch the new build", () => {
    const storage = memory();
    const reload = vi.fn();
    const event = new Event("vite:preloadError", { cancelable: true });
    expect(handleStaleBuild(event, storage, reload, () => 100_000)).toBe(true);
    expect(reload).toHaveBeenCalledOnce();
    expect(event.defaultPrevented).toBe(true);
    expect(storage.getItem(STALE_BUILD_FLAG)).toBe("100000");
  });

  it("does not reload in a loop when the file is really missing", () => {
    const storage = memory();
    const reload = vi.fn();
    handleStaleBuild(new Event("x", { cancelable: true }), storage, reload, () => 100_000);
    const again = new Event("x", { cancelable: true });
    expect(handleStaleBuild(again, storage, reload, () => 105_000)).toBe(false);
    expect(again.defaultPrevented).toBe(false); // the error surfaces
    expect(reload).toHaveBeenCalledOnce();
    expect(handleStaleBuild(new Event("x", { cancelable: true }), storage, reload, () => 200_000)).toBe(true);
  });

  it("lets the error show when storage is unavailable", () => {
    const broken = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => undefined,
    } as unknown as Storage;
    const reload = vi.fn();
    expect(handleStaleBuild(new Event("x", { cancelable: true }), broken, reload)).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });
});
