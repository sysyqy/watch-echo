/** 统一陶感轻玻璃滑动分段标签：基于 framer-motion 物理弹簧 layoutId，支持任意时机物理打断转向。 */

import React, { useEffect, useId, useRef } from "react";
import { motion } from "framer-motion";
import { SPRING_SNAPPY } from "./Motion";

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
  const uid = useId();
  const trackRef = useRef<HTMLDivElement | null>(null);
  const btnRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    const activeBtn = btnRefs.current[value];
    const track = trackRef.current;
    if (activeBtn && track && track.scrollWidth > track.clientWidth + 2) {
      const targetScroll = activeBtn.offsetLeft - track.clientWidth / 2 + activeBtn.offsetWidth / 2;
      track.scrollTo({ left: Math.max(0, targetScroll), behavior: "smooth" });
    }
  }, [value, items.length]);

  return (
    <div
      ref={trackRef}
      className={`glass-tabs glass-tabs-${size} ${className}`.trim()}
      role="tablist"
      aria-label={ariaLabel}
    >
      {items.map((item) => {
        const active = item.key === value;
        return (
          <motion.button
            key={item.key}
            ref={(el) => {
              btnRefs.current[item.key] = el;
            }}
            type="button"
            role="tab"
            aria-selected={active}
            title={item.title}
            whileTap={{ scale: 0.96 }}
            transition={{ duration: 0.12 }}
            className={`glass-tab ${active ? "active" : ""}`}
            onClick={() => onChange(item.key)}
          >
            {active && !hideThumb && (
              <motion.span
                aria-hidden="true"
                layoutId={`glass-pill-${uid}`}
                className="glass-pill"
                transition={SPRING_SNAPPY}
              />
            )}
            <span className="glass-tab-label">{item.label}</span>
          </motion.button>
        );
      })}
    </div>
  );
};
