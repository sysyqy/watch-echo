/** 混合日期导航：严格单行防重叠顶栏 + 14 天横向日期条 + 精致 16 周迷你活跃热力图 + 展开式全历史月历。 */

import React, { useMemo, useState } from "react";
import { CalendarDay } from "../api";
import { IconCalendar, IconChevronLeft, IconChevronRight } from "./Icons";

interface Props {
  days: CalendarDay[];
  today: string;
  selectedDate: string;
  dark: boolean;
  onSelectDate: (date: string) => void;
}

function shiftDateStr(dateStr: string, delta: number): string {
  const [y, m, d] = dateStr.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1);
  dt.setDate(dt.getDate() + delta);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
}

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

export const ContributionDatePicker: React.FC<Props> = ({ days, today, selectedDate, dark, onSelectDate }) => {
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
      if (ratio < 0.3) return "rgba(59,130,246,0.34)";
      if (ratio < 0.65) return "rgba(59,130,246,0.62)";
      return "#3b82f6";
    }
    if (ratio < 0.3) return "rgba(29,78,216,0.26)";
    if (ratio < 0.65) return "rgba(29,78,216,0.56)";
    return "#1d4ed8";
  };

  // 精致固定比例近 20 周迷你热力图（绝不拉大变形，月份间隔 >= 3 周防重叠）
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
        if (week - lastMonthWeek >= 3) {
          months.push({ week, label: `${Number(item.date.slice(5, 7))}月` });
          lastMonthWeek = week;
        }
      }
      cells.push({ day: item, week, dow });
    });
    const weeks = Math.max(1, ...cells.map((c) => c.week + 1));
    return { cells, weeks, months };
  }, [days]);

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

  const hCell = 11;
  const hGap = 3;
  const hTop = 15;
  const hWidth = miniHeat.weeks * (hCell + hGap);
  const hHeight = hTop + 7 * (hCell + hGap);

  return (
    <div className="card" style={{ padding: "18px 22px", display: "grid", gap: 14 }}>
      {/* 左右严格两端对齐单行头部，彻底避免按钮挤压 */}
      <div className="contrib-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <span style={{ fontWeight: 600, fontSize: 15 }}>近期足迹</span>
          <span className="pill pill-accent mono">{selectedDate === today ? "今天" : selectedDate}</span>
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

      {/* 14 天横向日期条 */}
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
              <span className="mono" style={{ fontSize: 12.5, fontWeight: isSel ? 600 : 500 }}>
                {item.mmdd}
              </span>
              <span className="date-pill-dot" style={{ background: fillFor(item.count) }} />
            </button>
          );
        })}
      </div>

      {/* 底部并置精致迷你活跃热力图（固定 11px 小格） + 汇总信息 */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 16,
          flexWrap: "wrap",
          paddingTop: 10,
          borderTop: "1px solid var(--line)",
        }}
      >
        <div style={{ overflowX: "auto", maxWidth: "100%" }}>
          <svg
            width={hWidth}
            height={hHeight}
            viewBox={`0 0 ${hWidth} ${hHeight}`}
            onPointerLeave={() => setHovered(null)}
            style={{ display: "block" }}
          >
            {miniHeat.months.map((m) => (
              <text
                key={`${m.week}-${m.label}`}
                x={m.week * (hCell + hGap)}
                y={10}
                fill={dark ? "#8b94a8" : "#697284"}
                fontSize="10"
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
                  rx={2.5}
                  fill={fillFor(c.day.count)}
                  stroke={isSel ? (dark ? "#ffffff" : "#151821") : "none"}
                  strokeWidth={isSel ? 1.5 : 0}
                  style={{ cursor: "pointer" }}
                  onPointerEnter={() => setHovered(c.day)}
                  onClick={() => {
                    onSelectDate(c.day.date);
                    setWindowEnd(c.day.date > today ? today : c.day.date);
                  }}
                />
              );
            })}
          </svg>
        </div>

        <div className="mono" style={{ fontSize: 12.5, color: "var(--muted)" }}>
          {activeInfo
            ? `${activeInfo.date} 观看 ${activeInfo.count} 条，约 ${activeInfo.minutes} 分钟（学习 ${activeInfo.learning_minutes} 分钟）`
            : `${selectedDate} 暂无记录`}
        </div>
      </div>

      {/* 展开式任意月份网格日历 */}
      {showMonthCal && (
        <div className="card-subtle sub-stage" style={{ display: "grid", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <strong className="mono" style={{ fontSize: 13.5 }}>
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
                  <span className="mono" style={{ fontWeight: isSel ? 600 : 500 }}>
                    {cell.day}
                  </span>
                  <span className="date-pill-dot" style={{ width: 5, height: 5, background: fillFor(hit?.count || 0) }} />
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
