/**
 * Icon — inline SVG icon component.
 *
 * Maps icon names to SVG path data. 20×20px, 1.5px stroke, no fill.
 * All icons use a 24×24 viewBox for consistent scaling.
 */

const PATHS: Record<string, string[]> = {
  sparkle: [
    "M12 2L14.5 9.5L22 12L14.5 14.5L12 22L9.5 14.5L2 12L9.5 9.5Z",
  ],
  cube: [
    "M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z",
    "M3.27 6.96L12 12.01l8.73-5.05",
    "M12 22.08V12",
  ],
  grid: [
    "M3 3h7v7H3z",
    "M14 3h7v7h-7z",
    "M3 14h7v7H3z",
    "M14 14h7v7h-7z",
  ],
  layers: [
    "M12 2L2 7l10 5 10-5-10-5z",
    "M2 17l10 5 10-5",
    "M2 12l10 5 10-5",
  ],
  "chevron-down": [
    "M6 9l6 6 6-6",
  ],
};

interface IconProps {
  name: string;
  size?: number;
  className?: string;
  /** Set to false for standalone icons that convey meaning without a text label */
  decorative?: boolean;
}

export default function Icon({
  name,
  size = 20,
  className,
  decorative = true,
}: IconProps) {
  const paths = PATHS[name] ?? [];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}
    >
      {paths.map((d, i) => (
        <path key={i} d={d} />
      ))}
    </svg>
  );
}
