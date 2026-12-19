/** 降噪大封面视频卡片：单一无衬线元信息行（创作者 · 分区 · 时间 · 设备）与克制语义标签。 */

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
  mastered: { text: "已掌握", tone: "pill-ok" },
  review: { text: "需回看", tone: "pill-warn" },
  inbox: { text: "待整理", tone: "pill-accent" },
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
  const topicText = item.topic_label || item.tname || item.tag_name || "";

  const metaParts: string[] = [];
  if (topicText && topicText !== platformLabel(plat)) metaParts.push(topicText);
  if (item.view_at > 0) metaParts.push(formatDateTimeFull(item.view_at));
  if (dev) metaParts.push(dev);
  if (totalPages > 1) metaParts.push(`P${pageNum}/${totalPages}`);

  const inlineNotes: string[] = [];
  if (item.category_type === "learning") inlineNotes.push("学习");
  else if (item.category_type === "entertainment") inlineNotes.push("解压");
  if (item.is_fav) inlineNotes.push("已收藏");
  if (item.is_coin) inlineNotes.push("已投币");
  if (hasSummary) inlineNotes.push("已提炼");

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
          {watchCount > 1 ? ` · ×${watchCount}` : ""}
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

        <div className="meta-dot-row">
          <span style={{ color: "var(--text)", fontWeight: 500 }}>{item.author_name || "未知创作者"}</span>
          {metaParts.map((part, idx) => (
            <React.Fragment key={idx}>
              <span className="meta-sep">·</span>
              <span>{part}</span>
            </React.Fragment>
          ))}
        </div>

        <div className="bili-meta" style={{ gap: 8 }}>
          <span className={`pill ${st.tone}`}>{st.text}</span>
          {kbBadge && <span className={`pill ${kbBadge.tone}`}>{kbBadge.text}</span>}
          {watchCount > 1 && (
            <span className="pill pill-night">
              <IconRepeat size={11} /> 回看 ×{watchCount}
            </span>
          )}
          {inlineNotes.length > 0 && (
            <span style={{ fontSize: 12, color: "var(--muted)", display: "inline-flex", alignItems: "center", gap: 4 }}>
              {item.is_fav && <IconStar size={11} />}
              {inlineNotes.join(" · ")}
            </span>
          )}
        </div>

        {extraNote && <div style={{ fontSize: 12.5, color: "var(--muted)" }}>{extraNote}</div>}

        {item.knowledge_summary && (
          <div
            style={{
              fontSize: 12.5,
              color: "var(--text-secondary)",
              lineHeight: 1.55,
              padding: "8px 12px",
              borderRadius: 10,
              background: "var(--thumb-bg)",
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
            {busyTldr ? "提炼中" : hasSummary ? "重新提炼" : "提炼要点"}
          </button>
        )}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
          {onMarkStatus && (
            <>
              {item.knowledge_status !== "mastered" && (
                <button type="button" className="btn btn-sm btn-ok" onClick={() => onMarkStatus(item.item_key, "mastered")}>
                  <IconCheck size={12} /> 学会
                </button>
              )}
              {item.knowledge_status !== "review" && (
                <button type="button" className="btn btn-sm" onClick={() => onMarkStatus(item.item_key, "review")}>
                  回看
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
