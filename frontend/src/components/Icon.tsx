export default function Icon({
  name,
  size = 20,
}: {
  name: string;
  size?: number;
}) {
  const paths: Record<string, string> = {
    image: "M3 4h18v16H3zM3 16l5-5 4 4 4-6 5 7M8 8h.01",
    upload: "M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6",
    history: "M3 12a9 9 0 1 0 3-6M3 3v6h6m3-3v6l4 2",
    grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    chart: "M3 3v18h18M7 16v-5m5 5V7m5 9V4",
    download: "M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4",
    close: "m6 6 12 12M6 18 18 6",
    arrow: "M5 12h14m-5-5 5 5-5 5",
    menu: "M4 6h16M4 12h16M4 18h16",
    settings: "M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4M10 16v4",
    info: "M12 8h.01M12 11v6M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    refresh: "M20 7a9 9 0 1 0 1 9M20 3v6h-6",
    chevron: "m8 5 7 7-7 7",
    compare: "M12 3v18M3 5h18v14H3z",
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name] ?? paths.image} />
    </svg>
  );
}
