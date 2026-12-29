import { describe, expect, it } from "vitest";

import {
  easeOutCubic,
  formatMetricNumber,
  getScrollProgress,
  getTiltFromPointer,
} from "../lib/landing-motion";

describe("helpers de movimento da landing", () => {
  it("normaliza o tilt do mouse no intervalo de -1 a 1", () => {
    const rect = { left: 100, top: 50, width: 400, height: 300 };

    expect(getTiltFromPointer(rect, 300, 200)).toEqual({ x: 0, y: 0 });
    expect(getTiltFromPointer(rect, 100, 50)).toEqual({ x: -1, y: -1 });
    expect(getTiltFromPointer(rect, 500, 350)).toEqual({ x: 1, y: 1 });
    expect(getTiltFromPointer(rect, -999, 9999)).toEqual({ x: -1, y: 1 });
    expect(
      getTiltFromPointer({ left: 0, top: 0, width: 0, height: 0 }, 10, 10),
    ).toEqual({ x: 0, y: 0 });
  });

  it("calcula o progresso de leitura limitado entre 0 e 1", () => {
    expect(getScrollProgress(0, 2000, 800)).toBe(0);
    expect(getScrollProgress(600, 2000, 800)).toBe(0.5);
    expect(getScrollProgress(5000, 2000, 800)).toBe(1);
    expect(getScrollProgress(-50, 2000, 800)).toBe(0);
    expect(getScrollProgress(0, 800, 800)).toBe(0);
    expect(getScrollProgress(Number.NaN, 2000, 800)).toBe(0);
  });

  it("aplica easing suave e formata os números das métricas", () => {
    expect(easeOutCubic(0)).toBe(0);
    expect(easeOutCubic(0.5)).toBe(0.875);
    expect(easeOutCubic(1)).toBe(1);
    expect(easeOutCubic(2)).toBe(1);

    expect(formatMetricNumber(0)).toBe("0");
    expect(formatMetricNumber(1840)).toBe("1.840");
    expect(formatMetricNumber(14)).toBe("14");
    expect(formatMetricNumber(Number.NaN)).toBe("0");
  });
});
