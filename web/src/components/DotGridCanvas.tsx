/** 克制的 Gemini 交互式凹凸点阵背景（Canvas2D + DPR + lerp 阻尼，遵守减少动态偏好）。 */

import React, { useEffect, useRef } from "react";

interface Props {
  dark: boolean;
  enabled: boolean;
}

export const DotGridCanvas: React.FC<Props> = ({ dark, enabled }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const spacing = 30;
    const pointer = { x: -9999, y: -9999, tx: -9999, ty: -9999 };
    let rafId = 0;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = () => {
      const w = window.innerWidth;
      const h = window.innerHeight;
      ctx.clearRect(0, 0, w, h);

      pointer.x += (pointer.tx - pointer.x) * 0.14;
      pointer.y += (pointer.ty - pointer.y) * 0.14;

      const baseRgb = dark ? "255,255,255" : "29,29,31";
      const accentRgb = dark ? "77,163,255" : "0,113,227";

      for (let y = spacing / 2; y < h; y += spacing) {
        for (let x = spacing / 2; x < w; x += spacing) {
          let r = 1.05;
          let alpha = dark ? 0.055 : 0.06;
          let useAccent = false;

          if (!reduceMotion && pointer.x > -1000) {
            const dx = x - pointer.x;
            const dy = y - pointer.y;
            const dist = Math.hypot(dx, dy);
            if (dist < 92) {
              const t = 1 - dist / 92;
              r = 1.05 + t * 1.15;
              alpha = (dark ? 0.12 : 0.14) + t * 0.18;
              useAccent = true;
            } else if (dist < 180) {
              const t = 1 - (dist - 92) / 88;
              r = Math.max(0.65, 1.05 - t * 0.35);
              alpha = (dark ? 0.04 : 0.045) * (1 - t * 0.35);
            }
          }

          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${useAccent ? accentRgb : baseRgb}, ${alpha.toFixed(3)})`;
          ctx.fill();
        }
      }

      if (!reduceMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    const onMove = (e: PointerEvent) => {
      pointer.tx = e.clientX;
      pointer.ty = e.clientY;
    };
    const onLeave = () => {
      pointer.tx = -9999;
      pointer.ty = -9999;
    };

    resize();
    draw();
    window.addEventListener("resize", resize);
    if (!reduceMotion) {
      window.addEventListener("pointermove", onMove, { passive: true });
      window.addEventListener("pointerleave", onLeave);
    }

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
    };
  }, [dark, enabled]);

  if (!enabled) return null;
  return <canvas ref={canvasRef} className="dot-canvas" aria-hidden="true" />;
};
