import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Crosshair, MousePointerClick } from "lucide-react";
import type { ManualSamplePreview, ManualSelectorValue } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { LoadingState } from "../../components/ui/LoadingState";
import {
  EDITOR_CHANNEL,
  PICKER_CHANNEL,
  buildPreviewSrcDoc,
  isPickerMessage,
  type EditorConfigureMessage,
  type PickerMessage,
} from "./manualPicker";
import type { PickMode } from "./manualUi";

interface ManualPreviewProps {
  readOnly: boolean;
  preview: ManualSamplePreview | null;
  previewLoading: boolean;
  previewError: string;
  onRetryPreview: () => void;
  pickMode: PickMode;
  onSetPickMode: (mode: PickMode) => void;
  rowSelector: ManualSelectorValue | undefined;
  fieldSelector: ManualSelectorValue | undefined;
  onPickerMessage: (message: PickerMessage) => void;
  menu?: ReactNode;
  footer?: ReactNode;
}

export function ManualPreview({
  readOnly,
  preview,
  previewLoading,
  previewError,
  onRetryPreview,
  pickMode,
  onSetPickMode,
  rowSelector,
  fieldSelector,
  onPickerMessage,
  menu,
  footer,
}: ManualPreviewProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const [zoom, setZoom] = useState<"fit" | "actual">("fit");
  const [viewportSize, setViewportSize] = useState({ width: 0, height: 0 });
  const onMessageRef = useRef(onPickerMessage);
  const srcDoc = useMemo(
    () => (preview ? buildPreviewSrcDoc(preview.preview_html) : ""),
    [preview],
  );
  const logicalWidth = preview?.preview.viewport_width || 1280;
  const scale =
    zoom === "fit" && viewportSize.width > 0
      ? Math.min(1, viewportSize.width / logicalWidth)
      : 1;
  const fitHeight =
    viewportSize.height > 0 ? Math.round(viewportSize.height / scale) : 760;
  const configureMessage = useMemo<EditorConfigureMessage>(
    () => ({
      channel: EDITOR_CHANNEL,
      type: "configure",
      mode: pickMode,
      rowSelector: rowSelector ?? null,
      fieldSelector: fieldSelector ?? null,
    }),
    [pickMode, rowSelector, fieldSelector],
  );
  const configureRef = useRef(configureMessage);

  const sendConfigure = useCallback(() => {
    const target = iframeRef.current?.contentWindow;
    if (!target) return;
    try {
      target.postMessage(configureRef.current, "*");
    } catch {
      // The sandboxed preview can reload; the next ready message retries.
    }
  }, []);

  useEffect(() => {
    onMessageRef.current = onPickerMessage;
  }, [onPickerMessage]);

  useEffect(() => {
    const element = viewportRef.current;
    if (!element) return;
    const update = () => {
      const width = element.clientWidth;
      const height = element.clientHeight;
      setViewportSize((previous) =>
        previous.width === width && previous.height === height
          ? previous
          : { width, height },
      );
    };
    update();
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(update);
      observer.observe(element);
    }
    window.addEventListener("resize", update);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [preview, previewLoading, previewError, zoom]);

  useEffect(() => {
    configureRef.current = configureMessage;
    sendConfigure();
  }, [configureMessage, sendConfigure]);

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      const frame = iframeRef.current;
      if (!frame || event.source !== frame.contentWindow) return;
      const data: unknown = event.data;
      if (
        typeof data === "object" &&
        data !== null &&
        (data as { channel?: unknown }).channel === PICKER_CHANNEL &&
        (data as { type?: unknown }).type === "ready"
      ) {
        sendConfigure();
        return;
      }
      if (isPickerMessage(data)) {
        onMessageRef.current(data);
      }
    }
    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [sendConfigure]);

  const canPick = Boolean(preview) && !readOnly;
  const canPickField = canPick && Boolean(rowSelector);
  const modeHint =
    pickMode === "row"
      ? "在样本页中点击一行代表元素；仅高亮并上报选择器，不会触发跳转。"
      : pickMode === "field"
        ? "在已选行内点击元素，选择要取的值或属性。"
        : pickMode === "advance"
          ? "在样本页中点击下一页链接。"
          : null;

  return (
    <section
      aria-label="样本页面"
      className="flex h-full min-h-0 flex-col rounded-panel border border-line bg-surface"
    >
      <header className="shrink-0 space-y-2 border-b border-line px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-xs font-semibold text-ink">
              {preview?.preview_title || "样本页面"}
            </h2>
            <p
              className="truncate font-mono text-[10px] text-ink-3"
              title={preview?.preview.base_url}
            >
              {preview?.preview.base_url || "尚未加载样本预览"}
            </p>
          </div>
          {preview ? (
            <div className="flex shrink-0 items-center gap-1.5">
              <Badge tone="info" dot={false}>
                {preview.sample.engine === "browser" ? "浏览器渲染" : "静态 HTML"}
              </Badge>
              {preview.sample.stale ? (
                <Badge tone="warning" dot={false}>
                  旧样本
                </Badge>
              ) : null}
            </div>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            id="manual-row-pick-button"
            size="sm"
            variant={pickMode === "row" ? "primary" : "secondary"}
            aria-pressed={pickMode === "row"}
            disabled={!canPick}
            title={readOnly ? "只读服务不能点选写入" : "在样本页中选择一行代表元素"}
            onClick={() => onSetPickMode(pickMode === "row" ? "idle" : "row")}
          >
            <Crosshair size={13} aria-hidden="true" />
            重新选行
          </Button>
          <Button
            id="manual-pick-field-button"
            size="sm"
            variant={pickMode === "field" ? "primary" : "secondary"}
            aria-pressed={pickMode === "field"}
            disabled={!canPickField}
            title={
              readOnly
                ? "只读服务不能点选写入"
                : !rowSelector
                  ? "先设置并校验行选择器，再在行内选字段"
                  : "在样本页中选择行内元素取值"
            }
            onClick={() => onSetPickMode(pickMode === "field" ? "idle" : "field")}
          >
            <MousePointerClick size={13} aria-hidden="true" />
            在页面中选字段
          </Button>
          {preview ? (
            <div
              role="group"
              aria-label="预览缩放"
              className="ml-auto flex shrink-0 items-center gap-1"
            >
              <Button
                size="sm"
                variant={zoom === "fit" ? "primary" : "secondary"}
                aria-pressed={zoom === "fit"}
                title="缩放整页以适应预览宽度，便于查看整体结构和选行"
                onClick={() => setZoom("fit")}
              >
                适应宽度
              </Button>
              <Button
                size="sm"
                variant={zoom === "actual" ? "primary" : "secondary"}
                aria-pressed={zoom === "actual"}
                title="按逻辑宽度 1:1 显示，可在预览框内横向滚动查看细节"
                onClick={() => setZoom("actual")}
              >
                100%
              </Button>
            </div>
          ) : null}
        </div>
        {modeHint ? (
          <p className="rounded-control bg-accent-soft px-2 py-1.5 text-[11px] leading-4 text-accent">
            {modeHint}
          </p>
        ) : null}
      </header>
      {menu ? <div className="shrink-0 border-b border-line p-3">{menu}</div> : null}
      <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-canvas">
        {previewLoading ? (
          <div className="p-3">
            <LoadingState
              label="正在读取样本预览…"
              description="从私有样本文件读取净化后的页面。"
            />
          </div>
        ) : previewError ? (
          <div className="p-3">
            <ErrorNotice
              compact
              title="样本预览不可用"
              message={previewError}
              onRetry={onRetryPreview}
            />
          </div>
        ) : !preview ? (
          <EmptyState
            title="还没有样本预览"
            description="在上方样本条输入样本地址并点击「抓取样本」。抓取成功后，页面会出现在这里，可在沙箱中选行与字段。"
          />
        ) : (
          <>
            {preview.sample.stale ? (
              <div className="pointer-events-none absolute left-2 top-2 z-10">
                <Badge tone="warning">旧样本 · 抓取失败后保留</Badge>
              </div>
            ) : null}
            <div
              ref={viewportRef}
              className={
                zoom === "fit"
                  ? "relative min-h-0 flex-1 overflow-hidden"
                  : "relative min-h-0 flex-1 overflow-x-auto overflow-y-hidden"
              }
            >
              {zoom === "fit" ? (
                <div
                  style={{
                    width: viewportSize.width > 0 ? viewportSize.width : "100%",
                    height: viewportSize.height > 0 ? viewportSize.height : "100%",
                    overflow: "hidden",
                  }}
                >
                  <iframe
                    key={`${preview.sample.sample_id}-${preview.sample.sha256}`}
                    ref={iframeRef}
                    title="静态样本预览"
                    sandbox="allow-scripts"
                    srcDoc={srcDoc}
                    onLoad={sendConfigure}
                    referrerPolicy="no-referrer"
                    className="block border-0 bg-white"
                    style={{
                      width: `${logicalWidth}px`,
                      height: `${fitHeight}px`,
                      transform: `scale(${scale})`,
                      transformOrigin: "top left",
                    }}
                  />
                </div>
              ) : (
                <iframe
                  key={`${preview.sample.sample_id}-${preview.sample.sha256}-actual`}
                  ref={iframeRef}
                  title="静态样本预览"
                  sandbox="allow-scripts"
                  srcDoc={srcDoc}
                  onLoad={sendConfigure}
                  referrerPolicy="no-referrer"
                  className="block border-0 bg-white"
                  style={{
                    width: `${logicalWidth}px`,
                    height:
                      viewportSize.height > 0 ? `${viewportSize.height}px` : "100%",
                  }}
                />
              )}
            </div>
          </>
        )}
      </div>
      {footer ? (
        <footer className="shrink-0 border-t border-line px-3 py-2 text-[11px] leading-4 text-ink-3">
          {footer}
        </footer>
      ) : null}
    </section>
  );
}
