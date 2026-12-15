/** 圆角液态玻璃悬浮「AI 复盘对话」：口述没看完/没学会/改分类/记反思，AI 自动落盘本地 JSON 与笔记并支持一键撤销。 */

import React, { useState } from "react";
import { api, PlatformKey } from "../api";
import { IconClose, IconSpark, IconUndo } from "./Icons";
import { MarkdownBlock } from "./MarkdownBlock";

interface Props {
  open: boolean;
  platform: PlatformKey;
  aiReady: boolean;
  onClose: () => void;
  onNotify: (msg: string) => void;
  onDataChanged: () => Promise<void>;
  onGoAiSettings: () => void;
}

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  batchId?: string;
  changes?: Array<{
    item_key: string;
    title: string;
    status: string;
    category_type?: string;
    watch_status?: string;
    user_note: string;
    reason: string;
  }>;
  reflections?: Array<{ category: string; title: string; content: string }>;
  undone?: boolean;
}

const STATUS_ZH: Record<string, string> = {
  mastered: "已掌握",
  review: "需回看",
  inbox: "待整理",
  dismissed: "已归档",
};

const CAT_ZH: Record<string, string> = {
  learning: "学习输入",
  entertainment: "轻松解压",
  general: "综合日常",
};

export const AiChatDrawer: React.FC<Props> = ({
  open,
  platform,
  aiReady,
  onClose,
  onNotify,
  onDataChanged,
  onGoAiSettings,
}) => {
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      role: "assistant",
      content:
        "说说今天看了哪些视频吧——哪些其实没看完或没学会、哪些算纯娱乐需要纠偏，或者想让我把今天的复盘按分类存进本地笔记，直接告诉我就能帮你改好（随时可撤销）。",
    },
  ]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  if (!open) return null;

  const sendMessage = async (textToSend?: string) => {
    const msg = (textToSend ?? input).trim();
    if (!msg || sending) return;
    if (!aiReady) {
      onNotify("请先前往「AI 与余额」配置并启用你的 API Key");
      return;
    }

    const nextHistory = turns.map((t) => ({ role: t.role, content: t.content }));
    setTurns((prev) => [...prev, { role: "user", content: msg }]);
    setInput("");
    setSending(true);

    try {
      const res = await api.chatReview(msg, nextHistory, platform);
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.reply,
          batchId: res.batch_id,
          changes: res.applied_changes,
          reflections: res.saved_reflections,
          undone: false,
        },
      ]);
      if ((res.applied_changes?.length || 0) > 0 || (res.saved_reflections?.length || 0) > 0) {
        onNotify(
          `已更新 ${res.applied_changes?.length || 0} 条视频记录` +
            ((res.saved_reflections?.length || 0) > 0 ? `，并沉淀 ${res.saved_reflections?.length} 条分类反思` : "")
        );
        await onDataChanged();
      }
    } catch (err: any) {
      setTurns((prev) => [...prev, { role: "assistant", content: `调用未完成：${err.message}` }]);
    } finally {
      setSending(false);
    }
  };

  const handleUndo = async (turnIdx: number, batchId: string) => {
    try {
      const res = await api.undoChatReview(batchId);
      setTurns((prev) => prev.map((t, i) => (i === turnIdx ? { ...t, undone: true } : t)));
      onNotify(res.message);
      await onDataChanged();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const quickPrompts = [
    "帮我盘点一下今天的时间主要花在哪了，有没有无意识刷太多娱乐？",
    "最近没看完或没学会的学习视频，帮我标成需回看并列个精简清单",
    "把今天的收获总结成一条学习复盘，按分类存进本地笔记",
  ];

  return (
    <div className="drawer-mask" onClick={onClose}>
      <aside className="drawer-panel" onClick={(e) => e.stopPropagation()} aria-label="AI 复盘对话">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <IconSpark size={16} />
            <h2 style={{ fontSize: 17, fontWeight: 700 }}>AI 复盘与修改</h2>
          </div>
          <button type="button" className="btn btn-icon" onClick={onClose} aria-label="关闭对话">
            <IconClose size={16} />
          </button>
        </div>

        {!aiReady && (
          <div className="card-subtle" style={{ display: "grid", gap: 10 }}>
            <div style={{ fontSize: 13.5, fontWeight: 600 }}>尚未配置 AI 密钥</div>
            <p style={{ fontSize: 12.5, color: "var(--muted)" }}>
              填入 DeepSeek、硅基流动、G家/O家/C家或本地 Ollama 后，即可直接对话修改分类、状态与本地分类笔记。
            </p>
            <div>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => {
                  onClose();
                  onGoAiSettings();
                }}
              >
                去配置 API Key
              </button>
            </div>
          </div>
        )}

        <div className="chat-messages">
          {turns.map((turn, idx) => (
            <div key={idx} className={`chat-bubble ${turn.role}`}>
              {turn.role === "assistant" ? <MarkdownBlock content={turn.content} /> : turn.content}
              {turn.changes && turn.changes.length > 0 && (
                <div className="receipt-box">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong style={{ color: "var(--ok)" }}>
                      {turn.undone ? "已撤销本次修改" : `已本地更新 ${turn.changes.length} 条记录`}
                    </strong>
                    {turn.batchId && !turn.undone && (
                      <button type="button" className="btn btn-sm" onClick={() => handleUndo(idx, turn.batchId!)}>
                        <IconUndo size={12} /> 撤销
                      </button>
                    )}
                  </div>
                  {turn.changes.map((c) => (
                    <div key={c.item_key} style={{ display: "grid", gap: 2 }}>
                      <div style={{ fontWeight: 500 }}>{c.title}</div>
                      <div style={{ color: "var(--muted)" }}>
                        {c.status ? `状态：${STATUS_ZH[c.status] || c.status}` : ""}
                        {c.category_type ? ` · 分类：${CAT_ZH[c.category_type] || c.category_type}` : ""}
                        {c.user_note ? ` · 笔记：${c.user_note}` : ""}
                      </div>
                    </div>
                  ))}
                </div>
              )}
              {turn.reflections && turn.reflections.length > 0 && (
                <div className="receipt-box">
                  <strong style={{ color: "var(--accent)" }}>已分类落盘本地 JSON（data/ai_notes/）</strong>
                  {turn.reflections.map((rf, i) => (
                    <div key={i} style={{ color: "var(--muted)" }}>
                      [{rf.category}] {rf.title}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {quickPrompts.map((q) => (
            <button key={q} type="button" className="btn btn-sm" disabled={sending} onClick={() => sendMessage(q)}>
              {q.length > 20 ? q.slice(0, 20) + "…" : q}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input"
            placeholder="告诉我哪些没看完、想改分类或记下今天的反思..."
            value={input}
            disabled={sending}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && sendMessage()}
          />
          <button type="button" className="btn btn-primary" disabled={sending || !input.trim()} onClick={() => sendMessage()}>
            {sending ? "处理中" : "发送"}
          </button>
        </div>
      </aside>
    </div>
  );
};
