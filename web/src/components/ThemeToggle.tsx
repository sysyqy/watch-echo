/** 苹果液态玻璃昼夜切换开关（与顶栏统一玻璃折射语言 + Q 弹位移反馈）。 */

import React from "react";
import { IconMoon, IconSun } from "./Icons";

interface Props {
  dark: boolean;
  onToggle: (e: React.MouseEvent<HTMLButtonElement>) => void;
}

export const ThemeToggle: React.FC<Props> = ({ dark, onToggle }) => {
  return (
    <button
      type="button"
      className={`theme-toggle ${dark ? "is-dark" : "is-light"}`}
      onClick={onToggle}
      role="switch"
      aria-checked={dark}
      aria-label={dark ? "切换到浅色模式" : "切换到深色模式"}
      title={dark ? "切换到浅色模式" : "切换到深色模式"}
    >
      <span className="tt-glass-thumb" aria-hidden="true" />
      <span className={`tt-side ${!dark ? "active" : ""}`}>
        <IconSun size={14} />
      </span>
      <span className={`tt-side ${dark ? "active" : ""}`}>
        <IconMoon size={14} />
      </span>
    </button>
  );
};
