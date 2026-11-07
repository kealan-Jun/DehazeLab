import { useCallback, useEffect, useState } from "react";
import { request } from "../api";
export default function useResource<T>(
  url: string,
  enabled: boolean,
  pollMilliseconds?: number,
) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const refresh = useCallback(() => setReload((value) => value + 1), []);
  useEffect(() => {
    if (!enabled) return;
    let disposed = false;
    let timer: number | undefined;
    let controller: AbortController | null = null;
    async function load() {
      controller = new AbortController();
      setLoading(true);
      try {
        const value = await request<T>(url, { signal: controller.signal });
        if (!disposed) {
          setData(value);
          setError("");
        }
      } catch (exc) {
        if (
          !disposed &&
          !(exc instanceof DOMException && exc.name === "AbortError")
        )
          setError(exc instanceof Error ? exc.message : String(exc));
      } finally {
        if (!disposed) {
          setLoading(false);
          if (pollMilliseconds)
            timer = window.setTimeout(() => void load(), pollMilliseconds);
        }
      }
    }
    void load();
    return () => {
      disposed = true;
      controller?.abort();
      window.clearTimeout(timer);
    };
  }, [enabled, url, reload, pollMilliseconds]);
  return { data, loading, error, refresh };
}
