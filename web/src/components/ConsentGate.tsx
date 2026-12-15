/** 首次启动隐私与使用确认：克制、真诚、去模板味。 */

import React, { useEffect, useState } from "react";
import { api } from "../api";
import { IconEcho, IconShield } from "./Icons";
import { MarkdownBlock } from "./MarkdownBlock";

interface Props {
  onAccepted: () => Promise<void>;
}

export const ConsentGate: React.FC<Props> = ({ onAccepted }) => {
  const [docs, setDocs] = useState<{ privacy: string; terms: string; disclaimer: string } | null>(null);
  const [activeDoc, setActiveDoc] = useState<"privacy" | "terms" | "disclaimer">("privacy");
  const [checked, setChecked] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .legalDocuments()
      .then((res) => setDocs(res.documents))
      .catch((err) => setError(err.message));
  }, []);

  const handleConfirm = async () => {
    if (!checked || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await api.acceptConsent();
      await onAccepted();
    } catch (err: any) {
      setError(err.message || "提交确认失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="consent-shell">
      <div className="consent-box">
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 16, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <div className="brand-mark" style={{ width: 42, height: 42, borderRadius: 13 }}>
              <IconEcho size={20} />
            </div>
            <div>
              <h1 style={{ fontSize: 23, fontWeight: 700, letterSpacing: "-0.025em" }}>回响</h1>
              <p style={{ fontSize: 13.5, color: "var(--muted)", marginTop: 2 }}>
                别让一整天在无意识的滑动里悄然流走，留一面镜子看清今天的时间去了哪里。
              </p>
            </div>
          </div>
          <span className="pill pill-ok">
            <IconShield size={13} /> 纯本地运行
          </span>
        </div>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            padding: "12px 14px",
            borderRadius: 14,
            background: "var(--surface-subtle)",
            border: "1px solid var(--line)",
            fontSize: 12.5,
            color: "var(--text-secondary)",
          }}
        >
          <span>• 记录与密钥仅存于你的本地硬盘</span>
          <span>• 直连官方接口与你自选的 AI 服务商</span>
          <span>• 随时可备份、导出 Markdown 或彻底清空</span>
        </div>

        <div style={{ display: "grid", gap: 12 }}>
          <div className="sub-tabs" role="tablist">
            <button
              type="button"
              className={`sub-tab ${activeDoc === "privacy" ? "active" : ""}`}
              onClick={() => setActiveDoc("privacy")}
            >
              隐私声明
            </button>
            <button
              type="button"
              className={`sub-tab ${activeDoc === "terms" ? "active" : ""}`}
              onClick={() => setActiveDoc("terms")}
            >
              使用协议
            </button>
            <button
              type="button"
              className={`sub-tab ${activeDoc === "disclaimer" ? "active" : ""}`}
              onClick={() => setActiveDoc("disclaimer")}
            >
              免责声明
            </button>
          </div>
          <div className="legal-scroll">
            {docs ? <MarkdownBlock content={docs[activeDoc]} /> : <p style={{ color: "var(--muted)" }}>正在加载条款内容...</p>}
          </div>
        </div>

        <label className="checkbox-row">
          <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
          <span>
            我已阅读并同意以上条款，了解本工具为开源个人项目且与各视频平台官方无关，仅用于整理与复盘本人账号记录。
          </span>
        </label>

        {error && <div className="pill pill-danger">{error}</div>}

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="button" className="btn btn-primary" disabled={!checked || submitting} onClick={handleConfirm}>
            {submitting ? "正在进入..." : "同意并进入回响"}
          </button>
        </div>
      </div>
    </div>
  );
};
