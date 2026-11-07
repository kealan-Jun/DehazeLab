import type { Batch, Health, Item, Model } from "../api";
import { batchStatus, formatDate, isActive, modelNames } from "../domain";
import Icon from "./Icon";
import MethodSelector from "./MethodSelector";
import TaskStatus from "./TaskStatus";
interface Props {
  name?: string;
  count: number;
  dimensions?: [number, number];
  models: Model[];
  selected: string[];
  onMethods: (ids: string[]) => void;
  health: Health | null;
  connection: "loading" | "connected" | "offline";
  batch: Batch | null;
  items: Item[];
  busy: boolean;
  actionBusy: boolean;
  onStart: () => void;
  onAction: (action: "cancel" | "retry") => void;
  onUpload: () => void;
  onCompare: () => void;
}
export default function ProcessingPanel({
  name,
  count,
  dimensions,
  models,
  selected,
  onMethods,
  health,
  connection,
  batch,
  items,
  busy,
  actionBusy,
  onStart,
  onAction,
  onUpload,
  onCompare,
}: Props) {
  const active = isActive(batch);
  const cancelling = batch?.items.some(
    (item) => item.status === "running" && item.cancel_requested,
  );
  const output = items.find(
    (item) => item.status === "succeeded" && item.download_url,
  );
  const disabled =
    busy ||
    active ||
    !count ||
    !selected.length ||
    connection !== "connected" ||
    !health?.worker_alive;
  return (
    <>
      <div className="panel-scroll">
        <section className="panel-section current-image">
          <h2>当前图像</h2>
          {name ? (
            <>
              <p className="current-file">{name}</p>
              <p className="helper-text">
                {dimensions
                  ? `${dimensions[0]} × ${dimensions[1]} px`
                  : "尺寸待解码"}
                {count > 1 ? ` · ${count} 张图像` : ""}
              </p>
            </>
          ) : (
            <p className="helper-text">尚未选择图像</p>
          )}
        </section>
        <MethodSelector
          models={models}
          selected={selected}
          onChange={onMethods}
          maximum={health?.limits.max_models ?? 1}
          disabled={busy || active || connection !== "connected"}
          loading={connection === "loading"}
        />
        {batch && (
          <section className="panel-section task-feedback">
            <div className="section-heading">
              <h2>当前任务</h2>
              <TaskStatus
                status={batch.status}
                cancelled={cancelling}
                expired={batch.expired}
              />
            </div>
            <p className="task-count">
              {batch.completed} / {batch.total}
              <span>已结束</span>
            </p>
            <progress
              max={batch.total}
              value={batch.completed}
              aria-label="已结束任务数"
            />
            <p className="helper-text">
              成功 {batch.succeeded} · 失败 {batch.failed} · 取消{" "}
              {batch.cancelled}
            </p>
            {cancelling && (
              <p className="inline-warning">
                取消请求已保存。当前调用结束后生效。
              </p>
            )}
            {batch.partial_failure && (
              <p className="inline-warning">
                部分图像处理失败。ZIP 包含 {batch.succeeded} 个成功结果。
              </p>
            )}
            {batch.expired && (
              <p className="inline-warning">结果已过期，请重新上传图像。</p>
            )}
            {items
              .filter((item) => item.error_message)
              .map((item) => (
                <p className="inline-error" key={item.id}>
                  {modelNames[item.model_id]}：{item.error_message}
                </p>
              ))}
            {!batch.expired &&
              batch.failed > 0 &&
              batch.attempt < (health?.retry_limit ?? 2) && (
                <button
                  className="button compact"
                  disabled={actionBusy || active}
                  onClick={() => onAction("retry")}
                >
                  <Icon name="refresh" size={16} />
                  重试失败项
                </button>
              )}
            {output && !batch.expired && (
              <div className="result-actions">
                <button className="button compact" onClick={onCompare}>
                  <Icon name="compare" size={16} />
                  比较结果
                </button>
                <a
                  className="button compact"
                  href={output.download_url ?? undefined}
                >
                  <Icon name="download" size={16} />
                  下载当前结果
                </a>
              </div>
            )}
            {!batch.expired && batch.total > 1 && batch.succeeded > 0 && (
              <div className="result-actions">
                <a
                  className="button compact"
                  href={`/api/jobs/${batch.id}/download`}
                >
                  <Icon name="download" size={16} />
                  下载批量结果 ZIP
                </a>
              </div>
            )}
            <details className="compact-details">
              <summary>任务详情</summary>
              <dl className="details-list">
                <dt>状态</dt>
                <dd>{batchStatus(batch)}</dd>
                <dt>提交时间</dt>
                <dd>{formatDate(batch.created)}</dd>
                <dt>保留至</dt>
                <dd>{formatDate(batch.expires)}</dd>
                <dt>任务编号</dt>
                <dd>{batch.id}</dd>
                {items.map((item) => (
                  <div className="detail-method" key={item.id}>
                    <strong>{modelNames[item.model_id]}</strong>
                    <p>
                      耗时：
                      {item.metadata?.elapsed_seconds !== undefined
                        ? `${item.metadata.elapsed_seconds.toFixed(3)} s`
                        : "尚未完成"}
                    </p>
                    <p>
                      设备：{item.metadata?.device?.toUpperCase() ?? "尚未执行"}
                    </p>
                    <p>运行编号：{item.metadata?.run_id ?? "尚未生成"}</p>
                    <p>
                      权重校验：
                      {item.metadata?.weight_sha256 ?? "不适用 / 尚未生成"}
                    </p>
                  </div>
                ))}
              </dl>
            </details>
          </section>
        )}
        {!batch && (
          <p className="panel-note">
            选择图像和方法后开始处理。输出保持原图尺寸。
          </p>
        )}
      </div>
      <footer className="panel-submit">
        {connection === "offline" && (
          <p className="inline-error">服务未连接，请重新连接后提交。</p>
        )}
        {active ? (
          <button
            className="button primary main-action"
            onClick={() => onAction("cancel")}
            disabled={actionBusy || cancelling}
          >
            {cancelling ? "取消中" : "取消处理"}
          </button>
        ) : output && !batch?.expired && count === 0 ? (
          <>
            <a
              className="button primary main-action"
              href={output.download_url ?? undefined}
            >
              <Icon name="download" size={18} />
              下载结果
            </a>
            <button className="button main-action" onClick={onUpload}>
              <Icon name="upload" size={18} />
              上传图像
            </button>
          </>
        ) : (
          <button
            className="button primary main-action"
            disabled={disabled}
            onClick={onStart}
          >
            {busy ? "正在提交…" : "开始去雾"}
            {!busy && <Icon name="arrow" size={18} />}
          </button>
        )}
        {!active && count > 0 && (
          <p className="submit-summary">
            {count} 张图像 · {selected.length} 种方法
          </p>
        )}
      </footer>
    </>
  );
}
