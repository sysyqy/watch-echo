/** 悬浮状态面板：直连账号扫码、多平台智能同步、AI 余额与本地备份。 */

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api, coverSrc, formatSyncMinute, PlatformKey, PLATFORM_META } from "../api";
import type { SettingsSubTab } from "../views/SettingsView";
import { IconClose, IconDownload, IconExternal, IconRefresh, IconSliders, IconWallet } from "./Icons";
import { EASE_APPLE, ExpandCollapse, SPRING_SMOOTH } from "./Motion";
import { getCache, setCache } from "../store/cache";

interface Props {
  open: boolean;
  platform: PlatformKey;
  onClose: () => void;
  onNotify: (msg: string) => void;
  onGoSettings: (subTab?: SettingsSubTab) => void;
  onRefreshBootstrap: () => Promise<void>;
}

export const StatusDrawer: React.FC<Props> = ({
  open,
  platform,
  onClose,
  onNotify,
  onGoSettings,
  onRefreshBootstrap,
}) => {
  const [panel, setPanel] = useState<any | null>(() => getCache<any>(`panel:${platform}`));
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [syncProgressMsg, setSyncProgressMsg] = useState("");
  const [qr, setQr] = useState<{ qrcode_key: string; qr_data_uri: string } | null>(null);
  const [qrMsg, setQrMsg] = useState("");
  const pollRef = useRef<number | null>(null);
  const syncPollRef = useRef<number | null>(null);

  const stopPolling = () => {
    if (pollRef.current) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
    if (syncPollRef.current) {
      window.clearInterval(syncPollRef.current);
      syncPollRef.current = null;
    }
  };

  const loadPanel = async (withBalance = true) => {
    const cached = getCache<any>(`panel:${platform}`);
    if (cached) setPanel(cached);
    setLoading(true);
    try {
      const res = await api.statusPanel(withBalance, platform);
      setCache(`panel:${platform}`, res);
      setPanel(res);
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      loadPanel(true);
    } else {
      stopPolling();
      setQr(null);
      setQrMsg("");
    }
    return () => stopPolling();
  }, [open, platform]);

  const runBiliAsyncSync = async (fullBackfill: boolean) => {
    setSyncing(true);
    setSyncProgressMsg(fullBackfill ? "正在启动 B站全量拉取..." : "正在启动 B站增量同步...");
    try {
      await api.runSyncAsync(fullBackfill);
      if (syncPollRef.current) window.clearInterval(syncPollRef.current);
      syncPollRef.current = window.setInterval(async () => {
        try {
          const st = await api.getSyncStatus();
          setSyncProgressMsg(st.message || `已拉取 ${st.pages_fetched} 页（${st.items_fetched} 条）`);
          if (!st.running) {
            if (syncPollRef.current) {
              window.clearInterval(syncPollRef.current);
              syncPollRef.current = null;
            }
            setSyncing(false);
            setSyncProgressMsg("");
            if (st.error) {
              onNotify(st.error);
            } else {
              onNotify(st.message || "同步完成");
              await onRefreshBootstrap();
              await loadPanel(true);
            }
          }
        } catch {
          if (syncPollRef.current) {
            window.clearInterval(syncPollRef.current);
            syncPollRef.current = null;
          }
          setSyncing(false);
        }
      }, 1000);
    } catch (err: any) {
      setSyncing(false);
      setSyncProgressMsg("");
      onNotify(err.message);
    }
  };

  const startInlineQr = async () => {
    stopPolling();
    setQrMsg("正在生成 B站登录二维码...");
    try {
      const res = await api.generateQr();
      setQr({ qrcode_key: res.qrcode_key, qr_data_uri: res.qr_data_uri });
      setQrMsg("请用手机哔哩哔哩 App 扫码确认");
      pollRef.current = window.setInterval(async () => {
        try {
          const p = await api.pollQr(res.qrcode_key);
          setQrMsg(p.message);
          if (p.status === "confirmed") {
            if (pollRef.current) {
              window.clearInterval(pollRef.current);
              pollRef.current = null;
            }
            setQr(null);
            setQrMsg("");
            onNotify("登录成功，正在自动同步历史记录与收藏夹...");
            await onRefreshBootstrap();
            await runBiliAsyncSync(true);
          } else if (p.status === "expired" || p.status === "error") {
            if (pollRef.current) {
              window.clearInterval(pollRef.current);
              pollRef.current = null;
            }
          }
        } catch (err: any) {
          stopPolling();
          setQrMsg(err.message);
        }
      }, 2400);
    } catch (err: any) {
      setQrMsg(err.message);
    }
  };

  const handleSmartSync = async () => {
    if (platform === "douyin" || platform === "youtube") {
      setSyncing(true);
      try {
        const res = await api.startPlatformSession(platform, platform === "douyin" ? "qr" : "window");
        onNotify(res.message);
        onClose();
        onGoSettings("account");
      } catch (err: any) {
        onNotify(err.message);
      } finally {
        setSyncing(false);
      }
      return;
    }

    if (!auth?.logged_in) {
      onNotify("请先扫码登录 B站，或前往账号设置同步抖音/油管");
      return;
    }
    await runBiliAsyncSync(false);
  };

  const auth = panel?.auth;
  const overview = panel?.overview;
  const balance = panel?.balance;
  const tokens = panel?.tokens;
  const budget = Math.max(1, Number(tokens?.daily_budget || 50000));
  const usedPct = Math.min(100, Math.round((Number(tokens?.today || 0) / budget) * 100));
  const activePreset = (panel?.ai?.presets || []).find((p: any) => p.id === panel?.ai?.provider);
  const devCounts: Record<string, number> = overview?.device_counts || {};
  const devLabels: Record<string, string> = { web: "电脑网页", mobile: "手机", pad: "平板", tv: "电视" };
  const lastSyncTime = formatSyncMinute(panel?.last_sync?.finished_at || panel?.last_sync?.started_at);

  const syncBtnLabel =
    platform === "douyin"
      ? "同步抖音记录"
      : platform === "youtube"
        ? "同步油管记录"
        : "同步最新记录";

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="status-mask"
          className="drawer-mask"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2, ease: EASE_APPLE }}
          onClick={onClose}
        >
          <motion.aside
            key="status-panel"
            className="drawer-panel"
            initial={{ x: 32, opacity: 0, scale: 0.985 }}
            animate={{ x: 0, opacity: 1, scale: 1 }}
            exit={{ x: 24, opacity: 0, scale: 0.985 }}
            transition={SPRING_SMOOTH}
            onClick={(e) => e.stopPropagation()}
            aria-label="状态面板"
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div>
                <h2 style={{ fontSize: 18, fontWeight: 600, letterSpacing: "-0.02em" }}>
                  {PLATFORM_META[platform].brand}状态
                </h2>
                {lastSyncTime && (
                  <div className="sync-hint" style={{ marginTop: 2 }}>
                    <span className="sync-hint-dot" />
                    <span>同步于 {lastSyncTime}</span>
                  </div>
                )}
              </div>
              <button type="button" className="btn btn-icon" onClick={onClose} aria-label="关闭">
                <IconClose size={16} />
              </button>
            </div>

        {/* 账号状态 */}
        <div className="card-subtle" style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div className="avatar-circle" style={{ width: 44, height: 44, fontSize: 16 }}>
              {auth?.profile?.face ? (
                <img src={coverSrc(auth.profile.face)} alt={auth.profile.uname || "头像"} />
              ) : (
                (auth?.profile?.uname || "账").slice(0, 1)
              )}
            </div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontWeight: 600, fontSize: 15 }}>
                {auth?.logged_in ? auth.profile?.uname || "已绑定 B站账号" : "扫码绑定 B站账号"}
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)" }}>
                {auth?.logged_in
                  ? `UID ${auth.profile?.mid || "-"}`
                  : "扫码一次自动保活并拉取历史，也可以在设置同步抖音与油管"}
              </div>
            </div>
          </div>

          <ExpandCollapse open={Boolean(qr)}>
            <div style={{ display: "grid", justifyItems: "center", gap: 8, paddingTop: 4 }}>
              <div className="qr-frame" style={{ width: 164, height: 164 }}>
                {qr && <img src={qr.qr_data_uri} alt="扫码登录" />}
              </div>
              <div style={{ fontSize: 12.5, color: "var(--accent)" }}>{qrMsg}</div>
            </div>
          </ExpandCollapse>
          {!qr && qrMsg && <div style={{ fontSize: 12, color: "var(--muted)" }}>{qrMsg}</div>}

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {!auth?.logged_in ? (
              <button type="button" className="btn btn-sm btn-primary" onClick={startInlineQr}>
                扫码登录 B站
              </button>
            ) : (
              <>
                {!auth.has_refresh_token && <span className="pill pill-warn">建议重扫启用续期</span>}
                {auth.profile?.vip_label && <span className="pill pill-accent">{auth.profile.vip_label}</span>}
              </>
            )}
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                onClose();
                onGoSettings("account");
              }}
            >
              管理三平台同步
            </button>
          </div>
        </div>

        {/* AI 密钥余额与快捷跳转配置/充值 */}
        <div className="card-subtle" style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span style={{ fontWeight: 600, fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6 }}>
              <IconWallet size={15} /> {activePreset?.short_name || "AI"} 用量
            </span>
            <div style={{ display: "flex", gap: 6 }}>
              {activePreset?.billing_url && (
                <a href={activePreset.billing_url} target="_blank" rel="noreferrer" className="btn btn-sm btn-soft">
                  充值 <IconExternal size={11} />
                </a>
              )}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  onClose();
                  onGoSettings("ai");
                }}
              >
                配置 AI
              </button>
              <button type="button" className="btn btn-sm" disabled={loading} onClick={() => loadPanel(true)}>
                <IconRefresh size={12} />
              </button>
            </div>
          </div>

          {balance?.supported && balance.balance_infos?.length > 0 ? (
            <div style={{ display: "grid", gap: 8 }}>
              {balance.balance_infos.map((b: any) => (
                <div
                  key={b.currency}
                  style={{
                    display: "flex",
                    alignItems: "baseline",
                    justifyContent: "space-between",
                    padding: "10px 12px",
                    borderRadius: 12,
                    background: "var(--surface)",
                    border: "1px solid var(--line)",
                  }}
                >
                  <div>
                    <div style={{ fontSize: 11, color: "var(--muted)" }}>可用余额（{b.currency}）</div>
                    <div className="num" style={{ fontSize: 22, fontWeight: 700 }}>
                      {b.currency === "CNY" ? `¥${b.total_balance}` : `${b.total_balance} ${b.currency}`}
                    </div>
                  </div>
                  <div className="num" style={{ fontSize: 11, color: "var(--muted)", textAlign: "right" }}>
                    <div>充值 {b.topped_up_balance}</div>
                    <div>赠送 {b.granted_balance}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: "var(--muted)" }}>{balance?.message || "正在读取余额..."}</div>
          )}

          <div style={{ display: "grid", gap: 6 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
              <span style={{ color: "var(--muted)" }}>今日 Token 用量</span>
              <span className="num">
                {tokens?.today ?? 0} / {tokens?.daily_budget ?? 50000}
              </span>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${usedPct}%` }} />
            </div>
            <div style={{ fontSize: 11, color: "var(--muted)" }} className="num">
              累计 {tokens?.total ?? 0} tokens · {panel?.ai?.model || "未配置"}
            </div>
          </div>
        </div>

        {/* 核心数据总览 */}
        {overview && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 10 }}>
            <div className="card-subtle">
              <div className="kpi-label">本地已归档</div>
              <div className="num" style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>
                {overview.total_items}
              </div>
              <div className="kpi-note num">共约 {overview.total_hours} 小时</div>
            </div>
            <div className="card-subtle">
              <div className="kpi-label">反复回看</div>
              <div className="num" style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>
                {overview.rewatch_items}
              </div>
              <div className="kpi-note num">累计观看 {overview.total_events} 次</div>
            </div>
            <div className="card-subtle">
              <div className="kpi-label">已掌握笔记</div>
              <div className="num" style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>
                {overview.knowledge_counts.mastered}
              </div>
              <div className="kpi-note num">
                待整理 {overview.knowledge_counts.inbox} · 需回看 {overview.knowledge_counts.review}
              </div>
            </div>
            <div className="card-subtle">
              <div className="kpi-label">稍后再看 / 收藏</div>
              <div className="num" style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>
                {overview.toview_count}
              </div>
              <div className="kpi-note num">收藏夹共 {overview.fav_total} 条</div>
            </div>
          </div>
        )}

        {Object.keys(devCounts).length > 0 && (
          <div className="card-subtle" style={{ display: "grid", gap: 8 }}>
            <div className="kpi-label">观看终端分布</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {Object.entries(devCounts)
                .filter(([k]) => k !== "unknown")
                .map(([k, v]) => (
                  <span key={k} className="pill num">
                    {devLabels[k] || k} {v}
                  </span>
                ))}
            </div>
          </div>
        )}

        {/* 底部操作区 */}
        <div style={{ display: "grid", gap: 8, marginTop: "auto" }}>
          {syncProgressMsg && (
            <div style={{ fontSize: 12, color: "var(--accent)", textAlign: "center" }}>
              {syncProgressMsg}
            </div>
          )}
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              style={{ flex: 1 }}
              disabled={syncing || (platform === "bilibili" && !auth?.logged_in)}
              onClick={handleSmartSync}
            >
              <IconRefresh size={14} /> {syncing ? "正在同步..." : syncBtnLabel}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                onClose();
                onGoSettings("account");
              }}
            >
              <IconSliders size={14} /> 设置
            </button>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn"
              style={{ flex: 1 }}
              onClick={async () => {
                try {
                  const r = await api.runBackup();
                  onNotify(r.message);
                } catch (err: any) {
                  onNotify(err.message);
                }
              }}
            >
              <IconDownload size={14} /> 备份到本地
            </button>
            {auth?.logged_in && (
              <button
                type="button"
                className="btn btn-danger"
                onClick={async () => {
                  const res = await api.logout();
                  onNotify(res.message);
                  await onRefreshBootstrap();
                  await loadPanel(false);
                }}
              >
                注销退出
              </button>
            )}
          </div>
        </div>
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
