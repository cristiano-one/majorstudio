import { describe, expect, it } from "vitest";

import {
  ASSISTANT_BUTTON_SIZE,
  ASSISTANT_DRAG_THRESHOLD,
  ASSISTANT_POSITION_MARGIN,
  assistantPositionBounds,
  clampAssistantPosition,
  getInitialAssistantPosition,
  isAssistantDrag,
} from "../src/assistant-position";

const baseLayout = {
  width: 390,
  height: 844,
  buttonSize: ASSISTANT_BUTTON_SIZE,
  topInset: 44,
  bottomInset: 64,
  margin: ASSISTANT_POSITION_MARGIN,
};

describe("posição do assistente flutuante", () => {
  it("mantém a posição quando já está dentro dos limites", () => {
    expect(clampAssistantPosition({ ...baseLayout, x: 100, y: 200 })).toEqual({
      x: 100,
      y: 200,
    });
  });

  it("calcula os limites respeitando topInset, bottomInset e margem", () => {
    expect(assistantPositionBounds(baseLayout)).toEqual({
      minX: 16,
      maxX: 318,
      minY: 60,
      maxY: 708,
    });
  });

  it("aplica clamp nas bordas esquerda, topo, direita e inferior", () => {
    expect(
      clampAssistantPosition({ ...baseLayout, x: -200, y: -200 }),
    ).toEqual({
      x: baseLayout.margin,
      y: baseLayout.topInset + baseLayout.margin,
    });

    expect(
      clampAssistantPosition({ ...baseLayout, x: 9999, y: 9999 }),
    ).toEqual({
      x: baseLayout.width - baseLayout.buttonSize - baseLayout.margin,
      y:
        baseLayout.height -
        baseLayout.bottomInset -
        baseLayout.buttonSize -
        baseLayout.margin,
    });
  });

  it("não inverte os limites em telas menores que o botão", () => {
    const tiny = {
      width: 80,
      height: 120,
      buttonSize: ASSISTANT_BUTTON_SIZE,
      topInset: 20,
      bottomInset: 40,
      margin: ASSISTANT_POSITION_MARGIN,
    };
    expect(clampAssistantPosition({ ...tiny, x: 999, y: 999 })).toEqual({
      x: 16,
      y: 36,
    });
  });

  it("posiciona inicialmente no lado direito acima da tab bar", () => {
    expect(getInitialAssistantPosition(baseLayout)).toEqual({
      x: baseLayout.width - baseLayout.buttonSize - baseLayout.margin,
      y:
        baseLayout.height -
        baseLayout.bottomInset -
        baseLayout.buttonSize -
        baseLayout.margin,
    });
  });

  it("detecta tap curto versus drag pelo threshold de distância", () => {
    const origin = { x: 100, y: 100 };
    expect(ASSISTANT_DRAG_THRESHOLD).toBe(6);
    expect(isAssistantDrag(origin, { x: 103, y: 104 })).toBe(false);
    expect(isAssistantDrag(origin, { x: 104, y: 103 })).toBe(false);
    expect(isAssistantDrag(origin, { x: 106, y: 100 })).toBe(true);
    expect(isAssistantDrag(origin, { x: 110, y: 110 })).toBe(true);
    expect(isAssistantDrag(origin, { x: 103, y: 103 }, 4)).toBe(true);
  });
});
