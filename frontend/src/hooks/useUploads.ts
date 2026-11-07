import { useEffect, useState } from "react";
export interface UploadEntry {
  id: string;
  file: File;
  url: string;
  width?: number;
  height?: number;
  invalid: boolean;
}
export default function useUploads(files: File[]) {
  const [entries, setEntries] = useState<UploadEntry[]>([]);
  useEffect(() => {
    let alive = true;
    const next = files.map((file) => ({
      id: crypto.randomUUID(),
      file,
      url: URL.createObjectURL(file),
      invalid: false,
    }));
    setEntries(next);
    const images = next.map((entry) => {
      const image = new Image();
      image.onload = () => {
        if (alive)
          setEntries((previous) =>
            previous.map((value) =>
              value.id === entry.id
                ? {
                    ...value,
                    width: image.naturalWidth,
                    height: image.naturalHeight,
                  }
                : value,
            ),
          );
      };
      image.onerror = () => {
        if (alive)
          setEntries((previous) =>
            previous.map((value) =>
              value.id === entry.id ? { ...value, invalid: true } : value,
            ),
          );
      };
      image.src = entry.url;
      return image;
    });
    return () => {
      alive = false;
      images.forEach((image) => {
        image.onload = null;
        image.onerror = null;
      });
      next.forEach((entry) => URL.revokeObjectURL(entry.url));
    };
  }, [files]);
  return entries;
}
