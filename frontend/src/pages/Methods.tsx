import type { Model, Reports } from "../api";
import { decodeReport, modelNames } from "../domain";
interface Props {
  models: Model[];
  loading: boolean;
  reports: Reports | null;
  error: string;
}
export default function Methods({ models, loading, reports, error }: Props) {
  const summary = decodeReport(
    reports?.reports.find((report) => report.name === "experiment_summary.json")
      ?.data,
  );
  const architectureData = Array.isArray(summary.architectures)
    ? summary.architectures.map(decodeReport)
    : [];
  return (
    <div className="standard-page">
      <div className="page-title">
        <div>
          <h2>模型与方法</h2>
          <p>查看方法用途、可用状态与模型来源。</p>
        </div>
      </div>
      {error && (
        <p role="alert" className="page-error">
          {error}
        </p>
      )}
      {loading ? (
        <p className="page-empty" role="status">
          正在读取方法…
        </p>
      ) : !models.length ? (
        <p className="page-empty">尚未获得模型登记信息，请重新连接服务。</p>
      ) : (
        <div
          className="table-scroll"
          role="region"
          tabIndex={0}
          aria-label="模型与方法表"
        >
          <table className="data-table methods-table">
            <thead>
              <tr>
                <th>方法</th>
                <th>用途</th>
                <th>可用状态</th>
                <th>版本与详情</th>
              </tr>
            </thead>
            <tbody>
              {[...models]
                .sort((a, b) => Number(b.available) - Number(a.available))
                .map((model) => (
                  <tr key={model.model_id}>
                    <td>
                      <strong>
                        {modelNames[model.model_id] ?? model.name}
                      </strong>
                    </td>
                    <td>
                      {model.model_id === "dcp_guided"
                        ? "传统图像去雾"
                        : model.model_id.startsWith("without_") ||
                            model.model_id === "dilation111"
                          ? "结构消融与受控比较"
                          : "神经网络去雾与对比"}
                    </td>
                    <td>
                      <span
                        className={`availability ${model.available ? "ready" : ""}`}
                      >
                        {model.available ? "可用" : "权重尚未就绪"}
                      </span>
                      {!model.available && (
                        <small className="method-reason">
                          {model.reason ?? "请检查模型登记。"}
                        </small>
                      )}
                    </td>
                    <td>
                      <details className="compact-details model-detail">
                        <summary>查看详情</summary>
                        <dl className="details-list">
                          <dt>架构</dt>
                          <dd>{model.architecture}</dd>
                          <dt>参数量</dt>
                          <dd>
                            {String(
                              architectureData.find(
                                (row) =>
                                  row.architecture === model.architecture,
                              )?.parameters ??
                                (model.model_id === "dcp_guided"
                                  ? "非训练参数模型"
                                  : "报告尚未生成"),
                            )}
                          </dd>
                          <dt>运行编号</dt>
                          <dd>{model.run_id ?? "尚未生成"}</dd>
                          <dt>权重校验值</dt>
                          <dd>{model.weight_sha256 ?? "不适用 / 尚未生成"}</dd>
                        </dl>
                        <p>
                          {model.model_id === "dcp_guided"
                            ? "暗通道估计与引导滤波细化，输出由传统算法计算。"
                            : "使用 K 参数化恢复。M 为并行空洞卷积，C、S 分别为通道与空间注意力。"}
                        </p>
                      </details>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
