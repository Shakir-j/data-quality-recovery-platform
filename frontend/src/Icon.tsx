const paths = {
  pulse: 'M2 12h5l3-8 4 16 3-8h5',
  chart: 'M4 3v17h17M8 15v-4m5 4V5m5 10V8',
  dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  upload: 'M12 16V3m-5 5 5-5 5 5M3 14v5a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5',
  file: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 12h8M8 16h5',
  shield: 'M12 2 3.5 5.5V11c0 5 4 9 8.5 11 4.5-2 8.5-6 8.5-11V5.5z M8.5 12l2.4 2.4L16 9',
  download: 'M12 3v13m5-5-5 5-5-5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  lock: 'M7 11V8a5 5 0 1 1 10 0v3 M6 11h12a1 1 0 0 1 1 1v8H5v-8z',
  arrow: 'M7 17 17 7M7 7h10v10',
  book: 'M12 6C9 4 6 4 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  menu: 'M3 6h18M3 12h18M3 18h18',
  close: 'M5 5l14 14M19 5 5 19',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  history: 'M3 11a9 9 0 1 1 2.5 7.3M3 5v6h6M12 7v5l3 2',
  refresh: 'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  copy: 'M9 9h12v12H9zM15 5V3H3v12h2',
  check: 'M4 12l5 5 11-11',
  id: 'M10 3 6 21M18 3l-4 18M3 9h18M2 15h18',
  calendar: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4',
  exit: 'M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5',
  alert: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v6M12 16h.01',
  panel: 'M3 4h18v16H3zM9 4v16',
  right: 'm9 6 6 6-6 6',
  database: 'M4 6a8 3.5 0 1 0 16 0 8 3.5 0 1 0-16 0M4 6v12a8 3.5 0 0 0 16 0V6M4 12a8 3.5 0 0 0 16 0',
}

export type SymbolName = keyof typeof paths

export function Icon({ name, size = 18 }: { name: SymbolName; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>
}
