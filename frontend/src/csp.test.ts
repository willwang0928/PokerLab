import { describe, expect, it } from "vitest";

// The server's Content Security Policy allows styles only from the site's own files
// (style-src 'self'; backend pokerlab/api/web.py). Code that injects <style> elements or
// inline scripts would be blocked in production, so it must not be used.
const all = import.meta.glob("./**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const files = Object.entries(all).filter(([path]) => !/\.test\.tsx?$/.test(path));

describe("code that the Content Security Policy would block", () => {
  it("finds the sources", () => expect(files.length).toBeGreaterThan(20));

  it.each([
    ['mode="popLayout"', /mode=["']popLayout["']/], // motion injects a <style> element
    ["dangerouslySetInnerHTML", /dangerouslySetInnerHTML/],
    ["eval / new Function", /\beval\(|new Function\(/],
    ['createElement("style")', /createElement\(["'](style|script)["']\)/],
  ])("does not use %s", (_, pattern) => {
    expect(files.filter(([, text]) => pattern.test(text)).map(([path]) => path)).toEqual([]);
  });
});
