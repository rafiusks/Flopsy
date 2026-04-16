/**
 * Icon — inline SVG icon component.
 *
 * Maps icon names to SVG path data. Supports both stroke-only and
 * filled icon styles. 24×24 viewBox for consistent scaling.
 */

interface PathDef {
  d: string;
  fill?: boolean; // if true, uses currentColor fill instead of stroke
}

const ICONS: Record<string, PathDef[]> = {
  sparkle: [
    { d: "M12 2L14.09 8.26L20 10L14.09 11.74L12 18L9.91 11.74L4 10L9.91 8.26Z", fill: true },
    { d: "M19 2l.5 2 2 .5-2 .5-.5 2-.5-2-2-.5 2-.5z", fill: true },
    { d: "M19 16l.5 2 2 .5-2 .5-.5 2-.5-2-2-.5 2-.5z", fill: true },
  ],
  cube: [
    { d: "M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" },
    { d: "M3.27 6.96L12 12.01l8.73-5.05" },
    { d: "M12 22.08V12" },
  ],
  grid: [
    { d: "M3 3h7v7H3z" },
    { d: "M14 3h7v7h-7z" },
    { d: "M3 14h7v7H3z" },
    { d: "M14 14h7v7h-7z" },
  ],
  layers: [
    { d: "M12 2L2 7l10 5 10-5-10-5z" },
    { d: "M2 17l10 5 10-5" },
    { d: "M2 12l10 5 10-5" },
  ],
  "chevron-down": [
    { d: "M6 9l6 6 6-6" },
  ],
  "chevron-right": [
    { d: "M9 18l6-6-6-6" },
  ],
  "chevron-left": [
    { d: "M15 18l-6-6 6-6" },
  ],
  sidebar: [
    { d: "M3 3h18v18H3z" },
    { d: "M9 3v18" },
  ],
  terminal: [
    { d: "M4 17L10 11L4 5", fill: false },
    { d: "M12 19H20", fill: false },
  ],
  book: [
    { d: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20" },
    { d: "M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" },
  ],
  chat: [
    { d: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" },
  ],
};

interface IconProps {
  name: string;
  size?: number;
  className?: string;
  strokeWidth?: number;
  decorative?: boolean;
}

export default function Icon({
  name,
  size = 20,
  className,
  strokeWidth = 2,
  decorative = true,
}: IconProps) {
  const paths = ICONS[name] ?? [];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}
    >
      {paths.map((p, i) => (
        <path
          key={i}
          d={p.d}
          fill={p.fill ? "currentColor" : "none"}
          stroke={p.fill ? "none" : undefined}
        />
      ))}
    </svg>
  );
}
