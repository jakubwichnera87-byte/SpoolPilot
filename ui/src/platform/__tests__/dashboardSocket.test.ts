import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { watchDashboard } from "../dashboardSocket";

function fixture() {
  const receive = vi.fn();
  const sockets: WebSocket[] = [];
  const open = vi.fn(() => {
    const socket = { close: vi.fn() } as unknown as WebSocket;
    sockets.push(socket);
    return socket;
  });
  const drop = (index: number, code = 1006) => sockets[index]!.onclose?.({ code } as CloseEvent);
  const frame = (index: number) => sockets[index]!.onmessage?.({ data: "{}" } as MessageEvent);
  return { receive, sockets, open, drop, frame };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("retries quickly, backs off after repeated failures and resets after stable telemetry", () => {
  const { open, drop, frame } = fixture();
  const stop = watchDashboard(open, vi.fn());
  for (const [i, delay] of [250, 750, 1500, 3000, 5000, 5000].entries()) {
    drop(i);
    vi.advanceTimersByTime(delay - 1);
    expect(open).toHaveBeenCalledTimes(i + 1);
    vi.advanceTimersByTime(1);
    expect(open).toHaveBeenCalledTimes(i + 2);
  }
  frame(6);
  drop(6);
  vi.advanceTimersByTime(750);
  expect(open).toHaveBeenCalledTimes(8);
  frame(7);
  vi.advanceTimersByTime(6000);
  drop(7);
  vi.advanceTimersByTime(250);
  expect(open).toHaveBeenCalledTimes(9);
  stop();
});

it("resumes immediately, ignores obsolete frames and never reopens a disposed socket", () => {
  const { open, sockets, receive, frame, drop } = fixture();
  const stop = watchDashboard(open, receive);
  drop(0);
  window.dispatchEvent(new Event("online"));
  document.dispatchEvent(new Event("visibilitychange"));
  vi.advanceTimersByTime(2000);
  expect(open).toHaveBeenCalledTimes(2);
  frame(0);
  frame(1);
  expect(receive).toHaveBeenCalledTimes(1);
  drop(1);
  document.dispatchEvent(new Event("visibilitychange"));
  expect(open).toHaveBeenCalledTimes(3);
  stop();
  expect(sockets[2]?.close).toHaveBeenCalledOnce();
  drop(2);
  window.dispatchEvent(new Event("online"));
  vi.advanceTimersByTime(10000);
  expect(open).toHaveBeenCalledTimes(3);
});

it("recovers from a socket constructor failure and avoids retrying a policy rejection in a loop", () => {
  const { open, drop } = fixture();
  open.mockImplementationOnce(() => { throw new Error("offline"); });
  const stop = watchDashboard(open, vi.fn());
  vi.advanceTimersByTime(250);
  expect(open).toHaveBeenCalledTimes(2);
  drop(0, 1008);
  vi.advanceTimersByTime(20000);
  expect(open).toHaveBeenCalledTimes(2);
  stop();
});
