/** 统一陶感轻玻璃昼夜切换开关：framer-motion 物理弹簧驱动滑块与图标弹性缩放。 */

import React from "react";
import { motion } from "framer-motion";
import { IconMoon, IconSun } from "./Icons";
import { SPRING_SNAPPY } from "./Motion";

interface Props {
  dark: boolean;
  onToggle: (e: React.MouseEvent<HTMLButtonElement>) => void;
}

export const ThemeToggle: React.FC<Props> = ({ dark, onToggle }) => {
  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.95 }}
      className={`theme-toggle ${dark ? "is-dark" : "is-light"}`}
      onClick={onToggle}
      role="switch"
      aria-checked={dark}
      aria-label={dark ? "切换到浅色模式" : "切换到深色模式"}
      title={dark ? "切换到浅色模式" : "切换到深色模式"}
    >
      <motion.span
        className="tt-glass-thumb"
        aria-hidden="true"
        animate={{ x: dark ? 30 : 0 }}
        transition={SPRING_SNAPPY}
      />
      <motion.span
        className={`tt-side ${!dark ? "active" : ""}`}
        animate={{ scale: !dark ? 1.06 : 0.92, rotate: !dark ? 0 : -18 }}
        transition={SPRING_SNAPPY}
      >
        <IconSun size={14} />
      </motion.span>
      <motion.span
        className={`tt-side ${dark ? "active" : ""}`}
        animate={{ scale: dark ? 1.06 : 0.92, rotate: dark ? 0 : 18 }}
        transition={SPRING_SNAPPY}
      >
        <IconMoon size={14} />
      </motion.span>
    </motion.button>
  );
};
