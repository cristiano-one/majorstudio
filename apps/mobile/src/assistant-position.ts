export type AssistantPoint = {
  x: number;
  y: number;
};

export type AssistantPosition = AssistantPoint;

export type AssistantLayout = {
  width: number;
  height: number;
  buttonSize: number;
  topInset?: number;
  bottomInset?: number;
  margin?: number;
};

export type ClampAssistantPositionInput = AssistantLayout & {
  x: number;
  y: number;
};

export const ASSISTANT_BUTTON_SIZE = 56;
export const ASSISTANT_POSITION_MARGIN = 16;
export const ASSISTANT_DRAG_THRESHOLD = 6;

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

export function assistantPositionBounds({
  width,
  height,
  buttonSize,
  topInset = 0,
  bottomInset = 0,
  margin = ASSISTANT_POSITION_MARGIN,
}: AssistantLayout): {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
} {
  const minX = margin;
  const minY = topInset + margin;
  const maxX = Math.max(minX, width - buttonSize - margin);
  const maxY = Math.max(minY, height - bottomInset - buttonSize - margin);
  return { minX, maxX, minY, maxY };
}

export function clampAssistantPosition({
  x,
  y,
  ...layout
}: ClampAssistantPositionInput): AssistantPosition {
  const bounds = assistantPositionBounds(layout);
  return {
    x: clamp(x, bounds.minX, bounds.maxX),
    y: clamp(y, bounds.minY, bounds.maxY),
  };
}

/**
 * Posição inicial: lado direito, acima da tab bar/área segura inferior.
 */
export function getInitialAssistantPosition(
  layout: AssistantLayout,
): AssistantPosition {
  const bounds = assistantPositionBounds(layout);
  return { x: bounds.maxX, y: bounds.maxY };
}

export function assistantDragDistance(
  start: AssistantPoint,
  current: AssistantPoint,
): number {
  return Math.hypot(current.x - start.x, current.y - start.y);
}

export function isAssistantDrag(
  start: AssistantPoint,
  current: AssistantPoint,
  threshold: number = ASSISTANT_DRAG_THRESHOLD,
): boolean {
  return assistantDragDistance(start, current) >= threshold;
}
