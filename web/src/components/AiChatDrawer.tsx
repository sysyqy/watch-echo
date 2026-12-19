/** 快捷液态玻璃悬浮「AI 对话」抽屉：支持持久化会话、思考状态、服务商头像与一键跳全屏对话页。 */

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AiMessageRecord, api, PlatformKey } from "../api";
import { IconClose, IconExpand, IconRefresh, IconSpark, IconUndo, ProviderAvatar } from "./Icons";
import { EASE_APPLE, SPRING_BUILD, SPRING_SMOOTH } from "./Motion";
import { MarkdownBlock } from "./MarkdownBlock";

interface Props {
  open: boolean;
  platform: PlatformKey;
  aiReady: boolean;
  provider: string;
  activeConversationId: string;
  onConversationChange: (convId: string) => void;
  onExpandFullView: () => void;
  onClose: () => void;
  onNotify: (msg: string) => void;
  onDataChanged: () => Promise<void>;
  onGoAiSettings: () => void;
}

const PROMPT_POOL = [
  "帮我盘点一下今天的时间主要花在哪了，有没有刷太多娱乐内容？",
  "最近没看完或没学会的学习视频，帮我标成需回看并列个精简清单",
  "把今天的收获总结成一条学习复盘，按分类存进本地笔记",
  "对比一下我近两周学习输入和轻松解压的比例变化",
  "找出我最近经常看的几位创作者，分析我的兴趣偏好",
  "帮我把昨天那些只点开看几秒的视频检查一下有没有误判",
  "结合我之前写过的个人笔记，建议下一步最值得先看哪两条",
  "统计一下最近深夜（23点后）刷视频的频率和主要内容",
];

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

const WELCOME_MSG: AiMessageRecord = {
  id: "welcome",
  conversation_id: "",
  role: "assistant",
  content:
    "说说今天看了哪些视频吧——哪些其实没看完或没学会、哪些算纯娱乐需要调整，或者想直接按日期盘点与整理笔记，告诉我就能帮你同步改动。",
  created_at: "",
};

export const AiChatDrawer: React.FC<Props> = ({
  open,
  platform,
  aiReady,
  provider,
  activeConversationId,
  onConversationChange,
  onExpandFullView,
  onClose,
  onNotify,
  onDataChanged,
  onGoAiSettings,
}) => {
  const [turns, setTurns] = useState<AiMessageRecord[]>([WELCOME_MSG]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [promptOffset, setPromptOffset] = useState(0);

  useEffect(() => {
    if (!open) return;
    if (!activeConversationId) {
      setTurns([WELCOME_MSG]);
      return;
    }
    api
      .getAiConversation(activeConversationId)
      .then((res) => {
        setTurns(res.messages && res.messages.length > 0 ? res.messages : [WELCOME_MSG]);
      })
      .catch(() => setTurns([WELCOME_MSG]));
  }, [open, activeConversationId]);

  const sendMessage = async (textToSend?: string) => {
    const msg = (textToSend ?? input).trim();
    if (!msg || sending) return;
    if (!aiReady) {
      onNotify("请先前往「AI 服务」配置并启用你的 API Key");
      return;
    }

    const nextHistory = turns
      .filter((t) => t.id !== "welcome")
      .map((t) => ({ role: t.role, content: t.content }));
    const optimisticUser: AiMessageRecord = {
      id: `tmp-${Date.now()}`,
      conversation_id: activeConversationId,
      role: "user",
      content: msg,
      created_at: "",
    };
    setTurns((prev) => [...prev, optimisticUser]);
    setInput("");
    setSending(true);

    try {
      const res = await api.chatReview(msg, nextHistory, platform, activeConversationId);
      if (res.conversation_id && res.conversation_id !== activeConversationId) {
        onConversationChange(res.conversation_id);
      }
      setTurns((prev) => [
        ...prev,
        {
          id: `ast-${Date.now()}`,
          conversation_id: res.conversation_id,
          role: "assistant",
          content: res.reply,
          batch_id: res.batch_id,
          changes: res.applied_changes,
          reflections: res.saved_reflections,
          undone: false,
          model: res.model,
          tokens_used: res.tokens_used,
          created_at: "",
        },
      ]);
      if ((res.applied_changes?.length || 0) > 0 || (res.saved_reflections?.length || 0) > 0) {
        onNotify(
          `已更新 ${res.applied_changes?.length || 0} 条记录` +
            ((res.saved_reflections?.length || 0) > 0 ? `，并记录 ${res.saved_reflections?.length} 条反思` : "")
        );
        await onDataChanged();
      }
    } catch (err: any) {
      setTurns((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          conversation_id: activeConversationId,
          role: "assistant",
          content: `调用未完成：${err.message}`,
          created_at: "",
        },
      ]);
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

  const visiblePrompts = Array.from({ length: 3 }, (_, i) => PROMPT_POOL[(promptOffset + i) % PROMPT_POOL.length]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="chat-mask"
          className="drawer-mask"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2, ease: EASE_APPLE }}
          onClick={onClose}
        >
          <motion.aside
            key="chat-panel"
            className="drawer-panel"
            initial={{ x: 32, opacity: 0, scale: 0.985 }}
            animate={{ x: 0, opacity: 1, scale: 1 }}
            exit={{ x: 24, opacity: 0, scale: 0.985 }}
            transition={SPRING_SMOOTH}
            onClick={(e) => e.stopPropagation()}
            aria-label="AI 对话"
          >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ProviderAvatar provider={provider} size={26} />
            <h2 style={{ fontSize: 16.5, fontWeight: 700 }}>AI 对话</h2>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                onClose();
                onExpandFullView();
              }}
              title="在独立对话页中打开"
            >
              <IconExpand size={13} /> 完整页
            </button>
            <button type="button" className="btn btn-icon" onClick={onClose} aria-label="关闭对话">
              <IconClose size={16} />
            </button>
          </div>
        </div>

        {!aiReady && (
          <div className="card-subtle" style={{ display: "grid", gap: 10 }}>
            <div style={{ fontSize: 13.5, fontWeight: 600 }}>尚未配置 AI 密钥</div>
            <p style={{ fontSize: 12.5, color: "var(--muted)" }}>
              填入 DeepSeek、硅基流动、G家/O家/C家或本地 Ollama 后，即可直接对话修改分类、状态与笔记。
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
            <motion.div
              key={turn.id || idx}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={SPRING_BUILD}
              className={`chat-turn ${turn.role}`}
            >
              {turn.role === "assistant" && <ProviderAvatar provider={provider} size={26} />}
              <div className={`chat-bubble ${turn.role}`}>
                {turn.role === "assistant" ? <MarkdownBlock content={turn.content} /> : turn.content}
                {turn.changes && turn.changes.length > 0 && (
                  <div className="receipt-box">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong style={{ color: "var(--ok)" }}>
                        {turn.undone ? "已撤销本次修改" : `已本地更新 ${turn.changes.length} 条记录`}
                      </strong>
                      {turn.batch_id && !turn.undone && (
                        <button type="button" className="btn btn-sm" onClick={() => handleUndo(idx, turn.batch_id!)}>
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
                    <strong style={{ color: "var(--accent)" }}>已沉淀到本地反思笔记</strong>
                    {turn.reflections.map((rf, i) => (
                      <div key={i} style={{ color: "var(--muted)" }}>
                        [{rf.category}] {rf.title}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </motion.div>
          ))}
          {sending && (
            <div className="chat-turn assistant">
              <ProviderAvatar provider={provider} size={26} />
              <div className="chat-bubble assistant">
                <span className="typing-dots">
                  <IconSpark size={13} /> 正在分析观看数据并思考中...
                </span>
              </div>
            </div>
          )}
        </div>

        <div style={{ display: "grid", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 11.5, color: "var(--muted)" }}>快捷提问</span>
            <button
              type="button"
              className="btn btn-sm"
              style={{ height: 24, padding: "0 8px", fontSize: 11.5 }}
              onClick={() => setPromptOffset((o) => (o + 3) % PROMPT_POOL.length)}
            >
              <IconRefresh size={11} /> 换一批
            </button>
          </div>
          <div className="prompt-chip-list">
            {visiblePrompts.map((q) => (
              <button
                key={q}
                type="button"
                className="prompt-chip-btn"
                disabled={sending}
                onClick={() => sendMessage(q)}
              >
                {q}
              </button>
            ))}
          </div>
        </div>

        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input"
            placeholder="输入问题，或告诉我哪些视频要改分类、记笔记..."
            value={input}
            disabled={sending}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && sendMessage()}
          />
          <button type="button" className="btn btn-primary" disabled={sending || !input.trim()} onClick={() => sendMessage()}>
            {sending ? "思考中" : "发送"}
          </button>
        </div>
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
