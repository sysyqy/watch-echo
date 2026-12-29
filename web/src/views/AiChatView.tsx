/** 独立「AI 对话」全屏视图：持久化会话列表、服务商头像、思考气泡、完整可换批推荐词与实时修改回执。 */

import React, { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { AiConversationSummary, AiMessageRecord, api, formatSyncMinute, PlatformKey, PLATFORM_META } from "../api";
import { IconPlus, IconRefresh, IconSpark, IconTrash, IconUndo, ProviderAvatar } from "../components/Icons";
import { MarkdownBlock } from "../components/MarkdownBlock";
import { BuildContainer, BuildItem, SPRING_BUILD } from "../components/Motion";

interface Props {
  platform: PlatformKey;
  aiReady: boolean;
  provider: string;
  userName: string;
  activeConversationId: string;
  onSelectConversation: (convId: string) => void;
  onNotify: (msg: string) => void;
  onDataChanged: () => Promise<void>;
  onGoAiSettings: () => void;
}

const PROMPT_POOL = [
  "帮我盘点一下今天的时间主要花在哪了，有没有无意识刷太多娱乐内容？",
  "把最近还没看完、没掌握的技术教程列成精简清单，方便安排复习",
  "结合我的观看历史和写下的个人笔记，总结这周最值得深挖的主题",
  "今天有哪些视频其实只是娱乐划过却被归为学习了？帮我调整分类",
  "分析一下最近 14 天我的学习输入时长和专注度变化趋势",
  "最近常看的创作者中，谁带给我的有效知识最多？",
  "把今天的观影与学习收获整理成一篇结构化反思，按分类保存进本地笔记",
  "查一下最近深夜 23 点之后看了哪些视频，给出早睡建议",
  "对比我在 B站、抖音、油管上的内容关注偏好有什么不同",
  "哪些收藏夹吃灰好久但还没学会？帮我挑出 3 个最值得优先看的",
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
    "这里是「回响」专属 AI 对话空间。我可以直接读取你本地精确的按日观看汇总、分平台明细和个人笔记，帮你盘点时间流向、批量修正分类与学习状态，并把反思自动归档到本地 JSON。",
  created_at: "",
};

export const AiChatView: React.FC<Props> = ({
  platform,
  aiReady,
  provider,
  userName,
  activeConversationId,
  onSelectConversation,
  onNotify,
  onDataChanged,
  onGoAiSettings,
}) => {
  const [conversations, setConversations] = useState<AiConversationSummary[]>([]);
  const [messages, setMessages] = useState<AiMessageRecord[]>([WELCOME_MSG]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [promptOffset, setPromptOffset] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const endRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = async () => {
    try {
      const res = await api.listAiConversations();
      setConversations(res.items || []);
    } catch {
      // 忽略
    }
  };

  useEffect(() => {
    loadConversations();
  }, []);

  useEffect(() => {
    if (!activeConversationId) {
      setMessages([WELCOME_MSG]);
      return;
    }
    api
      .getAiConversation(activeConversationId)
      .then((res) => {
        setMessages(res.messages && res.messages.length > 0 ? res.messages : [WELCOME_MSG]);
      })
      .catch(() => setMessages([WELCOME_MSG]));
  }, [activeConversationId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  const startNewChat = () => {
    onSelectConversation("");
    setMessages([WELCOME_MSG]);
  };

  const handleDeleteConv = async (e: React.MouseEvent, convId: string) => {
    e.stopPropagation();
    try {
      await api.deleteAiConversation(convId);
      if (convId === activeConversationId) {
        onSelectConversation("");
        setMessages([WELCOME_MSG]);
      }
      await loadConversations();
      onNotify("已删除该对话记录");
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const sendMessage = async (textToSend?: string) => {
    const msg = (textToSend ?? input).trim();
    if (!msg || sending) return;
    if (!aiReady) {
      onNotify("请先前往「AI 服务」配置并启用你的 API Key");
      return;
    }

    const history = messages
      .filter((m) => m.id !== "welcome")
      .map((m) => ({ role: m.role, content: m.content }));

    const userTurn: AiMessageRecord = {
      id: `u-${Date.now()}`,
      conversation_id: activeConversationId,
      role: "user",
      content: msg,
      created_at: "",
    };
    setMessages((prev) => [...prev, userTurn]);
    setInput("");
    setSending(true);

    try {
      const res = await api.chatReview(msg, history, platform, activeConversationId);
      if (res.conversation_id && res.conversation_id !== activeConversationId) {
        onSelectConversation(res.conversation_id);
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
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
      await loadConversations();
      if ((res.applied_changes?.length || 0) > 0 || (res.saved_reflections?.length || 0) > 0) {
        onNotify(
          `已更新 ${res.applied_changes?.length || 0} 条记录` +
            ((res.saved_reflections?.length || 0) > 0 ? `，并记录 ${res.saved_reflections?.length} 条反思` : "")
        );
        await onDataChanged();
      }
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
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

  const handleUndo = async (idx: number, batchId: string) => {
    try {
      const res = await api.undoChatReview(batchId);
      setMessages((prev) => prev.map((m, i) => (i === idx ? { ...m, undone: true } : m)));
      onNotify(res.message);
      await onDataChanged();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const visiblePrompts = Array.from({ length: 4 }, (_, i) => PROMPT_POOL[(promptOffset + i) % PROMPT_POOL.length]);

  return (
    <BuildContainer className="view-stage">
      <BuildItem className="section-header">
        <div className="section-title-group">
          <h1 className="section-title">AI 对话</h1>
          <span className="pill pill-accent">{PLATFORM_META[platform].label}范围</span>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn btn-sm" onClick={() => setSidebarOpen((v) => !v)}>
            {sidebarOpen ? "收起历史栏" : "展开历史栏"}
          </button>
          <button type="button" className="btn btn-sm" onClick={startNewChat}>
            <IconPlus size={14} /> 新建对话
          </button>
        </div>
      </BuildItem>

      <BuildItem className={`chat-layout ${sidebarOpen ? "" : "collapsed"}`}>
        {sidebarOpen && (
          <aside className="card chat-sidebar">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
              <span className="kpi-label">历史会话</span>
              <span className="mono" style={{ fontSize: 12, color: "var(--muted)" }}>
                {conversations.length}
              </span>
            </div>
            <div className="chat-conv-list">
              {conversations.length === 0 ? (
                <div style={{ fontSize: 12, color: "var(--muted)", padding: "12px 6px" }}>
                  发出第一条提问后，对话会自动保存在这里，刷新页面不丢失。
                </div>
              ) : (
                conversations.map((c) => {
                  const active = c.id === activeConversationId;
                  return (
                    <div
                      key={c.id}
                      role="button"
                      tabIndex={0}
                      className={`chat-conv-item ${active ? "active" : ""}`}
                      onClick={() => onSelectConversation(c.id)}
                      onKeyDown={(e) => e.key === "Enter" && onSelectConversation(c.id)}
                    >
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <div className="chat-conv-title">{c.title}</div>
                        <div className="num" style={{ fontSize: 12, color: "var(--muted)", marginTop: 2 }}>
                          {formatSyncMinute(c.updated_at)}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ height: 26, width: 26, padding: 0, borderColor: "transparent", background: "transparent" }}
                        onClick={(e) => handleDeleteConv(e, c.id)}
                        title="删除对话"
                      >
                        <IconTrash size={13} />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </aside>
        )}

        <section className="card chat-main">
          {!aiReady && (
            <div className="card-subtle" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              <div>
                <div style={{ fontSize: 14, fontWeight: 600 }}>尚未配置 AI 密钥</div>
                <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 2 }}>
                  支持 DeepSeek、硅基流动、G家/O家/C家及本地 Ollama，密钥仅加密保存在本地硬盘。
                </div>
              </div>
              <button type="button" className="btn btn-sm btn-soft" onClick={onGoAiSettings}>
                去配置 API Key
              </button>
            </div>
          )}

          <div className="chat-messages">
            {messages.map((turn, idx) => (
              <motion.div
                key={turn.id || idx}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={SPRING_BUILD}
                className={`chat-turn ${turn.role}`}
              >
                {turn.role === "assistant" ? (
                  <ProviderAvatar provider={provider} size={30} />
                ) : (
                  <span className="avatar-circle" style={{ width: 30, height: 30 }}>
                    {(userName || "我").slice(0, 1)}
                  </span>
                )}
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
                <ProviderAvatar provider={provider} size={30} />
                <div className="chat-bubble assistant">
                  <span className="typing-dots">
                    <IconSpark size={14} /> 正在检索历史汇总与笔记，思考中...
                  </span>
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          <div style={{ display: "grid", gap: 8, paddingTop: 10, borderTop: "1px solid var(--line)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: 12, color: "var(--muted)" }}>推荐提问（点击直接发送）</span>
              <button
                type="button"
                className="btn btn-sm"
                style={{ height: 26, fontSize: 12 }}
                onClick={() => setPromptOffset((o) => (o + 4) % PROMPT_POOL.length)}
              >
                <IconRefresh size={12} /> 换一批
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

            <div style={{ display: "flex", gap: 10, alignItems: "flex-end", marginTop: 4 }}>
              <textarea
                className="textarea"
                style={{ minHeight: 54, maxHeight: 140, resize: "none" }}
                placeholder="例如：帮我盘点今天看过的视频、标出还没学会的内容，或者结合我的笔记总结本周重点..."
                value={input}
                disabled={sending}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    sendMessage();
                  }
                }}
              />
              <button
                type="button"
                className="btn btn-primary"
                style={{ height: 54, padding: "0 22px", borderRadius: "var(--radius-md)" }}
                disabled={sending || !input.trim()}
                onClick={() => sendMessage()}
              >
                {sending ? "思考中..." : "发送"}
              </button>
            </div>
          </div>
        </section>
      </BuildItem>
    </BuildContainer>
  );
};
