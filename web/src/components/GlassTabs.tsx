/** 统一液态玻璃滑动分段标签：ResizeObserver 精确测量，纯 translateX/width 过渡不越界。 */

import React, { useCallback, useLayoutEffect, useRef, useState } from "react";

export interface GlassTabItem {
  key: string;
  label: React.ReactNode;
  title?: string;
}

interface Props {
  items: GlassTabItem[];
  value: string;
  onChange: (key: string) => void;
  size?: "sm" | "md";
  className?: string;
  ariaLabel?: string;
  hideThumb?: boolean;
}

export const GlassTabs: React.FC<Props> = ({
  items,
  value,
  onChange,
  size = "sm",
  className = "",
  ariaLabel,
  hideThumb = false,
}) => {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const btnRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const sheenTimer = useRef<number | null>(null);
  const [thumb, setThumb] = useState<{ left: number; width: number; ready: boolean; gliding: boolean }>({
    left: 3,
    width: 0,
    ready: false,
    gliding: false,
  });

  const measure = useCallback(
    (triggerGliding: boolean) => {
      if (hideThumb) {
        setThumb((prev) => ({ ...prev, width: 0, gliding: false }));
        return;
      }
      const activeBtn = btnRefs.current[value];
      if (!activeBtn) {
        setThumb((prev) => ({ ...prev, width: 0, gliding: false }));
        return;
      }
      const nextLeft = activeBtn.offsetLeft;
      const nextWidth = activeBtn.offsetWidth;
      if (nextWidth <= 0) return;

      setThumb((prev) => ({
        left: nextLeft,
        width: nextWidth,
        ready: true,
        gliding: triggerGliding && prev.ready && Math.abs(prev.left - nextLeft) > 2,
      }));

      if (triggerGliding) {
        if (sheenTimer.current) window.clearTimeout(sheenTimer.current);
        sheenTimer.current = window.setTimeout(() => {
          setThumb((prev) => (prev.gliding ? { ...prev, gliding: false } : prev));
        }, 380);
      }
    },
    [value, hideThumb]
  );

  useLayoutEffect(() => {
    measure(true);
    const activeBtn = btnRefs.current[value];
    if (activeBtn && typeof activeBtn.scrollIntoView === "function") {
      // 移动端可横向滚动时确保当前选中项可见，不引发页面纵向跳动
      const track = trackRef.current;
      if (track && track.scrollWidth > track.clientWidth + 2) {
        const targetScroll = activeBtn.offsetLeft - track.clientWidth / 2 + activeBtn.offsetWidth / 2;
        track.scrollTo({ left: Math.max(0, targetScroll), behavior: "smooth" });
      }
    }
  }, [value, items.length, hideThumb, measure]);

  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!track || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measure(false));
    ro.observe(track);
    const activeBtn = btnRefs.current[value];
    if (activeBtn) ro.observe(activeBtn);
    return () => {
      ro.disconnect();
      if (sheenTimer.current) window.clearTimeout(sheenTimer.current);
    };
  }, [value, measure]);

  return (
    <div
      ref={trackRef}
      className={`glass-tabs glass-tabs-${size} ${className}`.trim()}
      role="tablist"
      aria-label={ariaLabel}
    >
      {!hideThumb && thumb.width > 0 && (
        <div
          aria-hidden="true"
          className={`glass-pill ${thumb.ready ? "animated" : ""} ${thumb.gliding ? "gliding" : ""}`}
          style={{
            transform: `translate3d(${thumb.left}px, 0, 0)`,
            width: `${thumb.width}px`,
          }}
        />
      )}
      {items.map((item) => {
        const active = item.key === value;
        return (
          <button
            key={item.key}
            ref={(el) => {
              btnRefs.current[item.key] = el;
            }}
            type="button"
            role="tab"
            aria-selected={active}
            title={item.title}
            className={`glass-tab ${active ? "active" : ""}`}
            onClick={() => onChange(item.key)}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
};
