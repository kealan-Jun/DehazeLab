import { useEffect, useRef, useState } from "react";
import type { DragEvent } from "react";
import type { Batch, Health, Model } from "../api";
import type { JobSource } from "../domain";
import {
  batchStatus,
  comparisonResults,
  isActive,
  modelNames,
} from "../domain";
import type { UploadEntry } from "../hooks/useUploads";
import ImageViewer from "../components/ImageViewer";
import type { ViewerMode } from "../components/ImageViewer";
import ProcessingPanel from "../components/ProcessingPanel";
import ResultFilmstrip from "../components/ResultFilmstrip";
import Icon from "../components/Icon";
import { containTab } from "../components/focus";
interface Props {
  uploads: UploadEntry[];
  sources: JobSource[];
  selectedId: string;
  onSelect: (id: string) => void;
  onRemove: (id: string) => void;
  onFiles: (files: File[]) => void;
  onUpload: () => void;
  models: Model[];
  methods: string[];
  onMethods: (methods: string[]) => void;
  health: Health | null;
  connection: "loading" | "connected" | "offline";
  batch: Batch | null;
  busy: boolean;
  actionBusy: boolean;
  onStart: () => void;
  onAction: (action: "cancel" | "retry") => void;
  notice: string;
  error: string;
  onDismissError: () => void;
}
export default function ImageWorkspace(props: Props) {
  const { uploads, sources, selectedId, batch } = props;
  const source = sources.find((entry) => entry.id === selectedId) ?? sources[0];
  const upload = uploads.find((entry) => entry.id === selectedId) ?? uploads[0];
  const currentId = source?.id ?? upload?.id ?? "empty";
  const currentName = source?.filename ?? upload?.file.name;
  const originalUrl =
    source?.originalUrl ?? (upload?.invalid ? null : upload?.url);
  const results = source ? comparisonResults(source) : [];
  const [resultId, setResultId] = useState("");
  const [mode, setMode] = useState<ViewerMode>("original");
  const [panelOpen, setPanelOpen] = useState(false);
  const [drag, setDrag] = useState(false);
  const panelButton = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const chosenResult =
    results.find((item) => item.id === resultId) ?? results[0];
  useEffect(() => {
    setResultId("");
    setMode("original");
  }, [currentId]);
  const chosenResultId = chosenResult?.id;
  useEffect(() => {
    if (chosenResultId)
      setMode((previous) => (previous === "original" ? "slider" : previous));
  }, [chosenResultId]);
  useEffect(() => {
    if (!panelOpen) return;
    closeButton.current?.focus();
    function key(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setPanelOpen(false);
        panelButton.current?.focus();
      } else containTab(event, panelRef.current);
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [panelOpen]);
  const blocked = props.busy || isActive(batch);
  function closePanel() {
    setPanelOpen(false);
    panelButton.current?.focus();
  }
  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDrag(false);
    if (!blocked) props.onFiles(Array.from(event.dataTransfer.files));
  }
  const entries = sources.length
    ? sources.map((entry) => ({
        id: entry.id,
        name: entry.filename,
        thumbnail:
          entry.items.find((item) => item.status === "succeeded")?.output_url ??
          entry.originalUrl,
        items: entry.items,
      }))
    : uploads.map((entry) => ({
        id: entry.id,
        name: entry.file.name,
        thumbnail: entry.url,
        invalid: entry.invalid,
        removable: true,
      }));
  return (
    <div className="workspace-layout">
      <div className="workspace-observer">
        <div
          className={`workspace-canvas ${drag ? "drag-over" : ""}`}
          onDragOver={(event) => {
            event.preventDefault();
            if (!blocked) setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={drop}
        >
          {originalUrl ? (
            <ImageViewer
              original={{
                url: originalUrl,
                label: "原图",
                width: source?.width ?? upload?.width ?? undefined,
                height: source?.height ?? upload?.height ?? undefined,
              }}
              results={results.map((item) => ({
                id: item.id,
                sourceKey: currentId,
                url: item.output_url!,
                label: modelNames[item.model_id] ?? item.model_id,
                width: item.width!,
                height: item.height!,
              }))}
              imageKey={currentId}
              selectedResultId={chosenResult?.id}
              onResultChange={setResultId}
              mode={mode}
              onModeChange={setMode}
              statusText={batch ? batchStatus(batch) : "待提交"}
            />
          ) : (
            <div className="canvas-empty">
              <Icon name="image" size={44} />
              <h2>
                {batch?.expired
                  ? "结果已过期"
                  : upload?.invalid ||
                      source?.items.some((item) => item.status === "failed")
                    ? "图像无法预览"
                    : "上传图像开始处理"}
              </h2>
              <p>
                {batch?.expired
                  ? "重新上传图像后可以继续处理。"
                  : upload?.invalid || source
                    ? "请检查文件内容，或重新上传有效图像。"
                    : "拖放图像到画布，或选择本地文件。"}
              </p>
              <button
                className="button primary canvas-upload"
                onClick={props.onUpload}
                disabled={blocked}
              >
                <Icon name="upload" size={18} />
                上传图像
              </button>
              {props.health && !upload && !source && (
                <small>
                  PNG、JPEG、WebP · 每张 ≤{" "}
                  {(
                    props.health.limits.max_file_bytes /
                    1024 /
                    1024
                  ).toLocaleString("zh-CN")}{" "}
                  MiB · 最多 {props.health.limits.max_batch_files} 张
                </small>
              )}
            </div>
          )}
          {drag && <div className="drop-indicator">松开以载入图像</div>}
        </div>
        {entries.length > 1 && (
          <ResultFilmstrip
            entries={entries}
            selected={currentId}
            onSelect={props.onSelect}
            onRemove={props.onRemove}
            disabled={blocked}
          />
        )}
        {(props.error || props.notice) && (
          <div
            className={`workspace-message ${props.error ? "is-error" : ""}`}
            role={props.error ? "alert" : "status"}
          >
            <span>{props.error || props.notice}</span>
            {props.error && (
              <button
                className="icon-button"
                aria-label="关闭错误"
                onClick={props.onDismissError}
              >
                <Icon name="close" size={16} />
              </button>
            )}
          </div>
        )}
      </div>
      <button
        ref={panelButton}
        className="mobile-panel-toggle button primary"
        aria-expanded={panelOpen}
        aria-controls="processing-panel"
        onClick={() => setPanelOpen(true)}
      >
        <Icon name="settings" size={18} />
        处理选项{batch ? ` · ${batchStatus(batch)}` : ""}
      </button>
      {panelOpen && (
        <button
          className="panel-backdrop"
          aria-label="关闭处理选项"
          onClick={closePanel}
        />
      )}
      <aside
        ref={panelRef}
        className={`processing-panel ${panelOpen ? "panel-open" : ""}`}
        id="processing-panel"
        aria-label="处理选项"
      >
        <div className="mobile-panel-heading">
          <h2>处理选项</h2>
          <button
            ref={closeButton}
            className="icon-button"
            aria-label="关闭处理选项"
            onClick={closePanel}
          >
            <Icon name="close" />
          </button>
        </div>
        <ProcessingPanel
          name={currentName}
          count={uploads.length}
          dimensions={
            source?.width && source.height
              ? [source.width, source.height]
              : upload?.width && upload.height
                ? [upload.width, upload.height]
                : undefined
          }
          models={props.models}
          selected={props.methods}
          onMethods={props.onMethods}
          health={props.health}
          connection={props.connection}
          batch={batch}
          items={
            chosenResult
              ? [
                  chosenResult,
                  ...source!.items.filter(
                    (item) =>
                      item.id !== chosenResult.id &&
                      item.status !== "succeeded",
                  ),
                ]
              : (source?.items ?? [])
          }
          busy={props.busy}
          actionBusy={props.actionBusy}
          onStart={props.onStart}
          onAction={props.onAction}
          onUpload={props.onUpload}
          onCompare={() => {
            setMode("slider");
            closePanel();
          }}
        />
      </aside>
    </div>
  );
}
