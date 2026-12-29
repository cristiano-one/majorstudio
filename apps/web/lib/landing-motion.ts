export type PointerTilt = {
  x: number;
  y: number;
};

export type PointerRect = Pick<DOMRect, "left" | "top" | "width" | "height">;

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function getTiltFromPointer(
  rect: PointerRect,
  clientX: number,
  clientY: number,
): PointerTilt {
  if (rect.width <= 0 || rect.height <= 0) {
    return { x: 0, y: 0 };
  }

  const relativeX = (clientX - rect.left) / rect.width;
  const relativeY = (clientY - rect.top) / rect.height;

  return {
    x: clamp(relativeX * 2 - 1, -1, 1),
    y: clamp(relativeY * 2 - 1, -1, 1),
  };
}

export function getScrollProgress(
  scrollY: number,
  scrollHeight: number,
  viewportHeight: number,
): number {
  const scrollable = scrollHeight - viewportHeight;
  if (!Number.isFinite(scrollable) || scrollable <= 0) {
    return 0;
  }
  if (!Number.isFinite(scrollY)) {
    return 0;
  }

  return clamp(scrollY / scrollable, 0, 1);
}

export function easeOutCubic(progress: number): number {
  const clamped = clamp(progress, 0, 1);
  return 1 - Math.pow(1 - clamped, 3);
}

export function formatMetricNumber(value: number): string {
  const safe = Number.isFinite(value) ? Math.max(0, value) : 0;
  return new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 }).format(
    Math.round(safe),
  );
}
