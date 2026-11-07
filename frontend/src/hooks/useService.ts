import { useCallback, useEffect, useState } from "react";
import type { Health, Model } from "../api";
import { request } from "../api";
export default function useService() {
  const [models, setModels] = useState<Model[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [state, setState] = useState<"loading" | "connected" | "offline">(
    "loading",
  );
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const refresh = useCallback(() => setReload((value) => value + 1), []);
  useEffect(() => {
    let disposed = false;
    let controller: AbortController | null = null;
    let timer: number | undefined;
    async function load() {
      controller = new AbortController();
      try {
        const [nextModels, nextHealth] = await Promise.all([
          request<Model[]>("/api/models", { signal: controller.signal }),
          request<Health>("/api/health", { signal: controller.signal }),
        ]);
        if (!disposed) {
          setModels(nextModels);
          setHealth(nextHealth);
          setState("connected");
          setError("");
        }
      } catch (exc) {
        if (
          !disposed &&
          !(exc instanceof DOMException && exc.name === "AbortError")
        ) {
          setState("offline");
          setError(exc instanceof Error ? exc.message : String(exc));
        }
      } finally {
        if (!disposed) timer = window.setTimeout(() => void load(), 15000);
      }
    }
    void load();
    return () => {
      disposed = true;
      controller?.abort();
      window.clearTimeout(timer);
    };
  }, [reload]);
  return { models, health, state, error, refresh };
}
