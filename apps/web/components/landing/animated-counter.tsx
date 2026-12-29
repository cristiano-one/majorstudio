"use client";

import { useEffect, useState } from "react";

import { easeOutCubic, formatMetricNumber } from "@/lib/landing-motion";

type AnimatedCounterProps = {
  value: number;
  prefix?: string;
  durationMs?: number;
  delayMs?: number;
};

export function AnimatedCounter({
  value,
  prefix = "",
  durationMs = 1100,
  delayMs = 420,
}: AnimatedCounterProps) {
  const [display, setDisplay] = useState(value);

  useEffect(() => {
    const reduceMotion =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    if (reduceMotion || durationMs <= 0) {
      setDisplay(value);
      return;
    }

    let frame = 0;
    let timer = 0;
    let startTime: number | null = null;

    const tick = (now: number) => {
      if (startTime === null) {
        startTime = now;
      }
      const progress = Math.min(1, (now - startTime) / durationMs);
      setDisplay(value * easeOutCubic(progress));
      if (progress < 1) {
        frame = window.requestAnimationFrame(tick);
      }
    };

    setDisplay(0);
    timer = window.setTimeout(() => {
      frame = window.requestAnimationFrame(tick);
    }, delayMs);

    return () => {
      window.clearTimeout(timer);
      window.cancelAnimationFrame(frame);
    };
  }, [delayMs, durationMs, value]);

  return (
    <span>
      {prefix}
      {formatMetricNumber(display)}
    </span>
  );
}
