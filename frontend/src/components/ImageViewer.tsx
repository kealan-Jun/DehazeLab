import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import type { CSSProperties, KeyboardEvent, PointerEvent } from "react";
import {
  clampView,
  fitScale,
  imageRect,
  panView,
  pointToImage,
  zoomAtPoint,
} from "./viewerMath";
import type { ImageView, Point, Size } from "./viewerMath";
import styles from "./ImageViewer.module.css";

export type ViewerMode = "original" | "result" | "slider" | "side";
export interface ViewerImage {
  url: string;
  label: string;
  width?: number;
  height?: number;
}
export interface ViewerResult extends ViewerImage {
  id: string;
  width: number;
  height: number;
  sourceKey: string;
}
interface ViewerProps {
  original: ViewerImage;
  results: ViewerResult[];
  imageKey: string;
  initialMode?: ViewerMode;
  mode?: ViewerMode;
  selectedResultId?: string;
  onResultChange?: (id: string) => void;
  statusText?: string;
  onModeChange?: (mode: ViewerMode) => void;
}
interface DecodedImage extends Size {
  url: string;
  error?: string;
}
interface DecodedState {
  sourceKey: string;
  original?: DecodedImage;
  results: Record<string, DecodedImage>;
}
interface ViewState extends ImageView {
  fit: boolean;
}
const MODE_LABELS: Record<ViewerMode, string> = {
  original: "原图",
  result: "结果",
  slider: "滑块对比",
  side: "并排对比",
};
const modeOrder: ViewerMode[] = ["original", "result", "slider", "side"];

export default function ImageViewer({
  original,
  results,
  imageKey,
  initialMode,
  mode: controlledMode,
  selectedResultId,
  onResultChange,
  statusText,
  onModeChange,
}: ViewerProps) {
  const canvasRef = useRef<HTMLDivElement>(null);
  const pointers = useRef(new Map<number, Point>());
  const previousSource = useRef("");
  const hadResults = useRef(false);
  const sliderPointer = useRef<number | null>(null);
  const sliderOffset = useRef(0);
  const descriptionId = useId();
  const [decoded, setDecoded] = useState<DecodedState>({
    sourceKey: "",
    results: {},
  });
  const [viewport, setViewport] = useState<Size>({ width: 0, height: 0 });
  const [requestedMode, setMode] = useState<ViewerMode>(
    initialMode ?? "original",
  );
  const [selectedId, setSelectedId] = useState("");
  const [split, setSplit] = useState(50);
  const [dragging, setDragging] = useState(false);
  const [viewState, setView] = useState<ViewState>({
    fit: true,
    scale: 1,
    center: { x: 0, y: 0 },
  });
  // Primitive descriptors prevent a parent rerender from restarting pending decode.
  const descriptor = JSON.stringify(
    results.map(({ id, url, width, height, sourceKey }) => ({
      id,
      url,
      width,
      height,
      sourceKey,
    })),
  );
  const eligible = results.filter((result) => result.sourceKey === imageKey);
  const selected =
    eligible.find((result) => result.id === (selectedResultId ?? selectedId)) ??
    eligible[0];
  const source =
    decoded.sourceKey === imageKey && decoded.original?.url === original.url
      ? decoded.original
      : undefined;
  const resultImage =
    selected && decoded.sourceKey === imageKey
      ? decoded.results[selected.id]
      : undefined;
  const resultDecoded =
    resultImage?.url === selected?.url &&
    !resultImage?.error &&
    !!resultImage?.width;
  const resultMetadataMatches =
    !!selected &&
    !!resultImage &&
    resultImage.width === selected.width &&
    resultImage.height === selected.height;
  const canShowResult =
    resultDecoded && resultMetadataMatches && selected?.sourceKey === imageKey;
  const sourceMetadataMatches =
    source &&
    (!original.width || original.width === source.width) &&
    (!original.height || original.height === source.height);
  const aligned =
    canShowResult &&
    source &&
    !source.error &&
    sourceMetadataMatches &&
    resultImage?.width === source.width &&
    resultImage.height === source.height;
  const preferredMode = controlledMode ?? requestedMode;
  const mode: ViewerMode =
    !canShowResult && preferredMode !== "original"
      ? "original"
      : (preferredMode === "slider" || preferredMode === "side") && !aligned
        ? "result"
        : preferredMode;
  const width = Math.max(
    1,
    mode === "result" && resultImage ? resultImage.width : (source?.width ?? 1),
  );
  const height = Math.max(
    1,
    mode === "result" && resultImage
      ? resultImage.height
      : (source?.height ?? 1),
  );
  const dimensions: Size = useMemo(() => ({ width, height }), [width, height]);
  const ready =
    !!source?.width &&
    !source.error &&
    viewport.width > 0 &&
    viewport.height > 0;
  const pane: Size = useMemo(
    () => ({
      width: mode === "side" ? (viewport.width - 1) / 2 : viewport.width,
      height: viewport.height,
    }),
    [mode, viewport.width, viewport.height],
  );
  const fittedScale = fitScale(dimensions, pane);
  const minScale = Math.min(1, fittedScale) / 10;
  const maxScale = Math.max(16, fittedScale);
  const resolveView = useCallback(
    (state: ViewState): ImageView =>
      clampView(
        state.fit
          ? {
              scale: fittedScale,
              center: { x: dimensions.width / 2, y: dimensions.height / 2 },
            }
          : state,
        dimensions,
        pane,
      ),
    [dimensions, fittedScale, pane],
  );
  const view = resolveView(viewState);
  const rect = imageRect(view, dimensions, pane);

  useEffect(() => {
    let active = true;
    const items: Array<ViewerResult> = JSON.parse(descriptor);
    setDecoded((current) => {
      const sameSource =
        current.sourceKey === imageKey &&
        current.original?.url === original.url;
      return {
        sourceKey: imageKey,
        original: sameSource ? current.original : undefined,
        results: sameSource
          ? Object.fromEntries(
              items
                .filter((item) => current.results[item.id]?.url === item.url)
                .map((item) => [item.id, current.results[item.id]]),
            )
          : {},
      };
    });
    const images: HTMLImageElement[] = [];
    const decode = (url: string, id?: string) => {
      const image = new Image();
      images.push(image);
      const publish = (value: DecodedImage) => {
        if (!active) return;
        setDecoded((current) =>
          id
            ? { ...current, results: { ...current.results, [id]: value } }
            : { ...current, original: value },
        );
      };
      image.onload = () =>
        publish({
          url,
          width: image.naturalWidth,
          height: image.naturalHeight,
        });
      image.onerror = () =>
        publish({
          url,
          width: 0,
          height: 0,
          error: "图像读取失败，请检查连接或重新打开任务。",
        });
      image.src = url;
    };
    decode(original.url);
    for (const item of items)
      if (item.sourceKey === imageKey) decode(item.url, item.id);
    return () => {
      active = false;
      for (const image of images) {
        image.onload = null;
        image.onerror = null;
        image.src = "";
      }
    };
  }, [descriptor, imageKey, original.url]);

  useEffect(() => {
    if (previousSource.current !== imageKey) {
      previousSource.current = imageKey;
      hadResults.current = false;
      pointers.current.clear();
      setDragging(false);
      setSplit(50);
      setSelectedId("");
      setView({ fit: true, scale: 1, center: { x: 0, y: 0 } });
      setMode(initialMode ?? "original");
    }
    if (eligible.length && !hadResults.current)
      setMode(initialMode ?? "slider");
    hadResults.current = eligible.length > 0;
  }, [eligible.length, imageKey, initialMode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const observer = new ResizeObserver(([entry]) =>
      setViewport({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      }),
    );
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);

  const localPoint = useCallback(
    (client: Point): Point => {
      const bounds = canvasRef.current?.getBoundingClientRect();
      if (!bounds) return { x: pane.width / 2, y: pane.height / 2 };
      let x = client.x - bounds.left;
      if (mode === "side" && x > pane.width) x -= pane.width + 1;
      return { x, y: client.y - bounds.top };
    },
    [mode, pane],
  );

  const zoom = useCallback(
    (factor: number, client?: Point) => {
      if (!ready) return;
      const point = client
        ? localPoint(client)
        : { x: pane.width / 2, y: pane.height / 2 };
      setView((current) => {
        const actual = resolveView(current);
        const scale = Math.max(
          minScale,
          Math.min(maxScale, actual.scale * factor),
        );
        return {
          ...zoomAtPoint(actual, scale, point, dimensions, pane),
          fit: false,
        };
      });
    },
    [dimensions, localPoint, maxScale, minScale, pane, ready, resolveView],
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const wheel = (event: WheelEvent) => {
      if (!ready) return;
      event.preventDefault();
      const unit =
        event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? pane.height : 1;
      zoom(
        Math.exp(-Math.max(-300, Math.min(300, event.deltaY * unit)) / 500),
        { x: event.clientX, y: event.clientY },
      );
    };
    canvas.addEventListener("wheel", wheel, { passive: false });
    return () => canvas.removeEventListener("wheel", wheel);
  }, [pane.height, ready, zoom]);

  const fit = () =>
    setView({
      fit: true,
      scale: fittedScale,
      center: { x: dimensions.width / 2, y: dimensions.height / 2 },
    });
  const actualSize = () =>
    setView((current) => ({
      ...zoomAtPoint(
        resolveView(current),
        1,
        { x: pane.width / 2, y: pane.height / 2 },
        dimensions,
        pane,
      ),
      fit: false,
    }));
  const endPointer = (event: PointerEvent<HTMLDivElement>) => {
    pointers.current.delete(event.pointerId);
    if (!pointers.current.size) setDragging(false);
  };
  const startPointer = (event: PointerEvent<HTMLDivElement>) => {
    if (!ready || (event.pointerType === "mouse" && event.button !== 0)) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    setDragging(true);
  };
  const movePointer = (event: PointerEvent<HTMLDivElement>) => {
    const previous = pointers.current.get(event.pointerId);
    if (!previous || !ready) return;
    const oldPositions = [...pointers.current.values()];
    pointers.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    const positions = [...pointers.current.values()];
    if (positions.length === 1) {
      setView((current) => ({
        ...panView(
          resolveView(current),
          { x: event.clientX - previous.x, y: event.clientY - previous.y },
          dimensions,
          pane,
        ),
        fit: false,
      }));
    } else if (positions.length === 2 && oldPositions.length === 2) {
      const midpoint = (points: Point[]) => ({
        x: (points[0].x + points[1].x) / 2,
        y: (points[0].y + points[1].y) / 2,
      });
      const distance = (points: Point[]) =>
        Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
      const oldPoint = localPoint(midpoint(oldPositions));
      const newPoint = localPoint(midpoint(positions));
      const ratio = Math.max(
        0.5,
        Math.min(2, distance(positions) / Math.max(1, distance(oldPositions))),
      );
      setView((current) => {
        const actual = resolveView(current);
        const anchor = pointToImage(oldPoint, actual, pane);
        const scale = Math.min(
          maxScale,
          Math.max(minScale, actual.scale * ratio),
        );
        return {
          ...clampView(
            {
              scale,
              center: {
                x: anchor.x - (newPoint.x - pane.width / 2) / scale,
                y: anchor.y - (newPoint.y - pane.height / 2) / scale,
              },
            },
            dimensions,
            pane,
          ),
          fit: false,
        };
      });
    }
  };
  const canvasKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.target !== event.currentTarget || !ready) return;
    const delta = event.shiftKey ? 100 : 40;
    const direction: Record<string, Point> = {
      ArrowLeft: { x: delta, y: 0 },
      ArrowRight: { x: -delta, y: 0 },
      ArrowUp: { x: 0, y: delta },
      ArrowDown: { x: 0, y: -delta },
    };
    if (direction[event.key]) {
      event.preventDefault();
      setView((current) => ({
        ...panView(
          resolveView(current),
          direction[event.key],
          dimensions,
          pane,
        ),
        fit: false,
      }));
    } else if (["+", "=", "-", "_", "0", "1", "Home"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "0" || event.key === "Home") fit();
      else if (event.key === "1") actualSize();
      else zoom(event.key === "+" || event.key === "=" ? 1.25 : 0.8);
    }
  };
  const updateSplit = (clientX: number) => {
    const bounds = canvasRef.current?.getBoundingClientRect();
    if (bounds)
      setSplit(
        Math.min(
          100,
          Math.max(0, ((clientX - bounds.left) / bounds.width) * 100),
        ),
      );
  };
  const sliderKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 10 : 1;
    const changes: Record<string, number> = {
      ArrowLeft: -step,
      ArrowDown: -step,
      ArrowRight: step,
      ArrowUp: step,
    };
    if (event.key in changes || event.key === "Home" || event.key === "End") {
      event.preventDefault();
      event.stopPropagation();
      setSplit((current) =>
        event.key === "Home"
          ? 0
          : event.key === "End"
            ? 100
            : Math.max(0, Math.min(100, current + changes[event.key])),
      );
    }
  };
  const picture = (asset: ViewerImage) => (
    <img
      src={asset.url}
      alt={asset.label}
      draggable={false}
      className={styles.picture}
      style={rect as CSSProperties}
    />
  );
  let notice = statusText ?? "滚轮缩放 · 拖动平移";
  if (source && !sourceMetadataMatches)
    notice = "原图尺寸与记录不一致，已停用对比。";
  else if (selected && resultImage?.error) notice = resultImage.error;
  else if (resultDecoded && !resultMetadataMatches)
    notice = "结果尺寸与记录不一致，请重新打开任务。";
  else if (canShowResult && !aligned)
    notice = "结果与原图尺寸不同，已停用对比；可以单独查看。";
  else if (results.some((result) => result.sourceKey !== imageKey))
    notice = "其他图像的结果已排除。";

  return (
    <section className={styles.viewer} aria-label="图像观察工作区">
      <div className={styles.toolbar} role="toolbar" aria-label="图像观察工具">
        <div className={styles.modeGroup} aria-label="观察模式">
          {modeOrder.map((item) => (
            <button
              key={item}
              type="button"
              className={styles.toolButton}
              aria-pressed={mode === item}
              disabled={
                item === "result"
                  ? !canShowResult
                  : item === "slider" || item === "side"
                    ? !aligned
                    : false
              }
              onClick={() => {
                if (controlledMode === undefined) setMode(item);
                onModeChange?.(item);
              }}
            >
              {MODE_LABELS[item]}
            </button>
          ))}
        </div>
        {eligible.length > 1 && (
          <label className={styles.resultSelector}>
            结果
            <select
              aria-label="选择对比结果"
              value={selected?.id ?? ""}
              onChange={(event) => {
                if (selectedResultId === undefined)
                  setSelectedId(event.target.value);
                onResultChange?.(event.target.value);
              }}
            >
              {eligible.map((result) => (
                <option key={result.id} value={result.id}>
                  {result.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className={styles.zoomGroup}>
          <button
            type="button"
            className={styles.toolButton}
            disabled={!ready}
            onClick={fit}
            aria-pressed={viewState.fit}
          >
            适应窗口
          </button>
          <button
            type="button"
            className={styles.toolButton}
            disabled={!ready}
            onClick={actualSize}
            aria-pressed={!viewState.fit && view.scale === 1}
          >
            100%
          </button>
          <button
            type="button"
            className={styles.iconButton}
            disabled={!ready || view.scale <= minScale}
            onClick={() => zoom(0.8)}
            aria-label="缩小图像"
          >
            −
          </button>
          <output className={styles.zoomValue} aria-label="当前缩放比例">
            {ready ? `${Math.round(view.scale * 100)}%` : "—"}
          </output>
          <button
            type="button"
            className={styles.iconButton}
            disabled={!ready || view.scale >= maxScale}
            onClick={() => zoom(1.25)}
            aria-label="放大图像"
          >
            +
          </button>
        </div>
      </div>
      <div
        ref={canvasRef}
        className={`${styles.canvas} ${dragging ? styles.dragging : ""}`}
        tabIndex={0}
        role="region"
        aria-label="图像观察画布"
        aria-describedby={descriptionId}
        onPointerDown={startPointer}
        onPointerMove={movePointer}
        onPointerUp={endPointer}
        onPointerCancel={endPointer}
        onLostPointerCapture={endPointer}
        onKeyDown={canvasKey}
      >
        {!ready ? (
          <div
            className={styles.loading}
            role={source?.error ? "alert" : "status"}
          >
            {source?.error ?? "正在载入图像"}
          </div>
        ) : mode === "side" && selected ? (
          <div className={styles.sideBySide}>
            <div className={styles.pane}>
              {picture(original)}
              <span className={styles.sourceLabel}>{original.label}</span>
            </div>
            <div className={styles.pane}>
              {picture(selected)}
              <span className={styles.sourceLabel}>{selected.label}</span>
            </div>
          </div>
        ) : (
          <div className={styles.pane}>
            {picture(mode === "result" && selected ? selected : original)}
            {mode === "slider" && selected ? (
              <>
                <div
                  className={styles.comparisonOverlay}
                  style={{ clipPath: `inset(0 0 0 ${split}%)` }}
                >
                  {picture(selected)}
                </div>
                <span className={styles.sourceLabel}>{original.label}</span>
                <span className={`${styles.sourceLabel} ${styles.rightLabel}`}>
                  {selected.label}
                </span>
                <div
                  className={styles.comparisonDivider}
                  style={{ left: `${split}%` }}
                  aria-hidden="true"
                />
                <div
                  className={styles.comparisonHandle}
                  style={{
                    left: Math.max(
                      22,
                      Math.min(
                        viewport.width - 22,
                        (viewport.width * split) / 100,
                      ),
                    ),
                  }}
                  role="slider"
                  tabIndex={0}
                  aria-label="原图与结果对比位置"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(split)}
                  aria-valuetext={`分隔线位置 ${Math.round(split)}%`}
                  onKeyDown={sliderKey}
                  onPointerDown={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    event.currentTarget.focus({ preventScroll: true });
                    event.currentTarget.setPointerCapture(event.pointerId);
                    sliderPointer.current = event.pointerId;
                    const bounds = canvasRef.current?.getBoundingClientRect();
                    sliderOffset.current = bounds
                      ? event.clientX -
                        (bounds.left + (bounds.width * split) / 100)
                      : 0;
                  }}
                  onPointerMove={(event) => {
                    event.stopPropagation();
                    if (sliderPointer.current === event.pointerId)
                      updateSplit(event.clientX - sliderOffset.current);
                  }}
                  onPointerUp={(event) => {
                    event.stopPropagation();
                    sliderPointer.current = null;
                  }}
                  onPointerCancel={() => {
                    sliderPointer.current = null;
                  }}
                  onLostPointerCapture={() => {
                    sliderPointer.current = null;
                  }}
                >
                  <span className={styles.handleThumb} aria-hidden="true">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <path d="m9 8-4 4 4 4m6-8 4 4-4 4" />
                    </svg>
                  </span>
                </div>
              </>
            ) : (
              <span className={styles.sourceLabel}>
                {mode === "result" && selected
                  ? selected.label
                  : original.label}
              </span>
            )}
          </div>
        )}
      </div>
      <div className={styles.footer}>
        <span className={styles.dimensions}>
          {ready
            ? `${dimensions.width} × ${dimensions.height} px`
            : "图像尺寸载入中"}
        </span>
        <span className={styles.notice} role="status" title={notice}>
          {notice}
        </span>
      </div>
      <p id={descriptionId} className={styles.srOnly}>
        聚焦画布后，方向键平移，加减键缩放，0 或 Home 适应窗口，1
        按原始像素查看。对比滑块使用方向键，Home 和 End
        到达两端。触摸支持拖动和双指缩放。
      </p>
    </section>
  );
}
