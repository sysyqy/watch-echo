/** Apple Design 规范单色线性 SVG 图标集（16px，1.5px 统一描边，零 Emoji）。 */

import React from "react";

interface IconProps {
  size?: number;
}

const base = (size: number): React.SVGProps<SVGSVGElement> => ({
  width: size,
  height: size,
  viewBox: "0 0 20 20",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.5,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
});

export const IconEcho: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <circle cx="12" cy="12" r="2.6" fill="currentColor" />
    <path
      d="M7.8 8.2a5.8 5.8 0 0 0 0 7.6M16.2 8.2a5.8 5.8 0 0 1 0 7.6"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
    />
    <path
      d="M4.6 5.4a9.6 9.6 0 0 0 0 13.2M19.4 5.4a9.6 9.6 0 0 1 0 13.2"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      opacity="0.72"
    />
  </svg>
);

export const IconCalendar: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <rect x="3" y="4.5" width="14" height="12.5" rx="2.5" />
    <path d="M6.5 2.5v3M13.5 2.5v3M3 8.5h14" />
  </svg>
);

export const IconClock: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <circle cx="10" cy="10" r="7" />
    <path d="M10 6v4l2.5 1.8" />
  </svg>
);

export const IconBook: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M3.5 4.5h5a2 2 0 0 1 2 2v10a1.5 1.5 0 0 0-1.5-1.5h-5.5z" />
    <path d="M16.5 4.5h-5a2 2 0 0 0-2 2v10a1.5 1.5 0 0 1 1.5-1.5h5.5z" />
  </svg>
);

export const IconChart: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M3.5 16.5h13" />
    <path d="M5.5 13.5V9.5M10 13.5V5.5M14.5 13.5V8" />
  </svg>
);

export const IconSliders: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M3.5 6h13M3.5 14h13" />
    <circle cx="7.5" cy="6" r="2" fill="var(--thumb-bg)" />
    <circle cx="13" cy="14" r="2" fill="var(--thumb-bg)" />
  </svg>
);

export const IconRefresh: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M16 10a6 6 0 1 1-1.6-4.1" />
    <path d="M16 4v3.2h-3.2" />
  </svg>
);

export const IconShield: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M10 2.5L4 5v4.8c0 3.7 2.5 6.4 6 7.7 3.5-1.3 6-4 6-7.7V5z" />
    <path d="M7.6 10.2l1.6 1.6 3.4-3.6" />
  </svg>
);

export const IconSpark: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M10 3l1.6 4.4L16 9l-4.4 1.6L10 15l-1.6-4.4L4 9l4.4-1.6z" />
  </svg>
);

export const IconChat: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h7A2.5 2.5 0 0 1 16 5.5v5.5a2.5 2.5 0 0 1-2.5 2.5H9l-3.5 3v-3H6.5A2.5 2.5 0 0 1 4 11z" />
  </svg>
);

export const IconDownload: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M10 3.5v9M6.5 9.5L10 13l3.5-3.5M4 16h12" />
  </svg>
);

export const IconSun: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <circle cx="10" cy="10" r="3.2" />
    <path d="M10 2.8v1.6M10 15.6v1.6M2.8 10h1.6M15.6 10h1.6M4.9 4.9l1.1 1.1M14 14l1.1 1.1M15.1 4.9L14 6M6 14l-1.1 1.1" />
  </svg>
);

export const IconMoon: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M15.5 11.8A6 6 0 0 1 8.2 4.5a6.2 6.2 0 1 0 7.3 7.3z" />
  </svg>
);

export const IconSearch: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <circle cx="9" cy="9" r="5.2" />
    <path d="M13 13l3.5 3.5" />
  </svg>
);

export const IconExternal: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...base(size)}>
    <path d="M11 4h5v5M16 4l-6.5 6.5M14 11.5v3.5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3.5" />
  </svg>
);

export const IconCheck: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <path d="M4.5 10.5l3.5 3.5 7.5-8" />
  </svg>
);

export const IconClose: React.FC<IconProps> = ({ size = 16 }) => (
  <svg {...base(size)}>
    <path d="M5 5l10 10M15 5L5 15" />
  </svg>
);

export const IconChevronLeft: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <path d="M12 4.5L6.5 10 12 15.5" />
  </svg>
);

export const IconChevronRight: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <path d="M8 4.5L13.5 10 8 15.5" />
  </svg>
);

export const IconRepeat: React.FC<IconProps> = ({ size = 13 }) => (
  <svg {...base(size)}>
    <path d="M15 7H6.5A2.5 2.5 0 0 0 4 9.5v1" />
    <path d="M13 5l2 2-2 2" />
    <path d="M5 13h8.5a2.5 2.5 0 0 0 2.5-2.5v-1" />
    <path d="M7 15l-2-2 2-2" />
  </svg>
);

export const IconStar: React.FC<IconProps> = ({ size = 13 }) => (
  <svg {...base(size)}>
    <path d="M10 3.2l2 4.1 4.5.6-3.2 3.2.8 4.5L10 13.4 5.9 15.6l.8-4.5-3.2-3.2 4.5-.6z" />
  </svg>
);

export const IconWallet: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <rect x="3" y="5" width="14" height="10" rx="2.5" />
    <path d="M13 10h4" />
    <circle cx="13" cy="10" r="0.8" fill="currentColor" />
  </svg>
);

export const IconUndo: React.FC<IconProps> = ({ size = 13 }) => (
  <svg {...base(size)}>
    <path d="M5 8h7a3.5 3.5 0 0 1 0 7H8" />
    <path d="M7.5 5.5L5 8l2.5 2.5" />
  </svg>
);

export const IconSmartphone: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <rect x="5.5" y="2.5" width="9" height="15" rx="2" />
    <path d="M9 14.8h2" />
  </svg>
);

export const IconTrash: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...base(size)}>
    <path d="M4 5.5h12M8 5.5V3.8h4v1.7M6 5.5l.6 10.2a1.2 1.2 0 0 0 1.2 1.1h4.4a1.2 1.2 0 0 0 1.2-1.1L14 5.5" />
  </svg>
);

export const IconPlus: React.FC<IconProps> = ({ size = 15 }) => (
  <svg {...base(size)}>
    <path d="M10 4v12M4 10h12" />
  </svg>
);

export const IconExpand: React.FC<IconProps> = ({ size = 14 }) => (
  <svg {...base(size)}>
    <path d="M12.5 3.5h4v4M16.5 3.5l-5 5M7.5 16.5h-4v-4M3.5 16.5l5-5" />
  </svg>
);

export const ProviderAvatar: React.FC<{ provider?: string; size?: number }> = ({ provider = "deepseek", size = 28 }) => {
  const p = provider.toLowerCase();
  if (p === "deepseek") {
    return (
      <span className="provider-avatar provider-deepseek" style={{ width: size, height: size }} title="DeepSeek">
        <svg width={Math.round(size * 0.62)} height={Math.round(size * 0.62)} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M21 11.4c-.7 4.4-4.7 7.6-9.7 7.6-4.7 0-8.3-2.9-8.3-6.8 0-3.2 2.4-6.1 6-6.9 1.6-.4 3.4 0 4.6 1 .5.4 1.2.4 1.7-.1.9-.9 2.3-1.4 3.7-1.1-1 .9-1.5 2-1.3 3.1.2.9 1.2 1.6 2.5 1.7.5 0 .9.7.8 1.5z" />
        </svg>
      </span>
    );
  }
  const map: Record<string, { label: string; bg: string; fg: string }> = {
    siliconflow: { label: "硅", bg: "rgba(124, 58, 237, 0.16)", fg: "#7c3aed" },
    g_family: { label: "G", bg: "rgba(37, 99, 235, 0.16)", fg: "#2563eb" },
    o_family: { label: "O", bg: "rgba(16, 185, 129, 0.16)", fg: "#059669" },
    c_family: { label: "C", bg: "rgba(217, 119, 6, 0.16)", fg: "#d97706" },
    ollama: { label: "L", bg: "rgba(71, 85, 105, 0.18)", fg: "#475569" },
  };
  const info = map[p] || { label: "AI", bg: "var(--accent-soft)", fg: "var(--accent)" };
  return (
    <span
      className="provider-avatar"
      style={{ width: size, height: size, background: info.bg, color: info.fg }}
      title={provider}
    >
      {info.label}
    </span>
  );
};
