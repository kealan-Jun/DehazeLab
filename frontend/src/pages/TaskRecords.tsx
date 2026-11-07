import { useMemo, useState } from "react";
import type { Batch } from "../api";
import { batchStatus, formatDate, isActive, modelNames } from "../domain";
import Icon from "../components/Icon";
import TaskStatus from "../components/TaskStatus";
interface Props {
  tasks: Batch[] | null;
  loading: boolean;
  error: string;
  onRefresh: () => void;
  onOpen: (batch: Batch) => void;
  onRetry: (batch: Batch) => void;
  actionBusy: boolean;
  retryLimit: number;
}
export default function TaskRecords({
  tasks,
  loading,
  error,
  onRefresh,
  onOpen,
  onRetry,
  actionBusy,
  retryLimit,
}: Props) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const filtered = useMemo(
    () =>
      tasks?.filter((batch) => {
        const matches =
          filter === "all" ||
          (filter === "expired" && batch.expired) ||
          (filter === "active" && isActive(batch)) ||
          (filter === batch.status && !batch.expired);
        return (
          matches &&
          `${batch.id} ${batch.items.map((item) => `${item.filename} ${modelNames[item.model_id]}`).join(" ")}`
            .toLowerCase()
            .includes(search.toLowerCase())
        );
      }) ?? [],
    [tasks, search, filter],
  );
  return (
    <div className="standard-page">
      <div className="page-title">
        <div>
          <h2>任务记录</h2>
          <p>查看处理状态、结果和失败原因。</p>
        </div>
        <button className="button" onClick={onRefresh} disabled={loading}>
          <Icon name="refresh" size={17} />
          刷新
        </button>
      </div>
      <div className="table-filters">
        <label>
          搜索
          <input
            type="search"
            placeholder="文件名、方法或任务编号"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <label>
          状态
          <select
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="all">全部状态</option>
            <option value="active">等待 / 处理中</option>
            <option value="succeeded">已完成</option>
            <option value="failed">处理失败</option>
            <option value="cancelled">已取消</option>
            <option value="expired">结果已过期</option>
          </select>
        </label>
      </div>
      {error && (
        <p className="page-error" role="alert">
          {error}
        </p>
      )}
      {!tasks && loading ? (
        <p className="page-empty" role="status">
          正在读取任务记录…
        </p>
      ) : !tasks ? (
        <div className="page-empty">
          任务记录尚未加载。
          <button className="button" onClick={onRefresh}>
            重新加载
          </button>
        </div>
      ) : !tasks.length ? (
        <div className="page-empty">
          <Icon name="history" size={36} />
          <h3>暂无任务记录</h3>
          <p>上传图像并开始去雾后，可以在这里查看结果。</p>
        </div>
      ) : (
        <>
          <div
            className="table-scroll"
            tabIndex={0}
            role="region"
            aria-label="任务记录表"
          >
            <table className="data-table">
              <thead>
                <tr>
                  <th>图像 / 批次</th>
                  <th>处理方法</th>
                  <th>状态</th>
                  <th>完成项</th>
                  <th>提交时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((batch) => (
                  <tr key={batch.id}>
                    <td>
                      <div className="record-image">
                        {batch.items[0]?.input_url ? (
                          <img
                            src={batch.items[0].input_url}
                            alt=""
                            loading="lazy"
                          />
                        ) : (
                          <span>
                            <Icon name="image" />
                          </span>
                        )}
                        <div>
                          <strong
                            className="long-name"
                            title={batch.items[0]?.filename}
                          >
                            {batch.items[0]?.filename ?? "图像任务"}
                          </strong>
                          <small>
                            {batch.total} 项
                            {batch.partial_failure ? " · 部分处理失败" : ""}
                            {batch.expired ? " · 文件已过期" : ""}
                          </small>
                        </div>
                      </div>
                    </td>
                    <td>
                      <span className="table-method">
                        {[
                          ...new Set(
                            batch.items.map(
                              (item) =>
                                modelNames[item.model_id] ?? item.model_id,
                            ),
                          ),
                        ].join("、")}
                      </span>
                    </td>
                    <td>
                      <TaskStatus
                        status={batch.status}
                        expired={batch.expired}
                        cancelled={batch.items.some(
                          (item) =>
                            item.status === "running" && item.cancel_requested,
                        )}
                      />
                      <span className="visually-hidden">
                        {batchStatus(batch)}
                      </span>
                    </td>
                    <td className="numeric">
                      {batch.completed} / {batch.total}
                    </td>
                    <td className="table-date">{formatDate(batch.created)}</td>
                    <td>
                      <div className="row-actions">
                        <button
                          className="text-button"
                          onClick={() => onOpen(batch)}
                        >
                          查看
                        </button>
                        {!batch.expired && batch.succeeded > 0 && (
                          <a href={`/api/jobs/${batch.id}/download`}>下载</a>
                        )}
                        {!batch.expired &&
                          !isActive(batch) &&
                          batch.failed > 0 &&
                          batch.attempt < retryLimit && (
                            <button
                              className="text-button"
                              disabled={actionBusy}
                              onClick={() => onRetry(batch)}
                            >
                              重试
                            </button>
                          )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!filtered.length && (
            <p className="page-empty">没有符合筛选条件的记录。</p>
          )}
          <p className="table-note">
            显示最近 {tasks.length} 个批次，最多返回 100
            批。文件保留期限以任务详情为准。
          </p>
        </>
      )}
    </div>
  );
}
