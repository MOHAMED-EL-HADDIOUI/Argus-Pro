interface Props {
  values: number[];
  width?: number;
  height?: number;
  min?: number;
  max?: number;
}

/**
 * Tiny SVG trend line for one (agent, claim_type) trust weight across the
 * session. With fewer than two points there is nothing to draw, so it renders
 * an empty placeholder labelled for screen readers.
 */
export default function Sparkline({ values, width = 96, height = 24, min = 0, max = 1 }: Props) {
  if (values.length < 2) {
    return (
      <svg
        className="sparkline"
        width={width}
        height={height}
        role="img"
        aria-label="not enough history yet"
      />
    );
  }
  const span = max - min || 1;
  const stepX = width / (values.length - 1);
  const points = values
    .map((v, i) => {
      const clamped = Math.min(max, Math.max(min, v));
      const x = i * stepX;
      const y = height - ((clamped - min) / span) * height;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <svg
      className="sparkline"
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`trust trend: ${values[0].toFixed(2)} → ${values[values.length - 1].toFixed(2)}`}
    >
      <polyline points={points} stroke="currentColor" strokeWidth={1.5} fill="none" />
    </svg>
  );
}
