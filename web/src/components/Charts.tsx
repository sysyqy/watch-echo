/** 图表组件：ECharts 封装与 365 天活跃热力图（自适应尺寸、平滑过渡、随平台主题变色）。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";

interface EChartBoxProps {
  option: echarts.EChartsOption;
  height?: number;
}

export const EChartBox: React.FC<EChartBoxProps> = ({ option, height = 240 }) => {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const instRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!hostRef.current) return;
    const chart = echarts.init(hostRef.current);
    instRef.current = chart;
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(hostRef.current);
    return () => {
      ro.disconnect();
      chart.dispose();
      instRef.current = null;
    };
  }, []);

  useEffect(() => {
    instRef.current?.setOption(option, true);
  }, [option]);

  return <div ref={hostRef} style={{ width: "100%", height }} />;
};

interface HeatmapItem {
  date: string;
  count: number;
  minutes: number;
}

interface YearHeatmapProps {
  year: number;
  data: HeatmapItem[];
  dark: boolean;
  accentHex?: string;
}

function hexToRgbTuple(hex: string): string {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return "0,113,227";
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `${r},${g},${b}`;
}

export const YearHeatmap: React.FC<YearHeatmapProps> = ({ year, data, dark, accentHex }) => {
  const [hovered, setHovered] = useState<HeatmapItem | null>(null);

  const { cells, monthLabels } = useMemo(() => {
    const map = new Map<string, HeatmapItem>();
    for (const d of data) map.set(d.date, d);

    const start = new Date(year, 0, 1);
    const end = new Date(year, 11, 31);
    const offsetDow = start.getDay();
    const out: Array<{ date: string; count: number; minutes: number; week: number; dow: number }> = [];
    const months: Array<{ week: number; label: string }> = [];
    const seen = new Set<number>();
    let lastWeek = -10;

    const cur = new Date(start);
    let idx = 0;
    while (cur <= end) {
      const mo = cur.getMonth() + 1;
      const m = String(mo).padStart(2, "0");
      const day = String(cur.getDate()).padStart(2, "0");
      const key = `${year}-${m}-${day}`;
      const found = map.get(key);
      const pos = idx + offsetDow;
      const week = Math.floor(pos / 7);
      if (!seen.has(mo)) {
        seen.add(mo);
        if (week - lastWeek >= 3) {
          months.push({ week, label: `${mo}月` });
          lastWeek = week;
        }
      }
      out.push({
        date: key,
        count: found?.count || 0,
        minutes: found?.minutes || 0,
        week,
        dow: pos % 7,
      });
      cur.setDate(cur.getDate() + 1);
      idx += 1;
    }
    return { cells: out, monthLabels: months };
  }, [year, data]);

  const maxCount = useMemo(() => Math.max(1, ...cells.map((c) => c.count)), [cells]);
  const rgb = useMemo(() => hexToRgbTuple(accentHex || (dark ? "#3b82f6" : "#1d4ed8")), [accentHex, dark]);
  const solidHex = accentHex || (dark ? "#3b82f6" : "#1d4ed8");

  const fillFor = (count: number) => {
    if (count === 0) return dark ? "rgba(255,255,255,0.065)" : "rgba(15,23,42,0.055)";
    const ratio = count / maxCount;
    if (dark) {
      if (ratio < 0.25) return `rgba(${rgb},0.34)`;
      if (ratio < 0.55) return `rgba(${rgb},0.58)`;
      if (ratio < 0.85) return `rgba(${rgb},0.82)`;
      return solidHex;
    }
    if (ratio < 0.25) return `rgba(${rgb},0.24)`;
    if (ratio < 0.55) return `rgba(${rgb},0.48)`;
    if (ratio < 0.85) return `rgba(${rgb},0.74)`;
    return solidHex;
  };

  const topPad = 20;
  const cellSize = 14.5;
  const gap = 3.5;
  const totalWeeks = Math.max(53, ...cells.map((c) => c.week + 1));
  const width = totalWeeks * (cellSize + gap);
  const height = topPad + 7 * (cellSize + gap);

  return (
    <div className="heatmap-wrap heatmap-fade">
      <div className="heatmap-tip num">
        {hovered
          ? `${hovered.date}：观看 ${hovered.count} 条 · 约 ${hovered.minutes} 分钟`
          : "悬停任意方格查看当日观看频次与时长"}
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        onPointerLeave={() => setHovered(null)}
        style={{ display: "block", width: "100%", minWidth: 680, height: "auto" }}
      >
        {monthLabels.map((m) => (
          <text
            key={m.label}
            x={m.week * (cellSize + gap)}
            y={12}
            fill={dark ? "#8b93a6" : "#6c7382"}
            fontSize="11"
          >
            {m.label}
          </text>
        ))}
        {cells.map((c) => (
          <rect
            key={c.date}
            x={c.week * (cellSize + gap)}
            y={topPad + c.dow * (cellSize + gap)}
            width={cellSize}
            height={cellSize}
            rx={3.5}
            fill={fillFor(c.count)}
            style={{ transition: "fill 0.24s ease" }}
            onPointerEnter={() => setHovered({ date: c.date, count: c.count, minutes: c.minutes })}
          />
        ))}
      </svg>
    </div>
  );
};
