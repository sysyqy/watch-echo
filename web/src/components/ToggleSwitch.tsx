/** 统一极简 Apple 风格切换开关：用于同类布尔设置项，替代原生复选框。 */

import React from "react";
import { motion } from "framer-motion";
import { SPRING_SNAPPY } from "./Motion";

interface ToggleSwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}

export const ToggleSwitch: React.FC<ToggleSwitchProps> = ({
  checked,
  onChange,
  label,
  description,
  disabled = false,
}) => {
  const handleToggle = () => {
    if (disabled) return;
    onChange(!checked);
  };

  return (
    <div className={`switch-row ${disabled ? "is-disabled" : ""}`}>
      <div className="switch-text" onClick={handleToggle}>
        <span className="switch-label">{label}</span>
        {description && <span className="switch-desc">{description}</span>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        className={`switch-track ${checked ? "is-on" : ""}`}
        onClick={handleToggle}
      >
        <motion.span
          aria-hidden="true"
          className="switch-thumb"
          animate={{ x: checked ? 18 : 0 }}
          transition={SPRING_SNAPPY}
        />
      </button>
    </div>
  );
};
