import type { Item, Status } from "../api";
import { displayedStatus } from "../domain";
export default function TaskStatus({
  status,
  cancelled = false,
  expired = false,
}: {
  status: Status;
  cancelled?: boolean;
  expired?: boolean;
}) {
  return (
    <span className={`task-status status-${expired ? "expired" : status}`}>
      <span aria-hidden="true" />
      {expired
        ? "结果已过期"
        : displayedStatus({ status, cancel_requested: cancelled })}
    </span>
  );
}
export function SourceStatus({ items }: { items: Item[] }) {
  const representative =
    items.find((item) => item.status === "running") ??
    items.find((item) => item.status === "queued") ??
    items.find((item) => item.status === "failed") ??
    items[0];
  return representative ? (
    <TaskStatus
      status={representative.status}
      cancelled={representative.cancel_requested}
    />
  ) : null;
}
