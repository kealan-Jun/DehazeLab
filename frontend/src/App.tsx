import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Batch, Reports } from "./api";
import { request, submit } from "./api";
import type { Page } from "./domain";
import { isActive, jobSources } from "./domain";
import useService from "./hooks/useService";
import useResource from "./hooks/useResource";
import useUploads from "./hooks/useUploads";
import AppShell from "./components/AppShell";
import Icon from "./components/Icon";
import ImageWorkspace from "./pages/ImageWorkspace";
import TaskRecords from "./pages/TaskRecords";
import Methods from "./pages/Methods";
import Analysis from "./pages/Analysis";
export default function App() {
  const [page, setPage] = useState<Page>("workspace");
  const service = useService();
  const history = useResource<Batch[]>("/api/jobs", page === "history", 4000);
  const reports = useResource<Reports>(
    "/api/reports",
    page === "reports" || page === "models",
  );
  const [files, setFiles] = useState<File[]>([]);
  const uploads = useUploads(files);
  const [methods, setMethods] = useState<string[]>([]);
  const [batch, setBatch] = useState<Batch | null>(null);
  const sources = useMemo(() => (batch ? jobSources(batch) : []), [batch]);
  const [selectedId, setSelectedId] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const generation = useRef(0);
  const submitting = useRef(false);
  const acting = useRef(false);
  useEffect(() => {
    setMethods((previous) => {
      const ready = previous.filter((id) =>
        service.models.some(
          (model) => model.model_id === id && model.available,
        ),
      );
      const next = ready.length
        ? ready
        : service.models
            .filter((model) => model.available)
            .slice(0, 1)
            .map((model) => model.model_id);
      return previous.join(",") === next.join(",") ? previous : next;
    });
  }, [service.models]);
  const batchId = batch?.id;
  const active = isActive(batch);
  useEffect(() => {
    if (page !== "workspace" || !batchId) return;
    let disposed = false;
    let timer: number | undefined;
    let controller: AbortController | null = null;
    async function poll() {
      controller = new AbortController();
      try {
        const next = await request<Batch>(`/api/jobs/${batchId}`, {
          signal: controller.signal,
        });
        if (!disposed) {
          setBatch((previous) => (previous?.id === batchId ? next : previous));
          if (isActive(next))
            timer = window.setTimeout(() => void poll(), 1200);
        }
      } catch (exc) {
        if (
          !disposed &&
          !(exc instanceof DOMException && exc.name === "AbortError")
        ) {
          setError(exc instanceof Error ? exc.message : String(exc));
          if (active) timer = window.setTimeout(() => void poll(), 3000);
        }
      }
    }
    void poll();
    return () => {
      disposed = true;
      controller?.abort();
      window.clearTimeout(timer);
    };
  }, [batchId, active, page]);
  const navigate = useCallback((next: Page) => {
    setPage(next);
    setError("");
    setNotice("");
  }, []);
  function chooseFiles(next: File[]) {
    if (submitting.current || isActive(batch)) {
      setError("当前任务尚未结束。取消处理或等待完成后再上传。");
      return;
    }
    if (!next.length) return;
    if (service.health && next.length > service.health.limits.max_batch_files) {
      setError(
        `每批最多 ${service.health.limits.max_batch_files} 张图像，请减少文件数量。`,
      );
      return;
    }
    if (
      service.health &&
      next.some((file) => file.size > service.health!.limits.max_file_bytes)
    ) {
      setError(
        `有图像超过 ${(service.health.limits.max_file_bytes / 1024 / 1024).toLocaleString("zh-CN")} MiB，请缩小文件后上传。`,
      );
      return;
    }
    generation.current += 1;
    setFiles(next);
    setBatch(null);
    setSelectedId("");
    setError("");
    setNotice("");
    setPage("workspace");
  }
  function remove(id: string) {
    const index = uploads.findIndex((entry) => entry.id === id);
    if (index < 0 || submitting.current || isActive(batch)) return;
    generation.current += 1;
    setFiles((previous) =>
      previous.filter((_, position) => position !== index),
    );
    setSelectedId("");
    setNotice("");
  }
  function openBatch(next: Batch) {
    generation.current += 1;
    setFiles([]);
    setBatch(next);
    setMethods([...new Set(next.items.map((item) => item.model_id))]);
    setSelectedId("");
    setPage("workspace");
    setError("");
    setNotice("");
  }
  async function start() {
    if (
      submitting.current ||
      isActive(batch) ||
      !files.length ||
      !methods.length ||
      service.state !== "connected"
    )
      return;
    submitting.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    const version = generation.current;
    try {
      const next = await submit(files, methods);
      if (generation.current === version) {
        setFiles([]);
        setBatch(next);
        setSelectedId("");
        setNotice("任务已提交。");
      }
    } catch (exc) {
      if (generation.current === version)
        setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  async function action(kind: "cancel" | "retry", target: Batch = batch!) {
    if (!target || acting.current) return;
    acting.current = true;
    setActionBusy(true);
    setError("");
    const version = generation.current;
    try {
      const next = await request<Batch>(`/api/jobs/${target.id}/${kind}`, {
        method: "POST",
      });
      if (generation.current === version) {
        if (kind === "retry") openBatch(next);
        else
          setBatch((previous) =>
            previous?.id === target.id ? next : previous,
          );
        setNotice(
          kind === "cancel"
            ? "取消请求已保存，当前调用结束后生效。"
            : "失败项已重新提交。",
        );
      }
    } catch (exc) {
      if (generation.current === version)
        setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      acting.current = false;
      setActionBusy(false);
    }
  }
  const currentName =
    sources.find((source) => source.id === selectedId)?.filename ??
    sources[0]?.filename ??
    uploads.find((entry) => entry.id === selectedId)?.file.name ??
    uploads[0]?.file.name;
  return (
    <AppShell
      page={page}
      onNavigate={navigate}
      fileName={page === "workspace" ? currentName : undefined}
      health={service.health}
      connection={service.state}
      onReconnect={service.refresh}
      actions={
        page === "workspace" ? (
          <button
            className="button toolbar-upload"
            onClick={() => inputRef.current?.click()}
            disabled={busy || active}
          >
            <Icon name="upload" size={17} />
            上传图像
          </button>
        ) : undefined
      }
    >
      <input
        ref={inputRef}
        className="visually-hidden"
        type="file"
        multiple
        accept="image/png,image/jpeg,image/webp"
        aria-label="选择图像文件"
        onChange={(event) => {
          chooseFiles(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      {service.state === "offline" && (
        <div className="connection-banner" role="alert">
          <span>{service.error}</span>
          <button className="text-button" onClick={service.refresh}>
            重新连接
          </button>
        </div>
      )}
      {page === "workspace" ? (
        <ImageWorkspace
          uploads={uploads}
          sources={sources}
          selectedId={selectedId}
          onSelect={setSelectedId}
          onRemove={remove}
          onFiles={chooseFiles}
          onUpload={() => inputRef.current?.click()}
          models={service.models}
          methods={methods}
          onMethods={setMethods}
          health={service.health}
          connection={service.state}
          batch={batch}
          busy={busy}
          actionBusy={actionBusy}
          onStart={() => void start()}
          onAction={(kind) => void action(kind)}
          notice={notice}
          error={error}
          onDismissError={() => setError("")}
        />
      ) : page === "history" ? (
        <TaskRecords
          tasks={history.data}
          loading={history.loading}
          error={history.error || error}
          onRefresh={history.refresh}
          onOpen={openBatch}
          onRetry={(target) => void action("retry", target)}
          actionBusy={actionBusy}
          retryLimit={service.health?.retry_limit ?? 0}
        />
      ) : page === "models" ? (
        <Methods
          models={service.models}
          loading={service.state === "loading"}
          reports={reports.data}
          error={service.error}
        />
      ) : (
        <Analysis
          reports={reports.data}
          loading={reports.loading}
          error={reports.error}
          onRefresh={reports.refresh}
        />
      )}
    </AppShell>
  );
}
