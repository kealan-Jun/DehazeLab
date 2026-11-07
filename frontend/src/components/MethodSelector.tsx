import type { Model } from "../api";
import { modelNames } from "../domain";
interface Props {
  models: Model[];
  selected: string[];
  onChange: (ids: string[]) => void;
  maximum: number;
  disabled: boolean;
  loading: boolean;
}
export default function MethodSelector({
  models,
  selected,
  onChange,
  maximum,
  disabled,
  loading,
}: Props) {
  const available = models.filter((model) => model.available);
  const primary = available.filter((model) =>
    ["aod_original", "full", "dcp_guided"].includes(model.model_id),
  );
  const research = available.filter((model) => !primary.includes(model));
  const unavailable = models.filter((model) => !model.available);
  function option(model: Model) {
    const checked = selected.includes(model.model_id);
    return (
      <label
        className={`method-choice ${checked ? "selected" : ""}`}
        key={model.model_id}
      >
        <input
          type="checkbox"
          checked={checked}
          disabled={disabled || (!checked && selected.length >= maximum)}
          onChange={() =>
            onChange(
              checked
                ? selected.filter((id) => id !== model.model_id)
                : [...selected, model.model_id],
            )
          }
        />
        <span>{modelNames[model.model_id] ?? model.name}</span>
      </label>
    );
  }
  return (
    <section className="panel-section">
      <h2>处理方法</h2>
      {loading ? (
        <p className="loading-text" role="status">
          正在读取方法…
        </p>
      ) : (
        <>
          {available.length ? (
            <div className="method-list">
              {primary.map(option)}
              {research.length > 0 && (
                <details className="compact-details">
                  <summary>全部方法</summary>
                  <div className="method-list">{research.map(option)}</div>
                </details>
              )}
            </div>
          ) : (
            <p className="inline-warning">
              没有可用方法。请检查模型登记，或重新连接服务。
            </p>
          )}
          {unavailable.length > 0 && (
            <details className="compact-details unavailable-methods">
              <summary>
                尚未就绪 <span>{unavailable.length}</span>
              </summary>
              <ul>
                {unavailable.map((model) => (
                  <li key={model.model_id}>
                    <strong>{modelNames[model.model_id] ?? model.name}</strong>
                    <small>
                      {model.reason?.includes("校验")
                        ? "权重校验失败，请检查模型文件。"
                        : model.reason?.includes("不存在")
                          ? "权重文件缺失，请检查模型登记。"
                          : "权重尚未就绪"}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {available.length > 1 && (
            <p className="helper-text">
              可选择最多 {maximum} 种方法比较同一图像。
            </p>
          )}
        </>
      )}
    </section>
  );
}
