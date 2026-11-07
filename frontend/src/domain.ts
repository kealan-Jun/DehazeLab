import type { Batch, Item, Status } from "./api";
export type Page = "workspace" | "history" | "models" | "reports";
export const pages: Record<Page, string> = {
  workspace: "去雾工作台",
  history: "任务记录",
  models: "模型与方法",
  reports: "实验分析",
};
export const modelNames: Record<string, string> = {
  aod_original: "原始 AOD-Net",
  b0: "编码器—解码器 B0",
  full: "多尺度注意力模型",
  without_m: "消融：无多尺度模块",
  without_c: "消融：无通道注意力",
  without_s: "消融：无空间注意力",
  dilation111: "等参数空洞率 1/1/1",
  dcp_guided: "暗通道 + 引导滤波",
};
export const statusLabels: Record<Status, string> = {
  queued: "等待处理",
  running: "处理中",
  succeeded: "已完成",
  failed: "处理失败",
  cancelled: "已取消",
};
export const formatDate = (value: number) =>
  new Date(value * 1000).toLocaleString("zh-CN", { hour12: false });
export const isActive = (batch: Batch | null) =>
  batch?.status === "queued" || batch?.status === "running";
export function displayedStatus(
  item: Pick<Item, "status" | "cancel_requested">,
): string {
  return item.status === "running" && item.cancel_requested
    ? "取消中"
    : statusLabels[item.status];
}
export interface JobSource {
  id: string;
  filename: string;
  originalUrl: string | null;
  width: number | null;
  height: number | null;
  items: Item[];
}
export function jobSources(batch: Batch): JobSource[] {
  const grouped = new Map<string, JobSource>();
  for (const item of batch.items) {
    const id = `${batch.id}/${item.source_id}`;
    const source = grouped.get(id) ?? {
      id,
      filename: item.filename,
      originalUrl: item.input_url,
      width: item.width,
      height: item.height,
      items: [],
    };
    source.items.push(item);
    grouped.set(id, source);
  }
  return [...grouped.values()];
}
export function comparisonResults(source: JobSource): Item[] {
  return source.items.filter(
    (item) =>
      item.status === "succeeded" &&
      item.output_url &&
      item.source_id === source.id.split("/").at(-1) &&
      item.width === source.width &&
      item.height === source.height,
  );
}
export function decodeReport(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

export function trainingStatusLabel(value: unknown): string {
  if (typeof value !== "string" || !value) return "未记录";
  const labels: Record<string, string> = {
    queued: "等待训练",
    running: "训练中",
    succeeded: "已完成",
    failed: "训练失败",
    cancelled: "已取消",
    interrupted: "已中断",
  };
  return labels[value] ?? value;
}

export function batchStatus(batch: Batch): string {
  return batch.expired
    ? "结果已过期"
    : batch.items.some(
          (item) => item.status === "running" && item.cancel_requested,
        )
      ? "取消中"
      : batch.partial_failure
        ? "部分处理失败"
        : statusLabels[batch.status];
}
