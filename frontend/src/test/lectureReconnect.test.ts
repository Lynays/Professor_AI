import { afterEach, describe, expect, it, vi } from "vitest";
import { subscribeLectureProgress } from "../services/lectureTaskClient";

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: ((this: EventSource, event: Event) => unknown) | null = null;
  onmessage: ((this: EventSource, event: MessageEvent) => unknown) | null = null;
  onerror: ((this: EventSource, event: Event) => unknown) | null = null;
  closed = false;
  constructor() { FakeEventSource.instances.push(this); }
  open() { this.onopen?.call(this as unknown as EventSource, new Event("open")); }
  fail() { this.onerror?.call(this as unknown as EventSource, new Event("error")); }
  message(data: unknown) {
    this.onmessage?.call(this as unknown as EventSource, new MessageEvent("message", { data: JSON.stringify(data) }));
  }
  close() { this.closed = true; }
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  FakeEventSource.instances = [];
});

describe("讲义进度 SSE 重连", () => {
  it("只在连续失败时切换状态查询，连接或有效事件会重置失败次数", () => {
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", FakeEventSource);
    const onDisconnect = vi.fn();
    const stop = subscribeLectureProgress("task-1", {
      onConnected: vi.fn(), onInit: vi.fn(), onStep: vi.fn(), onResult: vi.fn(),
      onError: vi.fn(), onDisconnect,
    });
    let source = FakeEventSource.instances[0];
    source.fail();
    vi.advanceTimersByTime(1300);
    source = FakeEventSource.instances[1];
    source.open();
    source.fail();
    vi.advanceTimersByTime(1300);
    source = FakeEventSource.instances[2];
    source.message({ type: "step", index: 0, total: 7, label: "需求" });
    source.fail();
    expect(onDisconnect).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1300);
    source = FakeEventSource.instances[3];
    source.fail();
    vi.advanceTimersByTime(2300);
    source = FakeEventSource.instances[4];
    source.fail();
    expect(onDisconnect).toHaveBeenCalledTimes(1);
    expect(FakeEventSource.instances[4].closed).toBe(true);
    stop();
  });
});
