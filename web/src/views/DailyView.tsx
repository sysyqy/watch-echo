/** 「今日」Bento 看板：时间环形甜甜圈 + 观看投入度 + 作息节律 + 结构化今日概览 + 24h 曲线与内容主题条 + SWR 0ms 缓存。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import { api, CalendarDay, formatSyncMinute, HistoryItem, PlatformKey, PLATFORM_META } from "../api";
import { EChartBox } from "../components/Charts";
import { ContributionDatePicker } from "../components/ContributionDatePicker";
import { IconChat, IconExternal, IconRefresh, IconSpark } from "../components/Icons";
import { MarkdownBlock } from "../components/MarkdownBlock";
import { VideoCard } from "../components/VideoCard";
import { getCache, invalidateCache, setCache } from "../store/cache";
import type { SettingsSubTab } from "./SettingsView";

interface Props {
  today: string;
  platform: PlatformKey;
  dark: boolean;
  onNotify: (msg: string) => void;
  onRefreshBootstrap: () => Promise<void>;
  onGoSettings: (sub?: SettingsSubTab) => void;
  onOpenAiChat: () => void;
}

export const DailyView: React.FC<Props> = ({
  today,
  platform,
  dark,
  onNotify,
  onRefreshBootstrap,
  onGoSettings,
  onOpenAiChat,
}) => {
  const [selectedDate, setSelectedDate] = useState(today);
  const [calendarDays, setCalendarDays] = useState<CalendarDay[]>(
    () => getCache<CalendarDay[]>(`cal:${platform}`) || []
  );
  const [data, setData] = useState<any | null>(() => getCache<any>(`daily:${platform}:${today}`));
  const [catFilter, setCatFilter] = useState<"all" | "learning" | "entertainment" | "late">("all");
  const [generating, setGenerating] = useState(false);
  const [showFullAi, setShowFullAi] = useState(true);
  const [tldrBusy, setTldrBusy] = useState<string>("");
  const aiDigestRef = useRef<HTMLDivElement | null>(null);

  const loadDate = async (d: string) => {
    const safe = d > today ? today : d;
    const ck = `daily:${platform}:${safe}`;
    const cachedDaily = getCache<any>(ck);
    if (cachedDaily) setData(cachedDaily);
    const cachedCal = getCache<CalendarDay[]>(`cal:${platform}`);
    if (cachedCal) setCalendarDays(cachedCal);

    try {
      const [calRes, dailyRes] = await Promise.all([
        api.dailyCalendar(140, platform),
        api.getDaily(safe, platform),
      ]);
      setCalendarDays(calRes.days);
      setCache(`cal:${platform}`, calRes.days);
      setCache(ck, dailyRes);
      setData(dailyRes);
    } catch (err: any) {
      onNotify(err.message || "读取每日记录失败");
    }
  };

  useEffect(() => {
    loadDate(selectedDate);
  }, [selectedDate, platform]);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const res = await api.generateDaily(selectedDate, platform);
      setCache(`daily:${platform}:${selectedDate}`, res);
      setData(res);
      if (res.ai_ready) {
        setShowFullAi(true);
        window.setTimeout(() => {
          aiDigestRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }, 80);
      }
      await onRefreshBootstrap();
      onNotify(res.ai_ready ? "AI 今日复盘已生成并展开在下方" : "已更新本地统计（前往设置填入 AI Key 后可生成智能复盘）");
    } catch (err: any) {
      onNotify(err.message || "生成失败");
    } finally {
      setGenerating(false);
    }
  };

  const handleTldr = async (itemKey: string) => {
    setTldrBusy(itemKey);
    try {
      const res = await api.tldrVideo(itemKey);
      invalidateCache("daily:");
      invalidateCache("kb:");
      onNotify(`要点已提炼（${res.content_level}），并同步到笔记`);
      await loadDate(selectedDate);
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message || "提炼失败");
    } finally {
      setTldrBusy("");
    }
  };

  const handleMarkStatus = async (itemKey: string, status: "mastered" | "review" | "dismissed") => {
    try {
      await api.updateKnowledge(itemKey, { status });
      invalidateCache("daily:");
      invalidateCache("kb:");
      invalidateCache("dust:");
      onNotify(status === "mastered" ? "已标为「已掌握」" : "已加入「需回看」");
      await loadDate(selectedDate);
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const stats = data?.stats;

  // 1. 环形甜甜圈图（学习 / 解压 / 日常）
  const donutOption = useMemo<echarts.EChartsOption>(() => {
    const learn = Number(stats?.learning_minutes || 0);
    const ent = Number(stats?.entertainment_minutes || 0);
    const gen = Number(stats?.general_minutes || 0);
    const learnColor = dark ? "#3b82f6" : "#1d4ed8";
    const entColor = "#f59e0b";
    const genColor = dark ? "#334155" : "#cbd5e1";
    const emptyColor = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.06)";
    const hasData = learn + ent + gen > 0;
    return {
      tooltip: {
        trigger: "item",
        confine: true,
        formatter: "{b}：{c} 分钟（{d}%）",
      },
      series: [
        {
          type: "pie",
          radius: ["62%", "88%"],
          avoidLabelOverlap: false,
          label: { show: false },
          itemStyle: { borderWidth: 2, borderColor: dark ? "#151925" : "#ffffff" },
          data: hasData
            ? [
                { value: learn, name: "学习输入", itemStyle: { color: learnColor } },
                { value: ent, name: "轻松解压", itemStyle: { color: entColor } },
                { value: gen, name: "综合日常", itemStyle: { color: genColor } },
              ]
            : [{ value: 1, name: "暂无记录", itemStyle: { color: emptyColor } }],
        },
      ],
    };
  }, [stats, dark]);

  // 2. 24 小时丝滑面积曲线 + 时段背景带
  const hourlyOption = useMemo<echarts.EChartsOption>(() => {
    const arr: number[] = stats?.hourly_distribution || new Array(24).fill(0);
    const muted = dark ? "#8b94a8" : "#697284";
    const accent = dark ? "#3b82f6" : "#1d4ed8";
    const line = dark ? "rgba(255,255,255,0.07)" : "rgba(15,23,42,0.06)";
    const nightBand = dark ? "rgba(167, 139, 250, 0.06)" : "rgba(109, 40, 217, 0.04)";
    return {
      grid: { left: 28, right: 12, top: 14, bottom: 26 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params: unknown) => {
          const list = Array.isArray(params) ? params : [];
          if (!list.length) return "";
          const h = Number(list[0].dataIndex || 0);
          const cnt = Number(list[0].value || 0);
          const hStr = String(h).padStart(2, "0");
          return `<strong>${hStr}:00 – ${hStr}:59</strong><br/>观看 ${cnt} 条`;
        },
      },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: arr.map((_, h) => `${h}点`),
        axisLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 11, interval: 2 },
        axisTick: { show: false },
      },
      yAxis: {
        type: "value",
        minInterval: 1,
        splitLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 11 },
      },
      series: [
        {
          name: "观看条数",
          type: "line",
          smooth: 0.4,
          symbol: "circle",
          symbolSize: 5,
          showSymbol: false,
          data: arr,
          lineStyle: { color: accent, width: 2.4 },
          areaStyle: {
            color: dark ? "rgba(59,130,246,0.20)" : "rgba(29,78,216,0.13)",
          },
          markArea: {
            silent: true,
            itemStyle: { color: nightBand },
            data: [[{ xAxis: "0点" }, { xAxis: "5点" }], [{ xAxis: "23点" }, { xAxis: "23点" }]],
          },
        },
      ],
    };
  }, [stats, dark]);

  const lastSync = formatSyncMinute(data?.last_sync_at);
  const modelRaw = String(data?.report?.model_used || "");
  const modelLabel =
    !modelRaw || modelRaw === "local-deterministic" || modelRaw === "local-empty"
      ? "本地统计"
      : modelRaw;
  const hasAiText = Boolean(modelRaw && modelRaw !== "local-deterministic" && modelRaw !== "local-empty");
  const highlights = stats?.highlights;
  const topTopics: Array<{ name: string; count: number; minutes: number; ratio: number }> = stats?.top_topics || [];
  const topCreators: Array<{ name: string; count: number; minutes: number; author_mid?: number }> = stats?.top_creators || [];

  const totalVideos = Math.max(1, Number(stats?.total_videos || 0));
  const compPct = stats ? Math.round((stats.completed_count / totalVideos) * 100) : 0;
  const progPct = stats ? Math.round(((stats.in_progress_count + stats.suspected_reset_count) / totalVideos) * 100) : 0;
  const skimPct = Math.max(0, 100 - compPct - progPct);

  const filteredItems: HistoryItem[] = useMemo(() => {
    const raw: HistoryItem[] = data?.items || [];
    if (catFilter === "learning") return raw.filter((x) => x.category_type === "learning");
    if (catFilter === "entertainment") return raw.filter((x) => x.category_type === "entertainment");
    if (catFilter === "late") {
      return raw.filter((x) => {
        const hr = new Date((x.view_at || 0) * 1000).getHours();
        return hr >= 23 || hr < 5;
      });
    }
    return raw;
  }, [data?.items, catFilter]);

  return (
    <div className="view-stage">
      <div className="section-header">
        <div>
          <h1 className="section-title">
            {selectedDate === today
              ? platform === "all"
                ? "今日回响"
                : `今日${PLATFORM_META[platform].brand}`
              : `${selectedDate} 回放`}
          </h1>
          {lastSync && (
            <div className="mono" style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
              上次同步 {lastSync}
            </div>
          )}
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {(data?.ai_report_dates || [])
            .filter((d: string) => !d.includes(":") && d !== selectedDate)
            .slice(0, 1)
            .map((d: string) => (
              <button
                key={d}
                type="button"
                className="btn btn-sm"
                title="跳转到最近一份已生成的 AI 复盘日期"
                onClick={() => setSelectedDate(d)}
              >
                查看 {d} 复盘
              </button>
            ))}
          <button type="button" className="btn btn-soft" onClick={onOpenAiChat}>
            <IconChat size={15} /> AI 对话
          </button>
          <button type="button" className="btn btn-primary" disabled={generating} onClick={handleGenerate}>
            <IconSpark size={15} />
            {generating ? "生成中..." : data?.ai_ready ? "生成 AI 总结" : "刷新统计"}
          </button>
        </div>
      </div>

      {/* 14 天日期条 + 迷你热力图 + 展开月历 */}
      <ContributionDatePicker
        days={calendarDays}
        today={today}
        selectedDate={selectedDate}
        dark={dark}
        onSelectDate={(d) => setSelectedDate(d > today ? today : d)}
      />

      {/* 多样式 Bento 核心看板（环形时间图 + 投入度进度条 + 作息状态卡） */}
      {stats && (
        <div className="grid-3">
          {/* Card 1：今日时间环形图 */}
          <div className="card" style={{ display: "grid", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="kpi-label">时间归属</span>
              <span className="pill num">{stats.total_videos} 条记录</span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
              <div style={{ position: "relative", width: 118, height: 118, flexShrink: 0 }}>
                <EChartBox option={donutOption} height={118} />
                <div
                  style={{
                    position: "absolute",
                    inset: 0,
                    display: "grid",
                    placeItems: "center",
                    pointerEvents: "none",
                    textAlign: "center",
                  }}
                >
                  <div>
                    <div className="num" style={{ fontSize: 18, fontWeight: 600, lineHeight: 1.1 }}>
                      {stats.total_minutes}
                    </div>
                    <div style={{ fontSize: 10.5, color: "var(--muted)" }}>分钟</div>
                  </div>
                </div>
              </div>
              <div style={{ display: "grid", gap: 7, flex: 1, fontSize: 12.5 }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <span className="date-pill-dot" style={{ background: "var(--learn)" }} /> 学习
                  </span>
                  <span className="mono">{stats.learning_minutes} 分</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <span className="date-pill-dot" style={{ background: "var(--ent)" }} /> 解压
                  </span>
                  <span className="mono">{stats.entertainment_minutes} 分</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <span className="date-pill-dot" style={{ background: "var(--general)" }} /> 日常
                  </span>
                  <span className="mono">{stats.general_minutes} 分</span>
                </div>
              </div>
            </div>
          </div>

          {/* Card 2：观看投入度与专注评分 */}
          <div className="card" style={{ display: "grid", gap: 12, alignContent: "space-between" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="kpi-label">观看投入度</span>
              <span className={`pill num ${stats.focus_score >= 65 ? "pill-ok" : "pill-accent"}`}>
                清醒指数 {stats.focus_score}
              </span>
            </div>
            <div>
              <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
                <span className="kpi-value">{stats.learning_ratio}%</span>
                <span style={{ fontSize: 12.5, color: "var(--muted)" }}>主动学习占比</span>
              </div>
              <div className="energy-bar" style={{ marginTop: 10 }}>
                <div style={{ width: `${compPct}%`, background: "var(--ok)" }} />
                <div style={{ width: `${progPct}%`, background: "var(--accent)" }} />
                <div style={{ width: `${skimPct}%`, background: "var(--general)" }} />
              </div>
            </div>
            <div className="mono" style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--muted)" }}>
              <span>看完 {stats.completed_count}</span>
              <span>半程 {stats.in_progress_count + stats.suspected_reset_count}</span>
              <span>略过 {stats.skimmed_count}</span>
            </div>
          </div>

          {/* Card 3：活跃高峰与作息 */}
          <div className="card" style={{ display: "grid", gap: 12, alignContent: "space-between" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="kpi-label">高峰与作息</span>
              <span className={`pill ${stats.late_night_videos > 2 ? "pill-warn" : "pill-ok"}`}>
                {stats.late_night_videos > 2 ? "注意早睡" : "作息平稳"}
              </span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
              <div>
                <div className="kpi-value">
                  {stats.peak_hour >= 0 ? `${String(stats.peak_hour).padStart(2, "0")}:00` : "--:--"}
                </div>
                <div style={{ fontSize: 12.5, color: "var(--muted)", marginTop: 4 }}>最常打开时段</div>
              </div>
              <div style={{ textAlign: "right" }}>
                <div className="kpi-value" style={{ fontSize: 24 }}>
                  {stats.late_night_videos} <span style={{ fontSize: 13, fontWeight: 400 }}>条</span>
                </div>
                <div className="mono" style={{ fontSize: 12, color: "var(--muted)", marginTop: 4 }}>
                  深夜 {stats.late_night_minutes} 分钟
                </div>
              </div>
            </div>
            <div className="mono" style={{ fontSize: 12, color: "var(--muted)" }}>
              深夜时段统计窗口：23:00 – 05:00
            </div>
          </div>
        </div>
      )}

      {data && data.items.length === 0 ? (
        <div className="card empty-state">
          <div style={{ fontSize: 16, fontWeight: 600, color: "var(--text)" }}>
            {selectedDate} 暂无{PLATFORM_META[platform].short === "全部" ? "" : PLATFORM_META[platform].short}观看记录
          </div>
          <p style={{ maxWidth: 440 }}>
            可点击上方日期切换往期，或前往设置绑定 B站账号、无感同步本机抖音/油管记录。
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onGoSettings("account")}
          >
            前往账号与同步设置
          </button>
        </div>
      ) : (
        <div className="grid-12">
          {/* AI 已生成的每日复盘卡片（默认展开，位置醒目） */}
          {hasAiText && (
            <div ref={aiDigestRef} className="card card-focus" style={{ gridColumn: "span 12", display: "grid", gap: 14 }}>
              <div className="card-head" style={{ marginBottom: 0 }}>
                <div className="card-title">
                  <IconSpark size={15} /> AI 每日复盘
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <span className="pill pill-accent">{modelLabel}</span>
                  {(data?.report?.tokens_used ?? 0) > 0 && (
                    <span className="pill mono">{data?.report?.tokens_used} tokens</span>
                  )}
                  <button type="button" className="btn btn-sm" onClick={() => setShowFullAi((v) => !v)}>
                    {showFullAi ? "收起正文" : "展开全文"}
                  </button>
                </div>
              </div>

              {data?.report?.ai_structured?.headline && (
                <div className="card-subtle" style={{ borderLeft: "3px solid var(--accent)", fontSize: 15, fontWeight: 500 }}>
                  {data.report.ai_structured.headline}
                </div>
              )}

              {Array.isArray(data?.report?.ai_structured?.learned_points) &&
                data.report.ai_structured.learned_points.length > 0 && (
                  <div style={{ display: "grid", gap: 6 }}>
                    <div className="kpi-label">关键收获</div>
                    <ul style={{ paddingLeft: 18, display: "grid", gap: 5, fontSize: 13.5, color: "var(--text-secondary)" }}>
                      {data.report.ai_structured.learned_points.map((pt: string, idx: number) => (
                        <li key={idx}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                )}

              {(data?.report?.ai_structured?.entertainment_note ||
                data?.report?.ai_structured?.anti_dust_suggestion) && (
                <div className="grid-2" style={{ gap: 12 }}>
                  {data.report.ai_structured.entertainment_note && (
                    <div className="card-subtle" style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                      <div className="kpi-label" style={{ marginBottom: 4 }}>娱乐节奏</div>
                      {data.report.ai_structured.entertainment_note}
                    </div>
                  )}
                  {data.report.ai_structured.anti_dust_suggestion && (
                    <div className="card-subtle" style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                      <div className="kpi-label" style={{ marginBottom: 4 }}>建议收尾</div>
                      {data.report.ai_structured.anti_dust_suggestion}
                    </div>
                  )}
                </div>
              )}

              {showFullAi && data?.report?.ai_markdown && (
                <div className="card-subtle">
                  <MarkdownBlock content={data.report.ai_markdown} />
                </div>
              )}
            </div>
          )}

          {/* 左栏：结构化清晰卡片式总结 */}
          <div className="card span-7" style={{ display: "grid", gap: 16, alignContent: "start" }}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <div className="card-title">
                <IconSpark size={15} /> 今日概览
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <span className="pill">{modelLabel}</span>
                {(data?.report?.tokens_used ?? 0) > 0 && (
                  <span className="pill mono">{data?.report?.tokens_used} tokens</span>
                )}
              </div>
            </div>

            {highlights && (
              <div style={{ display: "grid", gap: 14 }}>
                <div
                  className="card-subtle"
                  style={{ borderLeft: "3px solid var(--accent)", fontSize: 14.5, fontWeight: 500 }}
                >
                  {highlights.headline}
                </div>

                {highlights.learning_picks?.length > 0 && (
                  <div style={{ display: "grid", gap: 8 }}>
                    <div className="kpi-label">重点输入</div>
                    {highlights.learning_picks.map((lp: any) => (
                      <a
                        key={lp.item_key}
                        href={lp.url}
                        target="_blank"
                        rel="noreferrer"
                        className="card-subtle"
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 12,
                          padding: "10px 14px",
                        }}
                      >
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 500, fontSize: 13.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                            {lp.title}
                          </div>
                          <div style={{ fontSize: 12, color: "var(--muted)" }}>
                            {lp.author} · 约 {lp.minutes} 分钟
                          </div>
                        </div>
                        <IconExternal size={13} />
                      </a>
                    ))}
                  </div>
                )}

                {highlights.half_picks?.length > 0 && (
                  <div style={{ display: "grid", gap: 8 }}>
                    <div className="kpi-label">待续看长视频</div>
                    {highlights.half_picks.map((hp: any) => (
                      <a
                        key={hp.item_key}
                        href={hp.url}
                        target="_blank"
                        rel="noreferrer"
                        className="card-subtle"
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 12,
                          padding: "10px 14px",
                        }}
                      >
                        <span style={{ fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {hp.title}
                        </span>
                        <span className="pill pill-accent mono">看到 {hp.pct}%</span>
                      </a>
                    ))}
                  </div>
                )}

                <div style={{ fontSize: 13, color: "var(--muted)" }}>{highlights.reflection}</div>
              </div>
            )}
          </div>

          {/* 右栏：24h 曲线 + 自然主题分布条 + 今日常看创作者 */}
          <div className="card span-5" style={{ display: "grid", gap: 16, alignContent: "start" }}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <div className="card-title">24 小时节律</div>
              <span style={{ fontSize: 12, color: "var(--muted)" }}>紫带为深夜</span>
            </div>
            <EChartBox option={hourlyOption} height={185} />

            {topTopics.length > 0 && (
              <div style={{ display: "grid", gap: 9 }}>
                <div className="kpi-label">内容主题分布</div>
                {topTopics.slice(0, 5).map((tp) => (
                  <div key={tp.name} className="topic-row">
                    <span style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {tp.name}
                    </span>
                    <div className="topic-bar-bg">
                      <div className="topic-bar-fill" style={{ width: `${Math.max(6, tp.ratio)}%` }} />
                    </div>
                    <span className="mono" style={{ fontSize: 12, color: "var(--muted)", textAlign: "right" }}>
                      {tp.minutes}分
                    </span>
                  </div>
                ))}
              </div>
            )}

            {topCreators.length > 0 && (
              <div style={{ display: "grid", gap: 8, paddingTop: 6, borderTop: "1px solid var(--line)" }}>
                <div className="kpi-label">今日常看创作者</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {topCreators.map((c) => (
                    <span key={c.name} className="pill num">
                      {c.name} · {c.count}条
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 下方全宽视频卡片清单 */}
          <div className="card" style={{ gridColumn: "span 12" }}>
            <div className="card-head">
              <div className="card-title">观看明细（{filteredItems.length} 条）</div>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <div className="sub-tabs">
                  {[
                    { id: "all", label: "全部" },
                    { id: "learning", label: "学习" },
                    { id: "entertainment", label: "解压" },
                    { id: "late", label: "深夜" },
                  ].map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      className={`sub-tab ${catFilter === t.id ? "active" : ""}`}
                      onClick={() => setCatFilter(t.id as any)}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
                <button type="button" className="btn btn-sm" onClick={() => loadDate(selectedDate)}>
                  <IconRefresh size={13} /> 刷新
                </button>
              </div>
            </div>
            <div className="bili-card-list">
              {filteredItems.map((item) => (
                <VideoCard
                  key={item.item_key}
                  item={item}
                  busyTldr={tldrBusy === item.item_key}
                  onTldr={handleTldr}
                  onMarkStatus={handleMarkStatus}
                />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
