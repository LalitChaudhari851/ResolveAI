import { Inference } from "./pages/Inference";
import { QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { api, cache, clearSession, login } from "./api";
import { visible, Theme } from "./App";
import Login from "./pages/Login";
import { Action } from "./ui/common";
afterEach(() => {
  cleanup();
  clearSession();
  vi.unstubAllGlobals();
});
it("keeps administration and financial work separate", () => {
  expect(visible("customer").map((x) => x[0])).not.toContain("/users");
  expect(visible("support").map((x) => x[0])).not.toContain("/analytics");
  expect(visible("manager").map((x) => x[0])).toContain("/activity");
  expect(visible("administrator").map((x) => x[0])).not.toContain("/approvals");
});
it("toggles password masking without submitting credentials", () => {
  render(<Login signedIn={vi.fn()} />);
  const input = screen.getByLabelText("Password");
  expect(input.getAttribute("type")).toBe("password");
  fireEvent.click(screen.getByLabelText("Show password"));
  expect(input.getAttribute("type")).toBe("text");
});
it("saves theme preference", () => {
  render(<Theme />);
  fireEvent.click(screen.getByLabelText("Dark theme"));
  expect(localStorage.getItem("theme")).toBe("dark");
});
it("requires confirmation and disables invalid decisions", () => {
  const run = vi.fn();
  render(
    <QueryClientProvider client={cache}>
      <Action name="Review" text="Continue?" run={run} disabled />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByText("Review"));
  expect(run).not.toHaveBeenCalled();
});
it("rotates once across concurrent expired requests and clears user cache", async () => {
  let rotations = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/login"))
        return Response.json({ access_token: "first" });
      if (url.endsWith("/refresh")) {
        rotations++;
        return Response.json({ access_token: "second" });
      }
      if (url.endsWith("/me")) return Response.json({ id: "x" });
      return (init.headers as Record<string, string>).Authorization ===
        "Bearer second"
        ? Response.json(true)
        : Response.json({}, { status: 401 });
    }),
  );
  await login({});
  expect(await Promise.all([api("/a"), api("/b")])).toEqual([true, true]);
  expect(rotations).toBe(1);
  expect(JSON.stringify(sessionStorage)).not.toContain("second");
  cache.setQueryData(["private"], true);
  clearSession();
  expect(cache.getQueryData(["private"])).toBeUndefined();
});

it("displays measured latency and leaves unpriced requests unavailable", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        requests: 2,
        workflows: 1,
        simulated: 0,
        usd: null,
        input: 3,
        output: 9,
        tokens: 12,
        p50: 19,
        p95: 74,
        retries: 1,
        fallbacks: 0,
        error_rate: 50,
        health: { ollama: "healthy" },
        providers: { ollama: 2 },
        tools: { payment: 1 },
        modes: { hybrid: 1 },
        routes: { MODEL: 1 },
      }),
    ),
  );
  render(
    <QueryClientProvider client={cache}>
      <Inference />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("74 ms")).toBeTruthy();
  expect(screen.getByText("50%")).toBeTruthy();
  expect(
    screen.getByText("Estimated cost").nextElementSibling?.textContent,
  ).toBe("—");
  expect(screen.queryByText(/No live model/)).toBeNull();
});

it("discards the session selector after rejected login", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({}, { status: 401 })),
  );
  await expect(login({})).rejects.toMatchObject({ status: 401 });
  expect(sessionStorage.getItem("resolve-tab")).toBeNull();
});

it.each([
  [401, /Invalid email, password, or workspace ID/],
  [403, /blocked from this origin/i],
  [429, /Too many sign-in attempts/i],
  [500, /Unable to reach the ResolveAI server/i],
])("shows distinct login error for HTTP %s", async (status, pattern) => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({}, { status })),
  );
  render(<Login signedIn={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Work email"), {
    target: { value: "customer@resolve.test" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "some-long-password-123" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(pattern);
});

it("shows unreachable message when fetch rejects", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }),
  );
  render(<Login signedIn={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Work email"), {
    target: { value: "customer@resolve.test" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "some-long-password-123" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /Unable to reach the ResolveAI server/i,
  );
});
