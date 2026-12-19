/** 「笔记」视图：按状态/分区/关键词筛选、一键导出 NotebookLM/Obsidian 通用 Markdown 笔记与 AI 复盘联动。 */

import React, { useEffect, useState } from "react";
import { AnimatePresence } from "framer-motion";
import { api, coverSrc, formatDateTimeFull, KnowledgeItem, platformLabel, PlatformKey, sourceLevelLabel } from "../api";
import { GlassTabs } from "../components/GlassTabs";
import { IconChat, IconCheck, IconDownload, IconExternal, IconSearch, IconSpark } from "../components/Icons";
import { BuildContainer, BuildItem, ExpandCollapse, MotionStage } from "../components/Motion";
import { getCache, invalidateCache, setCache } from "../store/cache";

interface Props {
  platform: PlatformKey;
  onNotify: (msg: string) => void;
  onRefreshBootstrap: () => Promise<void>;
  onOpenAiChat: () => void;
}

const STATUS_LABELS: Record<string, { label: string; tone: string }> = {
  inbox: { label: "待整理", tone: "pill-accent" },
  review: { label: "需回看", tone: "pill-warn" },
  mastered: { label: "已掌握", tone: "pill-ok" },
  dismissed: { label: "已归档", tone: "" },
};

export const KnowledgeView: React.FC<Props> = ({ platform, onNotify, onRefreshBootstrap, onOpenAiChat }) => {
  const [filter, setFilter] = useState<string>("active");
  const [zone, setZone] = useState<string>("");
  const [q, setQ] = useState<string>("");
  const [viewMode, setViewMode] = useState<"videos" | "reflections">("videos");
  const initialHit = getCache<any>(`kb:${platform}:active::`);
  const [items, setItems] = useState<KnowledgeItem[]>(() => initialHit?.items || []);
  const [zones, setZones] = useState<string[]>(() => initialHit?.zones || []);
  const [counts, setCounts] = useState(() => initialHit?.counts || { inbox: 0, mastered: 0, review: 0, dismissed: 0 });
  const [reflections, setReflections] = useState<Array<{ id: string; category: string; title: string; content: string; created_at: string }>>(
    () => getCache("kb:reflections") || []
  );
  const [editingKey, setEditingKey] = useState<string>("");
  const [noteDraft, setNoteDraft] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string>("");

  const load = async (st = filter, z = zone, kw = q) => {
    const ck = `kb:${platform}:${st}:${z}:${kw}`;
    const cached = getCache<any>(ck);
    if (cached) {
      setItems(cached.items);
      setZones(cached.zones || []);
      setCounts(cached.counts);
    }
    try {
      const res = await api.listKnowledge(st, platform, z, kw);
      setCache(ck, res);
      setItems(res.items);
      setZones(res.zones || []);
      setCounts(res.counts);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  useEffect(() => {
    load(filter, zone, q);
  }, [filter, zone, platform]);

  useEffect(() => {
    if (viewMode === "reflections") {
      api
        .getAiReflections()
        .then((r) => {
          setCache("kb:reflections", r.items || []);
          setReflections(r.items || []);
        })
        .catch(() => {});
    }
  }, [viewMode]);

  const setStatus = async (itemKey: string, status: string) => {
    try {
      const res = await api.updateKnowledge(itemKey, { status }, platform);
      setCounts(res.counts);
      invalidateCache("kb:");
      invalidateCache("dust:");
      invalidateCache("daily:");
      onNotify(`已移入「${STATUS_LABELS[status]?.label || status}」`);
      await load(filter, zone, q);
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const saveNote = async (itemKey: string) => {
    try {
      await api.updateKnowledge(itemKey, { user_note: noteDraft }, platform);
      setEditingKey("");
      invalidateCache("kb:");
      invalidateCache("daily:");
      onNotify("笔记已保存");
      await load(filter, zone, q);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const runExtract = async (itemKey: string) => {
    setBusyKey(itemKey);
    try {
      const res = await api.tldrVideo(itemKey);
      invalidateCache("kb:");
      invalidateCache("dust:");
      invalidateCache("daily:");
      onNotify(`要点已更新（${sourceLevelLabel(res.content_level)}）`);
      await load(filter, zone, q);
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      setBusyKey("");
    }
  };

  return (
    <BuildContainer className="view-stage">
      <BuildItem className="section-header">
        <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
          <h1 className="section-title">学习笔记</h1>
          <GlassTabs
            value={viewMode}
            onChange={(k) => setViewMode(k as "videos" | "reflections")}
            ariaLabel="笔记视图切换"
            items={[
              { key: "videos", label: "视频笔记" },
              { key: "reflections", label: "AI 对话反思" },
            ]}
          />
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button type="button" className="btn btn-soft" onClick={onOpenAiChat}>
            <IconChat size={14} /> AI 对话
          </button>
          <a
            href={`/api/knowledge/export-md?status=${encodeURIComponent(filter)}&platform=${platform}&download=true`}
            className="btn"
            title="导出结构化 .md 文件，可直接拖入 Google NotebookLM 或 Obsidian"
          >
            <IconDownload size={14} /> 导出 Markdown
          </a>
          <button
            type="button"
            className="btn"
            onClick={async () => {
              const r = await api.openLocalPath("notes");
              if (r.ok) onNotify(`已打开本地笔记目录：${r.path}`);
            }}
          >
            打开笔记目录
          </button>
        </div>
      </BuildItem>

      <BuildItem className="sub-stage-wrap">
        <AnimatePresence mode="popLayout" initial={false}>
      {viewMode === "reflections" ? (
        <MotionStage key="kb-reflections">
          <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span style={{ fontSize: 13.5, color: "var(--muted)" }}>
              通过「AI 对话」整理或保存的复盘反思会自动按分类存储在本地 `data/ai_notes/` 目录。
            </span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={async () => {
                const r = await api.openLocalPath("ai_notes");
                if (r.ok) onNotify(`已打开 AI 笔记目录：${r.path}`);
              }}
            >
              打开 AI 笔记目录
            </button>
          </div>

          {reflections.length === 0 ? (
            <div className="card empty-state">
              <div style={{ fontWeight: 600, color: "var(--text)" }}>暂无 AI 对话反思记录</div>
              <p>打开「今日」右上角「AI 对话」，让助手帮你总结复盘即可自动沉淀在这里。</p>
            </div>
          ) : (
            reflections.map((rf) => (
              <div key={rf.id} className="card" style={{ display: "grid", gap: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className="pill pill-accent">{rf.category}</span>
                    <strong style={{ fontSize: 15 }}>{rf.title}</strong>
                  </div>
                  <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                    {rf.created_at}
                  </span>
                </div>
                <div style={{ fontSize: 13.5, lineHeight: 1.65, color: "var(--text-secondary)", whiteSpace: "pre-wrap" }}>
                  {rf.content}
                </div>
              </div>
            ))
          )}
        </MotionStage>
      ) : (
        <MotionStage key="kb-videos">
          {/* 状态切换 + 分区筛选 + 关键词搜索 */}
      <div className="card" style={{ display: "grid", gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <GlassTabs
            value={filter}
            onChange={setFilter}
            ariaLabel="笔记状态筛选"
            items={[
              { key: "active", label: "全部" },
              { key: "inbox", label: `待整理 (${counts.inbox})` },
              { key: "review", label: `需回看 (${counts.review})` },
              { key: "mastered", label: `已掌握 (${counts.mastered})` },
              { key: "dismissed", label: `已归档 (${counts.dismissed})` },
            ]}
          />

          <div style={{ display: "flex", gap: 8, flex: "1 1 260px", maxWidth: 420 }}>
            <input
              className="input"
              placeholder="搜索标题、笔记或标签"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && load(filter, zone, q)}
            />
            <button type="button" className="btn btn-primary" onClick={() => load(filter, zone, q)}>
              <IconSearch size={14} />
            </button>
          </div>
        </div>

        {zones.length > 0 && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 12, color: "var(--muted)" }}>按分类筛选：</span>
            <button
              type="button"
              className={`pill pill-clickable ${zone === "" ? "pill-accent" : ""}`}
              onClick={() => setZone("")}
            >
              全部分类
            </button>
            {zones.slice(0, 18).map((z) => (
              <button
                key={z}
                type="button"
                className={`pill pill-clickable ${zone === z ? "pill-accent" : ""}`}
                onClick={() => setZone(z)}
              >
                {z}
              </button>
            ))}
          </div>
        )}
      </div>

      {items.length === 0 ? (
        <div className="card empty-state">
          <div style={{ fontWeight: 600, color: "var(--text)" }}>当前筛选下暂无笔记卡片</div>
          <p>导出的 Markdown 文件可直接导入 Google NotebookLM 或 Obsidian 作为个人知识源。</p>
        </div>
      ) : (
        <div className="sub-stage" style={{ display: "grid", gap: 16 }}>
          {items.map((item) => {
            const st = STATUS_LABELS[item.status] || STATUS_LABELS.inbox;
            const isEditing = editingKey === item.item_key;
            return (
              <div key={item.item_key} className="card" style={{ display: "grid", gap: 14 }}>
                <div style={{ display: "grid", gridTemplateColumns: "184px minmax(0, 1fr) auto", gap: 16, alignItems: "start" }}>
                  <a href={item.url} target="_blank" rel="noreferrer" className="bili-thumb" style={{ width: 184 }}>
                    <img src={coverSrc(item.cover, item.item_key)} alt={item.title} loading="lazy" />
                    <span className="bili-thumb-badge">{platformLabel(item.platform)}</span>
                  </a>

                  <div style={{ display: "grid", gap: 7, minWidth: 0 }}>
                    <a href={item.url} target="_blank" rel="noreferrer" className="bili-title" style={{ fontSize: 16 }}>
                      {item.title}
                    </a>
                    <div className="meta-dot-row">
                      <span style={{ color: "var(--text)", fontWeight: 500 }}>{item.author_name || "未知创作者"}</span>
                      <span className="meta-sep">·</span>
                      <span>{item.topic_label || item.tname || item.tag_name || "综合内容"}</span>
                      <span className="meta-sep">·</span>
                      <span>{item.view_at ? formatDateTimeFull(item.view_at) : item.view_date}</span>
                    </div>
                    <div className="bili-meta" style={{ gap: 8 }}>
                      <span className={`pill ${st.tone}`}>{st.label}</span>
                      <span style={{ fontSize: 12, color: "var(--muted)" }}>
                        {sourceLevelLabel(item.source_level)}
                        {item.ai_summary ? " · 已提炼" : ""}
                        {item.watch_status === "suspected_reset" ? " · 进度为 0" : ""}
                      </span>
                    </div>
                  </div>

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6, justifyContent: "flex-end" }}>
                    <button
                      type="button"
                      className={`btn btn-sm ${item.ai_summary ? "" : "btn-soft"}`}
                      disabled={busyKey === item.item_key}
                      onClick={() => runExtract(item.item_key)}
                    >
                      <IconSpark size={12} /> {busyKey === item.item_key ? "提炼中" : item.ai_summary ? "重新提炼" : "提炼要点"}
                    </button>
                    {item.status !== "mastered" && (
                      <button type="button" className="btn btn-sm btn-ok" onClick={() => setStatus(item.item_key, "mastered")}>
                        <IconCheck size={12} /> 标为学会
                      </button>
                    )}
                    {item.status !== "review" && (
                      <button type="button" className="btn btn-sm" onClick={() => setStatus(item.item_key, "review")}>
                        需回看
                      </button>
                    )}
                    {item.status !== "dismissed" ? (
                      <button type="button" className="btn btn-sm" onClick={() => setStatus(item.item_key, "dismissed")}>
                        归档
                      </button>
                    ) : (
                      <button type="button" className="btn btn-sm" onClick={() => setStatus(item.item_key, "inbox")}>
                        恢复待整理
                      </button>
                    )}
                    <a href={item.url} target="_blank" rel="noreferrer" className="btn btn-sm">
                      <IconExternal size={12} />
                    </a>
                  </div>
                </div>

                {item.ai_summary && (
                  <div className="card-subtle" style={{ display: "grid", gap: 8 }}>
                    <div style={{ fontSize: 13.5 }}>{item.ai_summary}</div>
                    {item.takeaways && item.takeaways.length > 0 && (
                      <ul style={{ paddingLeft: 18, fontSize: 12.5, color: "var(--muted)", display: "grid", gap: 4 }}>
                        {item.takeaways.map((pt, idx) => (
                          <li key={idx}>{pt}</li>
                        ))}
                      </ul>
                    )}
                    {item.topic_tags && item.topic_tags.length > 0 && (
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                        {item.topic_tags.map((tag) => (
                          <span key={tag} className="pill">
                            {tag}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <ExpandCollapse open={isEditing}>
                  <div style={{ display: "grid", gap: 8 }}>
                    <textarea
                      className="textarea"
                      placeholder="写下你的理解、行动项或疑问..."
                      value={noteDraft}
                      onChange={(e) => setNoteDraft(e.target.value)}
                    />
                    <div style={{ display: "flex", gap: 8 }}>
                      <button type="button" className="btn btn-sm btn-primary" onClick={() => saveNote(item.item_key)}>
                        保存笔记
                      </button>
                      <button type="button" className="btn btn-sm" onClick={() => setEditingKey("")}>
                        取消
                      </button>
                    </div>
                  </div>
                </ExpandCollapse>
                {!isEditing && (
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
                    <span style={{ fontSize: 13, color: item.user_note ? "var(--text-secondary)" : "var(--muted)" }}>
                      {item.user_note ? `我的笔记：${item.user_note}` : "暂无个人笔记"}
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        setEditingKey(item.item_key);
                        setNoteDraft(item.user_note || "");
                      }}
                    >
                      {item.user_note ? "编辑笔记" : "写笔记"}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
        </MotionStage>
      )}
        </AnimatePresence>
      </BuildItem>
    </BuildContainer>
  );
};
