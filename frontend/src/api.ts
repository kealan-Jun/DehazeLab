export interface Model {
  model_id: string;
  name: string;
  architecture: string;
  available: boolean;
  reason?: string;
  run_id?: string;
  weight_sha256?: string;
  status?: string;
  training_kind?: string;
}
export type Status =
  "queued" | "running" | "succeeded" | "failed" | "cancelled";
export interface Item {
  id: string;
  source_id: string;
  filename: string;
  model_id: string;
  status: Status;
  width: number | null;
  height: number | null;
  input_url: string | null;
  output_url: string | null;
  download_url: string | null;
  error_code: string | null;
  error_message: string | null;
  cancel_requested: boolean;
  metadata: {
    elapsed_seconds?: number;
    inference_seconds?: number;
    device?: string;
    run_id?: string;
    weight_sha256?: string;
  } | null;
}
export interface Batch {
  id: string;
  created: number;
  expires: number;
  expired: boolean;
  attempt: number;
  retry_of: string | null;
  status: Status;
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  partial_failure: boolean;
  items: Item[];
}
export interface Health {
  service: string;
  device: string;
  worker_alive: boolean;
  model_ready: boolean;
  neural_model_ready: boolean;
  retention_days: number;
  retry_limit: number;
  limits: {
    max_batch_files: number;
    max_models: number;
    max_file_bytes: number;
    max_pixels: number;
    queue_limit: number;
  };
}
export interface Reports {
  status: string;
  message: string;
  reports: { name: string; data: unknown }[];
}
export async function request<T>(
  url: string,
  options?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new Error("无法连接服务。请检查本地服务是否运行，然后重新连接。");
  }
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    if (payload && typeof payload === "object" && "error" in payload) {
      const error = payload.error;
      if (error && typeof error === "object" && "message" in error)
        throw new Error(String(error.message));
    }
    throw new Error(
      `请求失败（HTTP ${response.status}）。请检查输入或稍后重试。`,
    );
  }
  return response.json() as Promise<T>;
}
export function submit(files: File[], models: string[]): Promise<Batch> {
  const data = new FormData();
  files.forEach((file) => data.append("files", file));
  models.forEach((model) => data.append("model_ids", model));
  return request<Batch>("/api/jobs", { method: "POST", body: data });
}
