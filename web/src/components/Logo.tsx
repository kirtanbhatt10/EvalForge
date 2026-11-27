/** EvalForge mark: a baseline row over a candidate row, with one caught regression. */
export function Logo({ size = 22 }: { size?: number }) {
  const cells = [6, 11, 16, 21];
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" className="fill-raised" />
      {cells.map((x) => <rect key={`b${x}`} x={x} y="9" width="4" height="5" rx="1" className="fill-pass" />)}
      {cells.map((x) => (
        <rect key={`c${x}`} x={x} y="18" width="4" height="5" rx="1" className={x === 16 ? "fill-heat" : "fill-pass"} />
      ))}
    </svg>
  );
}
