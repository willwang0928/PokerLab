import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api, setPlayProfile } from "../lib/api";
import { DecisionLogPanel } from "./DecisionLogPanel";

const LOG = { decisions: 56, hands: 23, unfinished_hands: 1, training: 40, evaluation: 16, bytes: 61000, limit: 200000, full: false };

function server(f: (url: string, init: RequestInit) => Response) {
  const fn = vi.fn(async (url: string, init: RequestInit) => f(url, init));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  setPlayProfile(null);
  vi.unstubAllGlobals();
});

it("shows what is stored and exports it", async () => {
  server((url) => (url.endsWith("/export") ? new Response("zip") : Response.json(LOG)));
  const save = vi.fn();
  render(<DecisionLogPanel token="k" version={0} save={save} />);
  expect((await screen.findByTestId("decision-log")).textContent).toContain("56 decisions from 23 hands (1 unfinished), 61 KB");
  fireEvent.click(screen.getByText("Export decisions"));
  await waitFor(() => expect(save).toHaveBeenCalledWith("pokerlab-decisions.zip", expect.anything()));
});

it("reports a failed export and a full log", async () => {
  server((url) => (url.endsWith("/export") ? new Response("", { status: 503 }) : Response.json({ ...LOG, full: true })));
  const save = vi.fn();
  render(<DecisionLogPanel token="k" version={0} save={save} />);
  expect((await screen.findByTestId("decision-log")).textContent).toContain("The log is full");
  fireEvent.click(screen.getByText("Export decisions"));
  expect((await screen.findByRole("alert")).textContent).toContain("export failed");
  expect(save).not.toHaveBeenCalled();
});

it("sends the profile key with moves only when there is a profile", async () => {
  const fn = server(() => Response.json({}));
  const header = (i: number) => (fn.mock.calls[i][1].headers as Record<string, string>).Authorization;
  await api.act("s", "call");
  setPlayProfile("secret");
  await api.act("s", "call");
  expect([header(0), header(1)]).toEqual([undefined, "Bearer secret"]);
});
