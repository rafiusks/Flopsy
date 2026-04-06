/**
 * MasonryGrid — JS-computed masonry layout with responsive columns.
 *
 * Places cards in the shortest column (left-to-right reading order).
 * Uses pre-known dimensions from GalleryEntry to avoid DOM measurement.
 * ResizeObserver triggers relayout on container width changes.
 */

import { useRef, useState, useEffect, useMemo } from "react";
import { GalleryEntry } from "../lib/api";
import GalleryCard from "./GalleryCard";

const GAP = 6;
const BREAKPOINTS = [
  { min: 1200, cols: 4 },
  { min: 800, cols: 3 },
  { min: 0, cols: 2 },
];

interface Props {
  entries: GalleryEntry[];
  onSelect: (entry: GalleryEntry) => void;
}

function getColumnCount(width: number): number {
  for (const bp of BREAKPOINTS) {
    if (width >= bp.min) return bp.cols;
  }
  return 2;
}

interface CardPosition {
  top: number;
  left: number;
  width: number;
  height: number;
}

function computeLayout(
  entries: GalleryEntry[],
  containerWidth: number,
  gap: number,
): { positions: CardPosition[]; totalHeight: number } {
  const cols = getColumnCount(containerWidth);
  const colWidth = (containerWidth - gap * (cols - 1)) / cols;
  const colHeights = new Array(cols).fill(0);
  const positions: CardPosition[] = [];

  for (const entry of entries) {
    // Find shortest column
    let minCol = 0;
    for (let c = 1; c < cols; c++) {
      if (colHeights[c] < colHeights[minCol]) minCol = c;
    }

    // Compute card height from aspect ratio (fallback 1:1 for missing dims)
    const aspectRatio =
      entry.width > 0 && entry.height > 0
        ? entry.height / entry.width
        : 1;
    const cardHeight = colWidth * aspectRatio;

    positions.push({
      top: colHeights[minCol],
      left: minCol * (colWidth + gap),
      width: colWidth,
      height: cardHeight,
    });

    colHeights[minCol] += cardHeight + gap;
  }

  const totalHeight = Math.max(...colHeights, 0);
  return { positions, totalHeight };
}

export default function MasonryGrid({ entries, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerWidth, setContainerWidth] = useState(0);

  // Measure container width via ResizeObserver
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let rafId: number;
    const observer = new ResizeObserver((observerEntries) => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        const width = observerEntries[0]?.contentRect.width ?? 0;
        setContainerWidth((prev) => (Math.abs(prev - width) > 1 ? width : prev));
      });
    });
    observer.observe(el);

    // Initial measurement
    setContainerWidth(el.clientWidth);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, []);

  // Compute layout positions (memoized on entries + width)
  const entryIds = useMemo(() => entries.map((e) => e.id).join(","), [entries]);
  const { positions, totalHeight } = useMemo(
    () =>
      containerWidth > 0
        ? computeLayout(entries, containerWidth, GAP)
        : { positions: [], totalHeight: 0 },
    [entryIds, containerWidth],
  );

  return (
    <div
      ref={containerRef}
      className="masonry"
      role="list"
      aria-label={`Image gallery, ${entries.length} images`}
      style={{ height: totalHeight > 0 ? totalHeight : undefined }}
    >
      {positions.map((pos, i) => (
        <GalleryCard
          key={entries[i].id}
          entry={entries[i]}
          style={{
            position: "absolute",
            top: pos.top,
            left: pos.left,
            width: pos.width,
          }}
          onSelect={onSelect}
        />
      ))}
    </div>
  );
}
