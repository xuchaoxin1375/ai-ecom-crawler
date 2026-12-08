import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderPage } from "../../test/renderPage";
import { ProxyRequestLogs } from "./ProxyRequestLogs";

type Listener = (event: { data?: string }) => void;

class FakeSocket {
  static instances: FakeSocket[] = [];
  static mode: "open" | "fail" = "open";
  url: string;
  readyState = 0;
  onopen: Listener | null = null;
  onmessage: Listener | null = null;
  onerror: Listener | null = null;
  onclose: Listener | null = null;
  closed = false;

  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
    queueMicrotask(() => {
      if (FakeSocket.mode === "fail") {
        this.onerror?.({});
        this.onclose?.({});
        return;
      }
      this.readyState = 1;
      this.onopen?.({});
    });
  }

  emit(type: string, payload: string) {
    this.onmessage?.({ data: JSON.stringify({ type, payload }) });
  }

  close() {
    this.closed = true;
    this.readyState = 3;
    this.onclose?.({});
  }
}

function renderLogs(instanceId = "mh-1") {
  return renderPage(
    "/proxies",
    "/proxies",
    <ProxyRequestLogs instanceId={instanceId} />,
  );
}

beforeEach(() => {
  FakeSocket.instances = [];
  FakeSocket.mode = "open";
  vi.stubGlobal("WebSocket", FakeSocket as unknown as typeof WebSocket);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ProxyRequestLogs", () => {
  it("connects to the controller log stream and renders structured rows", async () => {
    renderLogs();

    const socket = FakeSocket.instances[0];
    expect(socket.url).toContain(
      "/api/proxies/instances/mh-1/controller/logs?level=info",
    );
    expect(socket.url.startsWith("ws://")).toBe(true);

    socket.emit(
      "info",
      "[TCP] 127.0.0.1:54642 --> example.com:80 match Match using PROXY[香港|家宽]",
    );

    expect(await screen.findByText("example.com:80")).toBeInTheDocument();
    expect(screen.getByText("Match")).toBeInTheDocument();
    expect(screen.getByText("PROXY · 香港|家宽")).toBeInTheDocument();
    expect(screen.getByText("实时")).toBeInTheDocument();
  });

  it("pauses, buffers, and resumes without losing rows", async () => {
    renderLogs();
    const socket = FakeSocket.instances[0];
    socket.emit(
      "info",
      "[TCP] 1.1.1.1:1 --> first.example:80 match Match using DIRECT",
    );
    expect(await screen.findByText("first.example:80")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "暂停" }));
    socket.emit(
      "info",
      "[TCP] 1.1.1.1:2 --> buffered.example:80 match Match using DIRECT",
    );
    expect(screen.queryByText("buffered.example:80")).not.toBeInTheDocument();
    expect(await screen.findByText(/暂停期间缓存 1 条/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "继续" }));
    expect(await screen.findByText("buffered.example:80")).toBeInTheDocument();
  });

  it("filters by search text and by minimum level", async () => {
    renderLogs();
    const socket = FakeSocket.instances[0];
    socket.emit("info", "[TCP] 1.1.1.1:1 --> keep.example:80 match Match using DIRECT");
    socket.emit("info", "[TCP] 1.1.1.1:2 --> drop.example:80 match Match using DIRECT");
    socket.emit("debug", "[DNS] cache hit drop.example");

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索请求日志" }), {
      target: { value: "keep" },
    });
    expect(await screen.findByText("keep.example:80")).toBeInTheDocument();
    expect(screen.queryByText("drop.example:80")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "清空日志搜索" }));
    expect(await screen.findByText("drop.example:80")).toBeInTheDocument();
    expect(screen.queryByText("[DNS] cache hit drop.example")).not.toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "日志最低级别" }), {
      target: { value: "debug" },
    });
    const debugSocket = FakeSocket.instances.at(-1);
    debugSocket?.emit("debug", "[DNS] cache hit drop.example");
    expect(await screen.findByText("[DNS] cache hit drop.example")).toBeInTheDocument();
  });

  it("shows a retry state when the stream fails", async () => {
    FakeSocket.mode = "fail";
    renderLogs();

    expect(await screen.findByText("日志流连接失败")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重新连接" }));
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(1));
  });

  it("closes the socket when the tab unmounts", async () => {
    const view = renderLogs();
    const socket = FakeSocket.instances[0];
    expect(socket.closed).toBe(false);
    view.unmount();
    expect(socket.closed).toBe(true);
  });
});
