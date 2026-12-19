/** 「年度报告」重塑版：大字画像徽章、灵魂 UP 主真实头像、可展开/折叠大封面榜单、热门交叉榜、多平台汇总与离线 HTML 导出。 */

import React, { useEffect, useMemo, useState } from "react";
import type * as echarts from "echarts";
import { api, coverSrc, formatDateTimeFull, platformAccent, platformLabel, PlatformKey, PLATFORM_META } from "../api";
import { EChartBox, YearHeatmap } from "../components/Charts";
import { GlassTabs } from "../components/GlassTabs";
import { IconDownload, IconExternal, IconRepeat } from "../components/Icons";
import { BuildContainer, BuildItem } from "../components/Motion";
import { getCache, setCache } from "../store/cache";

interface Props {
  platform: PlatformKey;
  availableYears: number[];
  defaultYear: number;
  dark: boolean;
  onNotify: (msg: string) => void;
}

export const AnnualView: React.FC<Props> = ({ platform, availableYears, defaultYear, dark, onNotify }) => {
  const yearChoices = availableYears.length > 0 ? availableYears : [defaultYear];
  const [year, setYear] = useState<number>(yearChoices[0] || defaultYear);
  const [annual, setAnnual] = useState<any | null>(() => getCache<any>(`annual:${platform}:${yearChoices[0] || defaultYear}`));
  const [expandSpirit, setExpandSpirit] = useState(false);
  const [expandPickles, setExpandPickles] = useState(false);
  const [expandRewatch, setExpandRewatch] = useState(false);

  useEffect(() => {
    let alive = true;
    const ck = `annual:${platform}:${year}`;
    const cached = getCache<any>(ck);
    if (cached) setAnnual(cached);
    api
      .getAnnual(year, platform)
      .then((res) => {
        setCache(ck, res);
        if (alive) setAnnual(res);
      })
      .catch((err) => onNotify(err.message));
    return () => {
      alive = false;
    };
  }, [year, platform]);

  const accentHex = platformAccent(platform, dark);

  const driftOption = useMemo<echarts.EChartsOption>(() => {
    const months = annual?.monthly_drift || [];
    const muted = dark ? "#94a3b8" : "#667085";
    const entColor = "#f59e0b";
    const line = dark ? "rgba(255,255,255,0.07)" : "rgba(15,23,42,0.06)";
    return {
      grid: { left: 42, right: 14, top: 28, bottom: 28 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [];
          if (!arr.length) return "";
          const m = months[arr[0].dataIndex];
          if (!m) return "";
          return `<strong>${m.month}</strong>（共 ${m.total_videos} 条）<br/>学习输入：${m.learning_minutes} 分钟<br/>娱乐日常：${(
            m.entertainment_minutes + m.general_minutes
          ).toFixed(1)} 分钟<br/>主力分区：${m.top_zone}<br/>常看创作者：${m.top_creator}`;
        },
      },
      legend: { top: 0, right: 0, textStyle: { color: muted, fontSize: 12 }, itemWidth: 10, itemHeight: 10 },
      xAxis: {
        type: "category",
        data: months.map((m: any) => m.month),
        axisLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 11 },
        axisTick: { show: false },
      },
      yAxis: {
        type: "value",
        name: "分钟",
        nameTextStyle: { color: muted, fontSize: 11 },
        splitLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 11 },
      },
      series: [
        {
          name: "学习输入",
          type: "bar",
          stack: "total",
          barMaxWidth: 24,
          data: months.map((m: any) => m.learning_minutes),
          itemStyle: { color: accentHex },
        },
        {
          name: "娱乐日常",
          type: "bar",
          stack: "total",
          barMaxWidth: 24,
          data: months.map((m: any) => Number((m.entertainment_minutes + m.general_minutes).toFixed(1))),
          itemStyle: { color: entColor, borderRadius: [5, 5, 0, 0] },
        },
      ],
    };
  }, [annual, dark, accentHex]);

  const rhythmOption = useMemo<echarts.EChartsOption>(() => {
    const hours: number[] = annual?.hourly_counts || new Array(24).fill(0);
    const muted = dark ? "#94a3b8" : "#667085";
    const line = dark ? "rgba(255,255,255,0.07)" : "rgba(15,23,42,0.06)";
    return {
      grid: { left: 36, right: 14, top: 18, bottom: 28 },
      tooltip: {
        trigger: "axis",
        confine: true,
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [];
          if (!arr.length) return "";
          const h = String(arr[0].dataIndex).padStart(2, "0");
          return `<strong>${h}:00 – ${h}:59</strong><br/>累计观看 ${arr[0].value} 条`;
        },
      },
      xAxis: {
        type: "category",
        data: hours.map((_, h) => `${h}点`),
        axisLine: { lineStyle: { color: line } },
        axisLabel: { color: muted, fontSize: 11, interval: 1 },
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
          name: "观看频次",
          type: "line",
          smooth: true,
          symbol: "circle",
          symbolSize: 5,
          showSymbol: false,
          data: hours,
          lineStyle: { color: accentHex, width: 2.5 },
          areaStyle: { color: dark ? "rgba(88,166,255,0.16)" : "rgba(37,99,235,0.12)" },
        },
      ],
    };
  }, [annual, dark, accentHex]);

  const s = annual?.summary;
  const spiritList = annual?.spirit_food || [];
  const picklesList = annual?.electronic_pickles || [];
  const rewatchList = annual?.rewatched || [];
  const popularList = annual?.popular_crossover || [];
  const dataRange = annual?.data_range;

  return (
    <BuildContainer className="view-stage">
      <BuildItem className="section-header">
        <h1 className="section-title">
          {year} {PLATFORM_META[platform].brand}年报
        </h1>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <GlassTabs
            value={String(year)}
            onChange={(k) => setYear(Number(k))}
            ariaLabel="选择年份"
            items={yearChoices.map((y) => ({
              key: String(y),
              label: <span className="num">{y} 年</span>,
            }))}
          />
          <a href={`/api/annual/${year}/export-html?platform=${platform}&download=true`} className="btn btn-primary">
            <IconDownload size={14} /> 导出离线年报
          </a>
        </div>
      </BuildItem>

      {!s ? (
        <BuildItem className="card empty-state">正在汇总 {year} 年度报告...</BuildItem>
      ) : s.total_videos === 0 ? (
        <BuildItem className="card empty-state">
          <div style={{ fontWeight: 600, color: "var(--text)" }}>{year} 年暂无本地归档记录</div>
          <p>请先在状态板绑定账号并同步，或导入抖音 / 油管历史档案。</p>
        </BuildItem>
      ) : (
        <>
          {/* 醒目年度画像 Hero 卡（去除胶囊堆砌，改为清爽画像标签 + 水平数据条） */}
          <BuildItem>
            <section className="annual-hero">
              <div style={{ display: "grid", gap: 10 }}>
                <div className="num" style={{ fontSize: 12.5, color: "var(--accent)", fontWeight: 600, letterSpacing: "0.04em" }}>
                  {year} 年度报告
                </div>
                <div style={{ fontSize: 28, fontWeight: 700, letterSpacing: "-0.025em", lineHeight: 1.28 }}>
                  这一年，你与 {s.total_videos} 个瞬间相遇，共停留 {s.total_hours} 小时
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 2 }}>
                  {(s.persona_tags || []).map((t: string) => (
                    <span key={t} className="pill pill-lg pill-accent">
                      {t}
                    </span>
                  ))}
                </div>
              </div>

              <div className="annual-hero-stats">
                <span>活跃 {s.active_days} 天</span>
                <span className="meta-sep">·</span>
                <span>最长连续 {s.longest_streak} 天</span>
                <span className="meta-sep">·</span>
                <span>完播率 {s.completion_rate}%</span>
                {dataRange?.first_date && (
                  <>
                    <span className="meta-sep">·</span>
                    <span>
                      {dataRange.first_date} 至 {dataRange.last_date}
                    </span>
                  </>
                )}
              </div>

              {platform === "all" && (annual.platform_breakdown || []).length > 1 && (
                <div className="meta-dot-row">
                  {annual.platform_breakdown.map((p: any, idx: number) => (
                    <React.Fragment key={p.key}>
                      {idx > 0 && <span className="meta-sep">·</span>}
                      <span>
                        {p.label} {p.count} 条（{p.hours}h · {p.ratio}%）
                      </span>
                    </React.Fragment>
                  ))}
                </div>
              )}
            </section>
          </BuildItem>

          <BuildItem className="grid-4">
            <div className="card">
              <div className="kpi-label">年度总观看</div>
              <div className="kpi-value">{s.total_videos}</div>
              <div className="kpi-note num">
                总播放 {s.total_events} 次 · 重复回看 {s.rewatch_count} 部
              </div>
            </div>
            <div className="card">
              <div className="kpi-label">累计投入时长</div>
              <div className="kpi-value">{s.total_hours} 小时</div>
              <div className="kpi-note num">
                学习 {s.learning_hours}h · 解压 {s.entertainment_hours}h
              </div>
            </div>
            <div className="card">
              <div className="kpi-label">学习精力占比</div>
              <div className="kpi-value">{s.learning_ratio}%</div>
              <div className="kpi-note num">已掌握笔记 {s.knowledge_mastered} 条</div>
            </div>
            <div className="card">
              <div className="kpi-label">黄金观看时段</div>
              <div className="kpi-value">{String(s.peak_hour).padStart(2, "0")}:00</div>
              <div className="kpi-note num">
                深夜占比 {s.late_night_ratio}%（{s.late_night_hours}h）
              </div>
            </div>
          </BuildItem>

          {/* 年度灵魂 UP 主（带真实头像与空间跳转） */}
          <BuildItem className="card">
            <div className="card-head">
              <div className="card-title">年度灵魂创作者</div>
              <span style={{ fontSize: 12, color: "var(--muted)" }}>按累计停留时长排序</span>
            </div>
            <div className="grid-3">
              {(annual.soul_creators || []).slice(0, 9).map((c: any, idx: number) => {
                const spaceUrl =
                  c.platform === "bilibili" && c.author_mid > 0 ? `https://space.bilibili.com/${c.author_mid}` : undefined;
                return (
                  <a
                    key={c.author_name}
                    href={spaceUrl || "#"}
                    target={spaceUrl ? "_blank" : undefined}
                    rel="noreferrer"
                    className="creator-card"
                  >
                    <div className="creator-avatar">
                      {c.author_face ? (
                        <img src={coverSrc(c.author_face)} alt={c.author_name} loading="lazy" />
                      ) : (
                        (c.author_name || "U").slice(0, 1)
                      )}
                    </div>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <span className="num" style={{ fontSize: 12, color: "var(--accent)", fontWeight: 700 }}>
                          #{String(idx + 1).padStart(2, "0")}
                        </span>
                        <strong
                          style={{
                            fontSize: 14.5,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {c.author_name}
                        </strong>
                      </div>
                      <div className="bili-meta num" style={{ marginTop: 4 }}>
                        <span>{c.videos} 条</span>
                        <span>{c.minutes} 分钟</span>
                        {c.late_night_videos > 0 && <span>深夜 {c.late_night_videos} 次</span>}
                      </div>
                    </div>
                  </a>
                );
              })}
            </div>
          </BuildItem>

          <BuildItem className="grid-12">
            <div className="card span-7">
              <div className="card-head">
                <div className="card-title">月度兴趣漂移（1–12 月）</div>
              </div>
              <EChartBox option={driftOption} height={260} />
            </div>

            <div className="card span-5">
              <div className="card-head">
                <div className="card-title">全年 24 小时作息分布</div>
              </div>
              <EChartBox option={rhythmOption} height={260} />
            </div>
          </BuildItem>

          <BuildItem className="card">
            <div className="card-head">
              <div className="card-title">全年活跃热力图</div>
              <span className="pill num">{s.active_days} 个活跃日</span>
            </div>
            <YearHeatmap year={year} data={annual.daily_heatmap || []} dark={dark} accentHex={accentHex} />
          </BuildItem>

          {/* 精神食粮 vs 电子榨菜（大封面 + 观看时间 + 展开/折叠） */}
          <BuildItem className="grid-2">
            <div className="card">
              <div className="card-head">
                <div className="card-title">年度精神食粮（学习榜）</div>
                {spiritList.length > 6 && (
                  <button type="button" className="btn btn-sm" onClick={() => setExpandSpirit((v) => !v)}>
                    {expandSpirit ? "收起" : `展开全部 ${spiritList.length} 条`}
                  </button>
                )}
              </div>
              <div style={{ display: "grid", gap: 10 }}>
                {(expandSpirit ? spiritList : spiritList.slice(0, 6)).map((v: any, idx: number) => (
                  <a key={v.item_key} href={v.url} target="_blank" rel="noreferrer" className="rank-item">
                    <span className="mono" style={{ color: "var(--accent)", fontSize: 13, fontWeight: 700 }}>
                      {String(idx + 1).padStart(2, "0")}
                    </span>
                    <div className="bili-thumb" style={{ width: 132 }}>
                      <img src={coverSrc(v.cover, v.item_key)} alt={v.title} loading="lazy" />
                      <span className="bili-thumb-badge">{platformLabel(v.platform)}</span>
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div className="bili-title" style={{ fontSize: 14, WebkitLineClamp: 2 }}>
                        {v.title}
                      </div>
                      <div className="bili-meta" style={{ marginTop: 4 }}>
                        <span>{v.author_name}</span>
                        <span className="num">{v.estimated_min} 分钟</span>
                        <span className="num">{v.view_at ? formatDateTimeFull(v.view_at) : v.view_date}</span>
                      </div>
                    </div>
                    <IconExternal size={14} />
                  </a>
                ))}
                {spiritList.length === 0 && <p style={{ color: "var(--muted)" }}>本年度暂无学习类记录。</p>}
              </div>
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-title">年度电子榨菜（解压榜）</div>
                {picklesList.length > 6 && (
                  <button type="button" className="btn btn-sm" onClick={() => setExpandPickles((v) => !v)}>
                    {expandPickles ? "收起" : `展开全部 ${picklesList.length} 条`}
                  </button>
                )}
              </div>
              <div style={{ display: "grid", gap: 10 }}>
                {(expandPickles ? picklesList : picklesList.slice(0, 6)).map((v: any, idx: number) => (
                  <a key={v.item_key} href={v.url} target="_blank" rel="noreferrer" className="rank-item">
                    <span className="mono" style={{ color: "var(--warn)", fontSize: 13, fontWeight: 700 }}>
                      {String(idx + 1).padStart(2, "0")}
                    </span>
                    <div className="bili-thumb" style={{ width: 132 }}>
                      <img src={coverSrc(v.cover, v.item_key)} alt={v.title} loading="lazy" />
                      <span className="bili-thumb-badge">{platformLabel(v.platform)}</span>
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div className="bili-title" style={{ fontSize: 14, WebkitLineClamp: 2 }}>
                        {v.title}
                      </div>
                      <div className="bili-meta" style={{ marginTop: 4 }}>
                        <span>{v.author_name}</span>
                        <span className="num">{v.estimated_min} 分钟</span>
                        <span className="num">{v.view_at ? formatDateTimeFull(v.view_at) : v.view_date}</span>
                      </div>
                    </div>
                    <IconExternal size={14} />
                  </a>
                ))}
                {picklesList.length === 0 && <p style={{ color: "var(--muted)" }}>本年度暂无娱乐类记录。</p>}
              </div>
            </div>
          </BuildItem>

          {/* 多端分布 + 反复回看 + 热门爆款交叉 */}
          <BuildItem className="grid-12">
            <div className="card span-5" style={{ display: "grid", gap: 14, alignContent: "start" }}>
              <div className="card-head" style={{ marginBottom: 0 }}>
                <div className="card-title">多端设备分布</div>
              </div>
              {(annual.device_breakdown || []).map((d: any) => (
                <div key={d.key} style={{ display: "grid", gap: 6 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                    <span>{d.label}</span>
                    <span className="num" style={{ color: "var(--muted)" }}>
                      {d.count} 条 · {d.ratio}%
                    </span>
                  </div>
                  <div className="progress-track">
                    <div className="progress-fill" style={{ width: `${d.ratio}%` }} />
                  </div>
                </div>
              ))}
              {(annual.device_breakdown || []).length === 0 && <p style={{ color: "var(--muted)" }}>暂无设备记录。</p>}
            </div>

            <div className="card span-7">
              <div className="card-head">
                <div className="card-title">
                  <IconRepeat size={15} /> 反复回看榜
                </div>
                {rewatchList.length > 5 && (
                  <button type="button" className="btn btn-sm" onClick={() => setExpandRewatch((v) => !v)}>
                    {expandRewatch ? "收起" : `展开全部 ${rewatchList.length} 条`}
                  </button>
                )}
              </div>
              <div style={{ display: "grid", gap: 10 }}>
                {(expandRewatch ? rewatchList : rewatchList.slice(0, 5)).map((v: any, idx: number) => (
                  <a key={v.item_key} href={v.url} target="_blank" rel="noreferrer" className="rank-item">
                    <span className="mono" style={{ color: "var(--muted)", fontSize: 12 }}>
                      {String(idx + 1).padStart(2, "0")}
                    </span>
                    <div className="bili-thumb" style={{ width: 120 }}>
                      <img src={coverSrc(v.cover, v.item_key)} alt={v.title} loading="lazy" />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div className="bili-title" style={{ fontSize: 13.5, WebkitLineClamp: 1 }}>
                        {v.title}
                      </div>
                      <div className="bili-meta" style={{ marginTop: 4 }}>
                        <span>{v.author_name}</span>
                        <span className="num">{v.view_at ? formatDateTimeFull(v.view_at) : v.view_date}</span>
                      </div>
                    </div>
                    <span className="pill pill-accent num">看过 {v.watch_count} 次</span>
                  </a>
                ))}
                {rewatchList.length === 0 && <p style={{ color: "var(--muted)" }}>暂无重复回看记录（开启定时同步后会自动累计）。</p>}
              </div>
            </div>
          </BuildItem>

          {popularList.length > 0 && (
            <BuildItem className="card">
              <div className="card-head">
                <div className="card-title">你追过的热门爆款（与 B站热门榜交叉）</div>
                <span className="pill pill-accent num">命中 {popularList.length} 条</span>
              </div>
              <div className="grid-2">
                {popularList.map((v: any) => (
                  <a key={v.item_key} href={v.url} target="_blank" rel="noreferrer" className="rank-item">
                    <span className="pill pill-warn mono">热#{v.rank_pos}</span>
                    <div className="bili-thumb" style={{ width: 116 }}>
                      <img src={coverSrc(v.cover, v.item_key)} alt={v.title} loading="lazy" />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div className="bili-title" style={{ fontSize: 13.5, WebkitLineClamp: 1 }}>
                        {v.title}
                      </div>
                      <div className="bili-meta" style={{ marginTop: 4 }}>
                        <span>{v.author_name}</span>
                        {v.rcmd_reason && <span className="pill">{v.rcmd_reason}</span>}
                      </div>
                    </div>
                    <IconExternal size={13} />
                  </a>
                ))}
              </div>
            </BuildItem>
          )}
        </>
      )}
    </BuildContainer>
  );
};
