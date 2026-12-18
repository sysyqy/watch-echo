/** 升级版大封面视频卡片：完整日期时分、平台标识、清晰区分「当前状态标签」与「操作按钮」，杜绝误认。 */

import React from "react";
import {
  coverSrc,
  deviceLabel,
  formatDateTimeFull,
  formatDuration,
  HistoryItem,
  platformLabel,
  progressPercent,
  statusLabel,
} from "../api";
import { IconCheck, IconExternal, IconRepeat, IconSpark, IconStar } from "./Icons";

interface Props {
  item: HistoryItem;
  busyTldr?: boolean;
  onTldr?: (itemKey: string) => void;
  onMarkStatus?: (itemKey: string, status: "mastered" | "review" | "dismissed") => void;
  extraNote?: string;
}

const KB_BADGE: Record<string, { text: string; tone: string }> = {
  mastered: { text: "笔记：已掌握", tone: "pill-ok" },
  review: { text: "笔记：需回看", tone: "pill-warn" },
  inbox: { text: "笔记：待整理", tone: "pill-accent" },
};

export const VideoCard: React.FC<Props> = ({ item, busyTldr, onTldr, onMarkStatus, extraNote }) => {
  const st = statusLabel(item.watch_status, item.duration, item.progress);
  const pct = progressPercent(item.watch_status, item.duration, item.progress);
  const dev = deviceLabel(item.device_type);
  const watchCount = Number(item.watch_count || 1);
  const totalPages = Number(item.total_pages || 1);
  const pageNum = Number(item.page_num || 1);
  const thumb = coverSrc(item.cover, item.item_key);
  const kbBadge = item.knowledge_status ? KB_BADGE[item.knowledge_status] : null;
  const plat = item.platform || "bilibili";
  const hasSummary = Boolean(item.knowledge_summary);
  const topicText = item.topic_label || item.tname || item.tag_name || "综合内容";

  return (
    <div className="bili-card">
      <a href={item.url} target="_blank" rel="noreferrer" className="bili-thumb">
        <img
          src={thumb}
          alt={item.title}
          loading="lazy"
          onError={(e) => {
            const img = e.currentTarget;
            if (!img.dataset.fallback) {
              img.dataset.fallback = "1";
              img.src = `/api/demo/cover/${encodeURIComponent(item.item_key)}.svg`;
            }
          }}
        />
        <span className="bili-thumb-badge">
          {platformLabel(plat)}
          {watchCount > 1 ? ` · 看过 ${watchCount} 次` : ""}
        </span>
        {item.duration > 0 && <span className="bili-thumb-dur">{formatDuration(item.duration)}</span>}
        {pct > 0 && (
          <div className="bili-thumb-progress">
            <div className="bili-thumb-progress-fill" style={{ width: `${pct}%` }} />
          </div>
        )}
      </a>

      <div className="bili-body">
        <a href={item.url} target="_blank" rel="noreferrer" className="bili-title">
          {item.title}
        </a>

        <div className="bili-meta">
          <span style={{ color: "var(--text)", fontWeight: 600 }}>{item.author_name || "未知创作者"}</span>
          <span>{topicText}</span>
          {item.view_at > 0 && <span className="mono">{formatDateTimeFull(item.view_at)} 观看</span>}
          {dev && <span className="pill">{dev}</span>}
          {totalPages > 1 && (
            <span className="pill mono">
              P{pageNum}/{totalPages}
            </span>
          )}
        </div>

        <div className="bili-meta">
          <span className={`pill ${st.tone}`}>{st.text}</span>
          {item.category_type === "learning" && <span className="pill pill-accent">学习输入</span>}
          {item.category_type === "entertainment" && <span className="pill">轻松解压</span>}
          {kbBadge && <span className={`pill ${kbBadge.tone}`}>{kbBadge.text}</span>}
          {hasSummary && <span className="pill">已提炼</span>}
          {watchCount > 1 && (
            <span className="pill pill-night num">
              <IconRepeat size={12} /> 二刷 ×{watchCount}
            </span>
          )}
          {Boolean(item.is_fav) && (
            <span className="pill">
              <IconStar size={11} /> 已收藏
            </span>
          )}
          {Boolean(item.is_coin) && <span className="pill">已投币</span>}
        </div>

        {extraNote && <div style={{ fontSize: 12.5, color: "var(--muted)" }}>{extraNote}</div>}

        {item.knowledge_summary && (
          <div
            style={{
              fontSize: 12.5,
              color: "var(--text-secondary)",
              lineHeight: 1.55,
              padding: "8px 10px",
              borderRadius: 10,
              background: "var(--surface)",
              border: "1px solid var(--line)",
            }}
          >
            {item.knowledge_summary}
          </div>
        )}
        {item.user_note && <div style={{ fontSize: 12.5, color: "var(--accent)" }}>笔记：{item.user_note}</div>}
      </div>

      <div className="bili-actions">
        {onTldr && (
          <button
            type="button"
            className={`btn btn-sm ${hasSummary ? "" : "btn-soft"}`}
            disabled={busyTldr}
            onClick={() => onTldr(item.item_key)}
          >
            <IconSpark size={13} />
            {busyTldr ? "提炼中..." : hasSummary ? "重新提炼" : "提炼要点"}
          </button>
        )}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
          {onMarkStatus && (
            <>
              {item.knowledge_status !== "mastered" && (
                <button type="button" className="btn btn-sm btn-ok" onClick={() => onMarkStatus(item.item_key, "mastered")}>
                  <IconCheck size={12} /> 标为学会
                </button>
              )}
              {item.knowledge_status !== "review" && (
                <button type="button" className="btn btn-sm" onClick={() => onMarkStatus(item.item_key, "review")}>
                  加入回看
                </button>
              )}
            </>
          )}
          <a href={item.url} target="_blank" rel="noreferrer" className="btn btn-sm" title="前往原视频">
            <IconExternal size={12} />
          </a>
        </div>
      </div>
    </div>
  );
};
