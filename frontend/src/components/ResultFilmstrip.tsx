import type { Item } from "../api";
import { SourceStatus } from "./TaskStatus";
import Icon from "./Icon";
export interface FilmstripEntry {
  id: string;
  name: string;
  thumbnail?: string | null;
  items?: Item[];
  removable?: boolean;
  invalid?: boolean;
}
interface Props {
  entries: FilmstripEntry[];
  selected: string;
  onSelect: (id: string) => void;
  onRemove: (id: string) => void;
  disabled: boolean;
}
export default function ResultFilmstrip({
  entries,
  selected,
  onSelect,
  onRemove,
  disabled,
}: Props) {
  return (
    <div className="filmstrip" aria-label="批量图像">
      <div className="filmstrip-track">
        {entries.map((entry, index) => (
          <div
            className={`filmstrip-item ${entry.id === selected ? "selected" : ""}`}
            key={entry.id}
          >
            <button
              className="filmstrip-select"
              aria-label={`查看图像 ${index + 1}：${entry.name}`}
              aria-pressed={entry.id === selected}
              onClick={() => onSelect(entry.id)}
            >
              <div className="filmstrip-image">
                {entry.thumbnail && !entry.invalid ? (
                  <img src={entry.thumbnail} alt="" />
                ) : (
                  <Icon name="image" size={22} />
                )}
                <span>{index + 1}</span>
              </div>
              <span className="filmstrip-name" title={entry.name}>
                {entry.name}
              </span>
              {entry.items?.length ? (
                <SourceStatus items={entry.items} />
              ) : (
                <span className="filmstrip-state">
                  {entry.invalid ? "无法预览" : "待提交"}
                </span>
              )}
            </button>
            {entry.removable && (
              <button
                className="filmstrip-remove icon-button"
                aria-label={`移除图像 ${index + 1}：${entry.name}`}
                disabled={disabled}
                onClick={() => onRemove(entry.id)}
              >
                <Icon name="close" size={14} />
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
