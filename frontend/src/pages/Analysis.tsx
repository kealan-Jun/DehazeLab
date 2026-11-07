import { useMemo, useState } from "react";
import type { Reports } from "../api";
import { decodeReport, modelNames, trainingStatusLabel } from "../domain";
import Icon from "../components/Icon";
import VerifiedResults from "../components/VerifiedResults";
interface Props {
  reports: Reports | null;
  loading: boolean;
  error: string;
  onRefresh: () => void;
}
export default function Analysis({
  reports,
  loading,
  error,
  onRefresh,
}: Props) {
  const summary = decodeReport(
    reports?.reports.find((report) => report.name === "experiment_summary.json")
      ?.data,
  );
  const evaluations = useMemo(
    () =>
      Array.isArray(summary.evaluations)
        ? summary.evaluations.map(decodeReport)
        : [],
    [summary.evaluations],
  );
  const [selection, setSelection] = useState("");
  const evaluation =
    evaluations.find((entry) => entry.evaluation_id === selection) ??
    evaluations[0];
  const models = decodeReport(evaluation?.models);
  const rows = Object.entries(models).map(([id, value]) => ({
    id,
    values: decodeReport(value),
  }));
  const runs = Array.isArray(summary.runs)
    ? summary.runs.map(decodeReport)
    : [];
  const metric = (value: unknown, digits = 3) =>
    typeof value === "number" && Number.isFinite(value)
      ? value.toFixed(digits)
      : "未记录";
  return (
    <div className="standard-page">
      <div className="page-title">
        <div>
          <h2>实验分析</h2>
          <p>评价数据来自同一实验报告，按运行与数据协议追溯。</p>
        </div>
        <button className="button" onClick={onRefresh} disabled={loading}>
          <Icon name="refresh" size={17} />
          刷新报告
        </button>
      </div>
      {error && (
        <p className="page-error" role="alert">
          {error}
        </p>
      )}
      <VerifiedResults summary={summary} />
      {!reports && loading ? (
        <p className="page-empty" role="status">
          正在读取实验报告…
        </p>
      ) : !evaluations.length ? (
        <section className="analysis-empty">
          <Icon name="chart" size={38} />
          <h3>尚无正式评价结果</h3>
          <p>
            正式训练或最终评价尚未完成。完成后将显示模型对比、消融和开销数据。
          </p>
          <p>用户上传图像没有清晰参考时，不计算 PSNR、SSIM。</p>
        </section>
      ) : (
        <>
          <label className="evaluation-filter">
            评价记录
            <select
              value={String(evaluation?.evaluation_id ?? "")}
              onChange={(event) => setSelection(event.target.value)}
            >
              {evaluations.map((entry, index) => (
                <option key={index} value={String(entry.evaluation_id)}>
                  {String(entry.evaluation_id)}
                </option>
              ))}
            </select>
          </label>
          <p className="protocol-note">
            单位：PSNR 为 dB，SSIM
            无量纲，耗时为秒。质量指标是逐图均值；样本数及运行信息见下表。未完成独立重复时不生成误差条。
          </p>
          <div
            className="table-scroll"
            tabIndex={0}
            role="region"
            aria-label="评价指标表"
          >
            <table className="data-table">
              <thead>
                <tr>
                  <th>方法</th>
                  <th>PSNR ↑</th>
                  <th>SSIM ↑</th>
                  <th>平均耗时</th>
                  <th>实际 / 预期样本</th>
                  <th>运行编号</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{modelNames[row.id.split("@")[0]] ?? row.id}</td>
                    <td className="numeric">
                      {metric(row.values.mean_per_image_psnr)}
                    </td>
                    <td className="numeric">
                      {metric(row.values.mean_per_image_ssim, 4)}
                    </td>
                    <td className="numeric">
                      {metric(row.values.mean_elapsed_seconds)}
                    </td>
                    <td>
                      {String(row.values.actual_count ?? "未记录")} /{" "}
                      {String(row.values.expected_count ?? "未记录")}
                    </td>
                    <td className="code-value">
                      {String(row.values.run_id ?? "未记录")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {runs.length > 0 && (
        <section className="report-section">
          <h3>训练运行状态</h3>
          <div
            className="table-scroll"
            role="region"
            tabIndex={0}
            aria-label="训练运行表"
          >
            <table className="data-table">
              <thead>
                <tr>
                  <th>运行编号</th>
                  <th>类型</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run, index) => (
                  <tr key={index}>
                    <td className="code-value">
                      {String(run.run_id ?? "未记录")}
                    </td>
                    <td>
                      {run.training_kind === "formal_real"
                        ? "正式真实数据训练"
                        : "流程检查，不能用于研究结论"}
                    </td>
                    <td>{trainingStatusLabel(run.status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {reports?.reports.map((report) => (
        <details className="report-source compact-details" key={report.name}>
          <summary>报告详情：{report.name}</summary>
          <pre>{JSON.stringify(report.data, null, 2)}</pre>
        </details>
      ))}
    </div>
  );
}
