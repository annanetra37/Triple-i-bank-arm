import { useId } from "react";

/** The Triple I mark: three points joined by fading strokes. Drawn in currentColor. */
export function Mark({ size = 32, title }: { size?: number; title?: string }) {
  const id = useId().replace(/:/g, "");
  const grad = (k: string, x1: number, y1: number, x2: number, y2: number) => (
    <linearGradient id={`${id}${k}`} gradientUnits="userSpaceOnUse" x1={x1} y1={y1} x2={x2} y2={y2}>
      <stop offset="0" stopColor="currentColor" />
      <stop offset="1" stopColor="currentColor" stopOpacity="0" />
    </linearGradient>
  );
  return (
    <svg viewBox="1 1 134 126" width={size} height={size * 126 / 134} fill="currentColor"
      role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      <defs>
        {grad("l", 55, 33, 28, 83)}
        {grad("r", 111, 93, 87, 48)}
        {grad("b", 37, 115, 104, 115)}
      </defs>
      <circle cx="67" cy="12" r="9.5" /><circle cx="12" cy="115" r="9.5" /><circle cx="123" cy="115" r="9.5" />
      <line x1="55" y1="33" x2="28" y2="83" stroke={`url(#${id}l)`} strokeWidth="17" strokeLinecap="round" />
      <line x1="111" y1="93" x2="87" y2="48" stroke={`url(#${id}r)`} strokeWidth="17" strokeLinecap="round" />
      <line x1="37" y1="115" x2="104" y2="115" stroke={`url(#${id}b)`} strokeWidth="17.5" strokeLinecap="round" />
    </svg>
  );
}

/** Mark + TRIPLE I wordmark + product name. */
export function Brand({ size = 30, product = true }: { size?: number; product?: boolean }) {
  return (
    <div className="brand">
      <Mark size={size} />
      <div>
        <div className="wordmark">TRIPLE I</div>
        {product && <div className="product">ESG Materiality Toolkit</div>}
      </div>
    </div>
  );
}
