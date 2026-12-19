/** 统一物理动效原语：可打断弹簧、方向感知过场、对称入场/退场与交错建构编排。 */

import React from "react";
import { AnimatePresence, motion, MotionStyle } from "framer-motion";

export const SPRING_SNAPPY = {
  type: "spring" as const,
  stiffness: 460,
  damping: 34,
  mass: 0.78,
};

export const SPRING_SMOOTH = {
  type: "spring" as const,
  stiffness: 320,
  damping: 30,
  mass: 0.9,
};

export const SPRING_BUILD = {
  type: "spring" as const,
  stiffness: 280,
  damping: 28,
  mass: 0.85,
};

export const EASE_APPLE = [0.22, 1, 0.36, 1] as const;

const stageVariants = {
  enter: (direction: number) => ({
    opacity: 0,
    x: direction === 0 ? 0 : direction > 0 ? 18 : -18,
    scale: 0.996,
  }),
  center: {
    opacity: 1,
    x: 0,
    scale: 1,
  },
  exit: (direction: number) => ({
    opacity: 0,
    x: direction === 0 ? 0 : direction > 0 ? -14 : 14,
    scale: 0.996,
  }),
};

interface MotionStageProps {
  direction?: number;
  className?: string;
  children: React.ReactNode;
}

/** 页面与子页签方向感知过场容器（配合 AnimatePresence mode="popLayout" 使用）。 */
export const MotionStage: React.FC<MotionStageProps> = ({ direction = 0, className = "", children }) => (
  <motion.div
    custom={direction}
    variants={stageVariants}
    initial="enter"
    animate="center"
    exit="exit"
    transition={{
      x: SPRING_SMOOTH,
      scale: SPRING_SMOOTH,
      opacity: { duration: 0.2, ease: EASE_APPLE },
    }}
    className={`motion-stage ${className}`.trim()}
    style={{ width: "100%" }}
  >
    {children}
  </motion.div>
);

const buildContainerVariants = {
  hidden: {},
  show: {
    transition: {
      staggerChildren: 0.042,
      delayChildren: 0.02,
    },
  },
};

const buildItemVariants = {
  hidden: {
    opacity: 0,
    y: 12,
    scale: 0.988,
  },
  show: {
    opacity: 1,
    y: 0,
    scale: 1,
    transition: SPRING_BUILD,
  },
};

interface BuildProps {
  className?: string;
  style?: MotionStyle;
  children: React.ReactNode;
}

/** 交错建构编排容器。 */
export const BuildContainer: React.FC<BuildProps> = ({ className = "", style, children }) => (
  <motion.div
    variants={buildContainerVariants}
    initial="hidden"
    animate="show"
    className={className}
    style={style}
  >
    {children}
  </motion.div>
);

/** 交错建构子项（仅动画 transform/opacity，低耗顺滑）。 */
export const BuildItem: React.FC<BuildProps> = ({ className = "", style, children }) => (
  <motion.div variants={buildItemVariants} className={className} style={style}>
    {children}
  </motion.div>
);

interface ExpandCollapseProps {
  open: boolean;
  className?: string;
  children: React.ReactNode;
}

/** 对称展开/收起动画容器（适用于月历、二维码框、手动表单、内联笔记编辑器）。 */
export const ExpandCollapse: React.FC<ExpandCollapseProps> = ({ open, className = "", children }) => (
  <AnimatePresence initial={false}>
    {open && (
      <motion.div
        key="expand-panel"
        initial={{ height: 0, opacity: 0 }}
        animate={{ height: "auto", opacity: 1 }}
        exit={{ height: 0, opacity: 0 }}
        transition={{
          height: { duration: 0.28, ease: EASE_APPLE },
          opacity: { duration: 0.2, ease: EASE_APPLE },
        }}
        className={className}
        style={{ overflow: "hidden" }}
      >
        {children}
      </motion.div>
    )}
  </AnimatePresence>
);
