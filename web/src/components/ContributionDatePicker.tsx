/** 复合日期导航：14 天横向日期条 + 20 周活跃热力图 + GitHub 风格近期活跃趋势图 + 展开月历。 */

import React, { useMemo, useState } from "react";
import type * as echarts from "echarts";
import { CalendarDay, platformAccent, PlatformKey } from "../api";
import { EChartBox } from "./Charts";
import { IconCalendar, IconChevronLeft, IconChevronRight } from "./Icons";
import { ExpandCollapse } from "./Motion";

interface Props {
  days: CalendarDay[];
  today: string;
  selectedDate: string;
  platform: PlatformKey;
  dark: boolean;
  onSelectDate: (date: string) => void;
}

function shiftDateStr(dateStr: string, delta: number): string {
  const [y, m, d] = dateStr.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1);
  dt.setDate(dt.getDate() + delta);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
}

function hexToRgb(hex: string): string {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return "0,113,227";
  return `${parseInt(clean.slice(0, 2), 16)},${parseInt(clean.slice(2, 4), 16)},${parseInt(clean.slice(4, 6), 16)}`;
}

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

export const ContributionDatePicker: React.FC<Props> = ({
  days,
  today,
  selectedDate,
  platform,
  dark,
  onSelectDate,
}) => {
  const [windowEnd, setWindowEnd] = useState<string>(today);
  const [showMonthCal, setShowMonthCal] = useState(false);
  const [hovered, setHovered] = useState<CalendarDay | null>(null);
  const [calYear, setCalYear] = useState<number>(() => Number(selectedDate.slice(0, 4)) || Number(today.slice(0, 4)));
  const [calMonth, setCalMonth] = useState<number>(() => Number(selectedDate.slice(5, 7)) || Number(today.slice(5, 7)));

  const dayMap = useMemo(() => {
    const map = new Map<string, CalendarDay>();
    for (const d of days) map.set(d.date, d);
    return map;
  }, [days]);

  const maxCount = useMemo(() => Math.max(1, ...days.map((x) => x.count)), [days]);
  const accent = platformAccent(platform, dark);
  const accentRgb = useMemo(() => hexToRgb(accent), [accent]);

  const stripDays = useMemo(() => {
    const list: Array<{ date: string; mmdd: string; wk: string; count: number; minutes: number }> = [];
    for (let i = 13; i >= 0; i--) {
      const ds = shiftDateStr(windowEnd, -i);
      const [y, m, d] = ds.split("-").map(Number);
      const dow = new Date(y, (m || 1) - 1, d || 1).getDay();
      const hit = dayMap.get(ds);
      list.push({
        date: ds,
        mmdd: `${String(m).padStart(2, "0")}/${String(d).padStart(2, "0")}`,
        wk: ds === today ? "今天" : `周${WEEKDAYS[dow]}`,
        count: hit?.count || 0,
        minutes: hit?.minutes || 0,
      });
    }
    return list;
  }, [windowEnd, dayMap, today]);

  const fillFor = (count: number) => {
    if (count === 0) return dark ? "rgba(255,255,255,0.07)" : "rgba(15,23,42,0.065)";
    const ratio = count / maxCount;
    if (dark) {
      if (ratio < 0.3) return `rgba(${accentRgb},0.36)`;
      if (ratio < 0.65) return `rgba(${accentRgb},0.64)`;
      return accent;
    }
    if (ratio < 0.3) return `rgba(${accentRgb},0.28)`;
    if (ratio < 0.65) return `rgba(${accentRgb},0.56)`;
    return accent;
  };

  // 近 20 周热力图（放宽方格与月间隔防重叠）
  const miniHeat = useMemo(() => {
    if (!days.length) return { cells: [], weeks: 20, months: [] as Array<{ week: number; label: string }> };
    const firstDate = days[0].date;
    const [y, m, d] = firstDate.split("-").map(Number);
    const startDow = new Date(y, (m || 1) - 1, d || 1).getDay();
    const cells: Array<{ day: CalendarDay; week: number; dow: number }> = [];
    const months: Array<{ week: number; label: string }> = [];
    const seenM = new Set<string>();
    let lastMonthWeek = -10;

    days.forEach((item, idx) => {
      const pos = idx + startDow;
      const week = Math.floor(pos / 7);
      const dow = pos % 7;
      const ym = item.date.slice(0, 7);
      if (!seenM.has(ym)) {
        seenM.add(ym);
        if (week - lastMonthWeek >= 4) {
          months.push({ week, label: `${Number(item.date.slice(5, 7))}月` });
          lastMonthWeek = week;
        }
      }
      cells.push({ day: item, week, dow });
    });
    const weeks = Math.max(1, ...cells.map((c) => c.week + 1));
    return { cells, weeks, months };
  }, [days]);

  // 右侧配套 GitHub 风格近 21 天活跃柱状分布图（消除右侧留白）
  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const slice = days.slice(-21);
    const muted = dark ? "#8b94a8" : "#697284";
    const line = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.06)";
    return {
      grid: { left: 26, right: 8, top: 10, bottom: 20 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [];
          if (!arr.length) return "";
          const item = slice[arr[0].dataIndex];
          if (!item) return "";
          return `<strong>${item.date}</strong><br/>观看 ${item.count} 条 · ${item.minutes} 分钟`;
        },
      },
      xAxis: {
        type: "category",
        data: slice.map((x) => x.date.slice(5)),
        axisLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 10, interval: 4 },
        axisTick: { show: false },
      },
      yAxis: {
        type: "value",
        minInterval: 1,
        splitLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 10 },
      },
      series: [
        {
          name: "日频次",
          type: "bar",
          barMaxWidth: 10,
          data: slice.map((x) => ({
            value: x.count,
            itemStyle: {
              color: x.date === selectedDate ? accent : `rgba(${accentRgb},${dark ? 0.55 : 0.45})`,
              borderRadius: [4, 4, 0, 0],
            },
          })),
        },
      ],
    };
  }, [days, selectedDate, accent, accentRgb, dark]);

  const monthCells = useMemo(() => {
    const first = new Date(calYear, calMonth - 1, 1);
    const startOffset = first.getDay();
    const daysInMonth = new Date(calYear, calMonth, 0).getDate();
    const cells: Array<{ date: string; day: number } | null> = [];
    for (let i = 0; i < startOffset; i++) cells.push(null);
    for (let day = 1; day <= daysInMonth; day++) {
      const ds = `${calYear}-${String(calMonth).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
      cells.push({ date: ds, day });
    }
    return cells;
  }, [calYear, calMonth]);

  const shiftMonth = (delta: number) => {
    let m = calMonth + delta;
    let y = calYear;
    if (m < 1) {
      m = 12;
      y -= 1;
    } else if (m > 12) {
      m = 1;
      y += 1;
    }
    setCalYear(y);
    setCalMonth(m);
  };

  const nextWindowEnd = shiftDateStr(windowEnd, 14);
  const canNextWindow = windowEnd < today;
  const activeInfo = hovered || dayMap.get(selectedDate);

  const hCell = 13.5;
  const hGap = 3.5;
  const hTop = 18;
  const hWidth = miniHeat.weeks * (hCell + hGap);
  const hHeight = hTop + 7 * (hCell + hGap);

  return (
    <div className="card" style={{ padding: "20px 24px", display: "grid", gap: 16 }}>
      <div className="contrib-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <span style={{ fontWeight: 600, fontSize: 15 }}>近期足迹</span>
          <span className="pill pill-accent num">{selectedDate === today ? "今天" : selectedDate}</span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-sm" onClick={() => setWindowEnd(shiftDateStr(windowEnd, -14))}>
            <IconChevronLeft size={14} /> 前两周
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!canNextWindow}
            onClick={() => setWindowEnd(nextWindowEnd > today ? today : nextWindowEnd)}
          >
            后两周 <IconChevronRight size={14} />
          </button>
          {selectedDate !== today && (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              onClick={() => {
                setWindowEnd(today);
                onSelectDate(today);
              }}
            >
              回到今天
            </button>
          )}
          <button
            type="button"
            className={`btn btn-sm ${showMonthCal ? "btn-soft" : ""}`}
            onClick={() => setShowMonthCal((v) => !v)}
          >
            <IconCalendar size={13} /> {showMonthCal ? "收起月历" : "按月选择"}
          </button>
        </div>
      </div>

      <div className="date-strip">
        {stripDays.map((item) => {
          const isSel = item.date === selectedDate;
          return (
            <button
              key={item.date}
              type="button"
              className={`date-pill ${isSel ? "active" : ""}`}
              onClick={() => onSelectDate(item.date)}
              title={`${item.date} · 观看 ${item.count} 条 · ${item.minutes} 分钟`}
            >
              <span style={{ fontSize: 11, color: isSel ? "var(--accent)" : "var(--muted)" }}>{item.wk}</span>
              <span className="num" style={{ fontSize: 12.5, fontWeight: isSel ? 600 : 500 }}>
                {item.mmdd}
              </span>
              <span className="date-pill-dot" style={{ background: fillFor(item.count) }} />
            </button>
          );
        })}
      </div>

      {/* 左：20 周活跃热力图；右：近 21 天活跃趋势图，消除宽屏大块留白 */}
      <div className="contrib-bottom-grid">
        <div className="heatmap-fade" style={{ display: "grid", gap: 6, overflowX: "auto", maxWidth: "100%" }}>
          <svg
            width={hWidth}
            height={hHeight}
            viewBox={`0 0 ${hWidth} ${hHeight}`}
            onPointerLeave={() => setHovered(null)}
            style={{ display: "block", maxWidth: "100%", height: "auto" }}
          >
            {miniHeat.months.map((m) => (
              <text
                key={`${m.week}-${m.label}`}
                x={m.week * (hCell + hGap)}
                y={12}
                fill={dark ? "#8b94a8" : "#697284"}
                fontSize="10.5"
              >
                {m.label}
              </text>
            ))}
            {miniHeat.cells.map((c) => {
              const isSel = c.day.date === selectedDate;
              return (
                <rect
                  key={c.day.date}
                  x={c.week * (hCell + hGap)}
                  y={hTop + c.dow * (hCell + hGap)}
                  width={hCell}
                  height={hCell}
                  rx={3}
                  fill={fillFor(c.day.count)}
                  stroke={isSel ? (dark ? "#ffffff" : "#151821") : "none"}
                  strokeWidth={isSel ? 1.5 : 0}
                  style={{ cursor: "pointer", transition: "fill 0.22s ease" }}
                  onPointerEnter={() => setHovered(c.day)}
                  onClick={() => {
                    onSelectDate(c.day.date);
                    setWindowEnd(c.day.date > today ? today : c.day.date);
                  }}
                />
              );
            })}
          </svg>
          <div className="num" style={{ fontSize: 12.5, color: "var(--muted)" }}>
            {activeInfo
              ? `${activeInfo.date} · 观看 ${activeInfo.count} 条 · 约 ${activeInfo.minutes} 分钟（学习 ${activeInfo.learning_minutes} 分钟）`
              : `${selectedDate} 暂无记录`}
          </div>
        </div>

        <div className="card-subtle" style={{ padding: "12px 14px", display: "grid", gap: 4 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12 }}>
            <span style={{ color: "var(--muted)", fontWeight: 500 }}>近 3 周日活跃分布</span>
            <span className="num" style={{ color: "var(--accent)", fontSize: 12 }}>
              {selectedDate.slice(5)}
            </span>
          </div>
          <EChartBox option={trendOption} height={116} />
        </div>
      </div>

      <ExpandCollapse open={showMonthCal}>
        <div className="card-subtle" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <strong className="num" style={{ fontSize: 13.5 }}>
              {calYear} 年 {String(calMonth).padStart(2, "0")} 月
            </strong>
            <div style={{ display: "flex", gap: 6 }}>
              <button type="button" className="btn btn-sm" onClick={() => shiftMonth(-1)}>
                <IconChevronLeft size={13} /> 上月
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={`${calYear}-${String(calMonth).padStart(2, "0")}` >= today.slice(0, 7)}
                onClick={() => shiftMonth(1)}
              >
                下月 <IconChevronRight size={13} />
              </button>
            </div>
          </div>

          <div className="month-cal-grid">
            {WEEKDAYS.map((w) => (
              <div key={w} style={{ textAlign: "center", fontSize: 11, color: "var(--muted)", paddingBottom: 2 }}>
                {w}
              </div>
            ))}
            {monthCells.map((cell, idx) => {
              if (!cell) return <div key={`blank-${idx}`} />;
              const hit = dayMap.get(cell.date);
              const isFuture = cell.date > today;
              const isSel = cell.date === selectedDate;
              return (
                <button
                  key={cell.date}
                  type="button"
                  disabled={isFuture}
                  className={`month-cal-cell ${isSel ? "active" : ""}`}
                  onClick={() => {
                    onSelectDate(cell.date);
                    setWindowEnd(cell.date > today ? today : cell.date);
                  }}
                >
                  <span className="num" style={{ fontWeight: isSel ? 600 : 500 }}>
                    {cell.day}
                  </span>
                  <span className="date-pill-dot" style={{ width: 5, height: 5, background: fillFor(hit?.count || 0) }} />
                </button>
              );
            })}
          </div>
        </div>
      </ExpandCollapse>
    </div>
  );
};
