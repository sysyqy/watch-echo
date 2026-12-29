/** 「设置」视图：三平台统一账号与同步页、分厂商独立 AI 密钥、全库检索、局域网手机端访问与本地备份。 */

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  api,
  BalanceResponse,
  BootstrapPayload,
  copyTextSafe,
  formatSyncMinute,
  HistoryItem,
  PlatformKey,
  PlatformSessionState,
} from "../api";
import { GlassTabs } from "../components/GlassTabs";
import {
  IconClose,
  IconDownload,
  IconExternal,
  IconRefresh,
  IconSearch,
  IconShield,
  IconSmartphone,
  IconSpark,
  IconTrash,
  IconWallet,
  ProviderAvatar,
} from "../components/Icons";
import { MarkdownBlock } from "../components/MarkdownBlock";
import { BuildContainer, BuildItem, EASE_APPLE, ExpandCollapse, MotionStage, SPRING_SMOOTH } from "../components/Motion";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { VideoCard } from "../components/VideoCard";
import { getCache, invalidateCache, setCache } from "../store/cache";

export type SettingsSubTab = "account" | "ai" | "search" | "privacy";

const SETTINGS_TAB_ORDER: SettingsSubTab[] = ["account", "ai", "search", "privacy"];

interface Props {
  bootstrap: BootstrapPayload;
  platform: PlatformKey;
  initialSubTab?: SettingsSubTab;
  onNotify: (msg: string) => void;
  onRefreshBootstrap: () => Promise<void>;
}

interface SessionStatusState {
  state: string;
  captured_count: number;
  new_count: number;
  message: string;
  browser_found?: boolean;
  has_profile?: boolean;
}

export const SettingsView: React.FC<Props> = ({
  bootstrap,
  platform,
  initialSubTab = "account",
  onNotify,
  onRefreshBootstrap,
}) => {
  const [subTab, setSubTab] = useState<SettingsSubTab>(initialSubTab);
  const [subDir, setSubDir] = useState<number>(0);

  const switchSubTab = (next: SettingsSubTab) => {
    const prevIdx = SETTINGS_TAB_ORDER.indexOf(subTab);
    const nextIdx = SETTINGS_TAB_ORDER.indexOf(next);
    if (prevIdx !== nextIdx) {
      setSubDir(nextIdx > prevIdx ? 1 : -1);
      setSubTab(next);
    }
  };

  useEffect(() => {
    setSubTab(initialSubTab);
  }, [initialSubTab]);

  const [qr, setQr] = useState<{ qrcode_key: string; qr_data_uri: string } | null>(null);
  const [qrMessage, setQrMessage] = useState("");
  const pollRef = useRef<number | null>(null);
  const capturePollRef = useRef<number | null>(null);
  const syncPollRef = useRef<number | null>(null);

  const [showManual, setShowManual] = useState(false);
  const [manualForm, setManualForm] = useState({ sessdata: "", bili_jct: "", refresh_token: "", buvid3: "" });

  const [syncing, setSyncing] = useState(false);
  const [syncProgress, setSyncProgress] = useState<string>("");
  const [browserSyncing, setBrowserSyncing] = useState<"" | "douyin" | "youtube">("");
  const [dySession, setDySession] = useState<PlatformSessionState | null>(null);
  const [ytSession, setYtSession] = useState<PlatformSessionState | null>(null);
  const [runsData, setRunsData] = useState<{ runs: any[]; months: any[] }>(
    () => getCache<{ runs: any[]; months: any[] }>("settings:runs") || { runs: [], months: [] }
  );

  const [aiForm, setAiForm] = useState({
    enabled: bootstrap.ai.enabled,
    provider: bootstrap.ai.provider || "deepseek",
    base_url: bootstrap.ai.base_url || "https://api.deepseek.com/v1",
    model: bootstrap.ai.model || "deepseek-chat",
    api_key: "",
  });
  const [balance, setBalance] = useState<BalanceResponse | null>(() => getCache<BalanceResponse>("settings:balance"));
  const [budget, setBudget] = useState<number>(Number(bootstrap.settings.daily_token_budget ?? 50000));
  const [intervalMin, setIntervalMin] = useState<number>(Number(bootstrap.settings.interval_minutes ?? 120));
  const [backupDir, setBackupDir] = useState<string>(String(bootstrap.settings.backup_dir ?? ""));
  const [lanEnabled, setLanEnabled] = useState<boolean>(Boolean(bootstrap.settings.lan_access_enabled ?? false));
  const [netInfo, setNetInfo] = useState<{
    lan_enabled: boolean;
    listening_all: boolean;
    lan_ip: string;
    port: number;
    local_url: string;
    lan_url: string;
    qr_data_uri: string;
    firewall_command?: string;
    http_note?: string;
  } | null>(null);
  const [aiTesting, setAiTesting] = useState(false);
  const [showAiGuide, setShowAiGuide] = useState(false);

  const [searchQ, setSearchQ] = useState("");
  const [searchCat, setSearchCat] = useState("");
  const [searchStatus, setSearchStatus] = useState("");
  const [searchRes, setSearchRes] = useState<{ total: number; items: HistoryItem[] }>(
    () => getCache<{ total: number; items: HistoryItem[] }>(`settings:search:${platform}`) || { total: 0, items: [] }
  );

  const [destroyConfirm, setDestroyConfirm] = useState("");
  const [legalDocs, setLegalDocs] = useState<{ privacy: string; terms: string; disclaimer: string } | null>(
    () => getCache("settings:legal")
  );

  const loadRuns = async () => {
    try {
      const res = await api.syncRuns();
      setCache("settings:runs", res);
      setRunsData(res);
    } catch {
      // 忽略
    }
  };

  const loadBalance = async () => {
    try {
      const res = await api.getAiBalance();
      setCache("settings:balance", res);
      setBalance(res);
    } catch {
      // 忽略
    }
  };

  const loadSessionStates = async () => {
    try {
      const [dy, yt] = await Promise.all([
        api.getPlatformSessionStatus("douyin"),
        api.getPlatformSessionStatus("youtube"),
      ]);
      setDySession(dy);
      setYtSession(yt);
      return { dy, yt };
    } catch {
      return null;
    }
  };

  useEffect(() => {
    loadRuns();
    loadSessionStates();
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
      if (capturePollRef.current) window.clearInterval(capturePollRef.current);
      if (syncPollRef.current) window.clearInterval(syncPollRef.current);
    };
  }, []);

  useEffect(() => {
    const dyActive = dySession?.state === "waiting_login" || dySession?.state === "capturing";
    const ytActive = ytSession?.state === "waiting_login" || ytSession?.state === "capturing";
    if (!dyActive && !ytActive) {
      if (capturePollRef.current) {
        window.clearInterval(capturePollRef.current);
        capturePollRef.current = null;
      }
      return;
    }
    if (capturePollRef.current) return;
    capturePollRef.current = window.setInterval(async () => {
      const st = await loadSessionStates();
      if (st && (st.dy.new_count > 0 || st.yt.new_count > 0)) {
        invalidateCache();
        onRefreshBootstrap().catch(() => {});
      }
    }, 2000);
  }, [dySession?.state, ytSession?.state]);

  useEffect(() => {
    if (subTab === "ai") loadBalance();
    if (subTab === "search") runSearch();
    if (subTab === "privacy") {
      api.getNetworkInfo().then(setNetInfo).catch(() => {});
      if (!legalDocs) {
        api
          .legalDocuments()
          .then((r) => {
            setCache("settings:legal", r.documents);
            setLegalDocs(r.documents);
          })
          .catch(() => {});
      }
    }
  }, [subTab, platform]);

  const stopPolling = () => {
    if (pollRef.current) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  const startQrLogin = async () => {
    stopPolling();
    setQrMessage("正在生成登录二维码...");
    try {
      const res = await api.generateQr();
      setQr({ qrcode_key: res.qrcode_key, qr_data_uri: res.qr_data_uri });
      setQrMessage("请用手机哔哩哔哩 App 扫码并确认");
      pollRef.current = window.setInterval(async () => {
        try {
          const p = await api.pollQr(res.qrcode_key);
          setQrMessage(p.message);
          if (p.status === "confirmed") {
            stopPolling();
            setQr(null);
            onNotify("扫码成功，正在自动同步全部可拉取记录与收藏夹...");
            await onRefreshBootstrap();
            await handleSync(true);
          } else if (p.status === "expired" || p.status === "error") {
            stopPolling();
          }
        } catch (err: any) {
          stopPolling();
          setQrMessage(err.message);
        }
      }, 2400);
    } catch (err: any) {
      setQrMessage(err.message);
    }
  };

  const handleSync = async (fullBackfill: boolean) => {
    setSyncing(true);
    setSyncProgress(fullBackfill ? "正在启动全量拉取..." : "正在启动增量同步...");
    try {
      await api.runSyncAsync(fullBackfill);
      if (syncPollRef.current) window.clearInterval(syncPollRef.current);
      syncPollRef.current = window.setInterval(async () => {
        try {
          const st = await api.getSyncStatus();
          setSyncProgress(st.message || `正在同步第 ${st.pages_fetched} 页（${st.items_fetched} 条）`);
          if (!st.running) {
            if (syncPollRef.current) {
              window.clearInterval(syncPollRef.current);
              syncPollRef.current = null;
            }
            setSyncing(false);
            setSyncProgress("");
            if (st.error) {
              onNotify(st.error);
            } else {
              onNotify(st.message || "同步完成");
              await loadRuns();
              await onRefreshBootstrap();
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
      setSyncProgress("");
      onNotify(err.message);
    }
  };

  const handleStartCapture = async (target: "douyin" | "youtube", mode: "auto" | "qr" | "window" = "auto") => {
    try {
      const res = await api.startPlatformSession(target, mode);
      if (target === "douyin") setDySession(res);
      else setYtSession(res);
      onNotify(res.message);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const handleRevealCapture = async (target: "douyin" | "youtube") => {
    try {
      const res = await api.revealPlatformSession(target);
      if (target === "douyin") setDySession(res);
      else setYtSession(res);
      onNotify(res.message);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const handleStopCapture = async (target: "douyin" | "youtube") => {
    try {
      const res = await api.stopPlatformSession(target);
      if (target === "douyin") setDySession(res);
      else setYtSession(res);
      onNotify(res.message);
      await loadRuns();
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const handleBrowserSync = async (targetPlatform: "douyin" | "youtube") => {
    setBrowserSyncing(targetPlatform);
    try {
      const res = await api.syncBrowser(targetPlatform, 180);
      onNotify(res.message);
      await loadRuns();
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      setBrowserSyncing("");
    }
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>, targetPlatform: PlatformKey) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await api.importJsonFile(file, targetPlatform);
      onNotify(res.message);
      await loadRuns();
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      e.target.value = "";
    }
  };

  const handleSaveAi = async () => {
    try {
      await api.saveAiConfig(aiForm);
      await api.updateSettings({
        daily_token_budget: budget,
        interval_minutes: intervalMin,
      });
      setAiForm((prev) => ({ ...prev, api_key: "" }));
      await onRefreshBootstrap();
      await loadBalance();
      onNotify("配置已加密保存（各厂商密钥独立互不覆盖）");
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const handleTestAi = async () => {
    setAiTesting(true);
    try {
      const res = await api.testAi({
        provider: aiForm.provider,
        base_url: aiForm.base_url,
        model: aiForm.model,
        api_key: aiForm.api_key || undefined,
      });
      onNotify(`连接正常（模型 ${res.model}，回复 ${res.reply}）`);
      await api.saveAiConfig({ ...aiForm, enabled: true });
      setAiForm((prev) => ({ ...prev, enabled: true, api_key: "" }));
      await onRefreshBootstrap();
      await loadBalance();
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      setAiTesting(false);
    }
  };

  const runSearch = async () => {
    try {
      const res = await api.searchHistory({
        q: searchQ,
        category: searchCat,
        watch_status: searchStatus,
        platform,
      });
      if (!searchQ && !searchCat && !searchStatus) {
        setCache(`settings:search:${platform}`, res);
      }
      setSearchRes(res);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const auth = bootstrap.auth;
  const activePreset = bootstrap.ai.presets.find((p) => p.id === aiForm.provider);
  const currentSlot = bootstrap.ai.saved_providers?.[aiForm.provider];
  const slotHasKey = Boolean(currentSlot?.has_api_key || (aiForm.provider === bootstrap.ai.provider && bootstrap.ai.has_api_key));
  const slotMasked = currentSlot?.api_key_masked || (aiForm.provider === bootstrap.ai.provider ? bootstrap.ai.api_key_masked : "");
  const platCounts = bootstrap.overview.platform_counts || {};

  const dyRunning = dySession?.state === "waiting_login" || dySession?.state === "capturing";
  const ytRunning = ytSession?.state === "waiting_login" || ytSession?.state === "capturing";

  return (
    <BuildContainer className="view-stage">
      <BuildItem className="section-header">
        <h1 className="section-title">设置</h1>
        <GlassTabs
          value={subTab}
          onChange={(k) => switchSubTab(k as SettingsSubTab)}
          ariaLabel="设置分组"
          items={[
            { key: "account", label: "账号与同步" },
            { key: "ai", label: "AI 服务" },
            { key: "search", label: "全库检索" },
            { key: "privacy", label: "数据与手机端" },
          ]}
        />
      </BuildItem>

      <BuildItem className="sub-stage-wrap">
          {subTab === "account" && (
            <MotionStage key="set-account" direction={subDir}>
              {/* 1. 三平台等高并排总览卡（B站 | 抖音 | 油管，严格对齐） */}
              <div className="grid-3">
                {/* B站 */}
                <div className={`card card-aligned ${platform === "bilibili" ? "card-focus" : ""}`}>
                  <div className="card-head" style={{ marginBottom: 0 }}>
                    <div className="card-title">B站</div>
                    <span className="sync-hint">
                      <span>{auth.logged_in ? `已连接 · ${platCounts.bilibili || 0} 条` : `${platCounts.bilibili || 0} 条`}</span>
                    </span>
                  </div>

                  <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
                    {auth.logged_in ? (
                      <div className="card-subtle" style={{ display: "grid", gap: 4 }}>
                        <div style={{ fontWeight: 600, fontSize: 14 }}>
                          {auth.profile?.uname || "已登录用户"}
                        </div>
                        <div className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                          UID {auth.profile?.mid || "-"}
                        </div>
                        {auth.health && auth.health !== "healthy" && (
                          <div style={{ fontSize: 12, color: "var(--warn)" }}>{auth.health_message}</div>
                        )}
                        {!auth.has_refresh_token && (
                          <div style={{ fontSize: 12, color: "var(--warn)" }}>建议重新扫码以启用自动续期</div>
                        )}
                      </div>
                    ) : (
                      <p style={{ fontSize: 13, color: "var(--muted)", lineHeight: 1.6 }}>
                        手机扫码后本地加密保存，后台自动续期并同步观看历史、稍后再看与收藏夹明细。
                      </p>
                    )}

                    <ExpandCollapse open={Boolean(syncProgress)}>
                      <div className="card-subtle" style={{ fontSize: 12, color: "var(--accent)" }}>
                        {syncProgress}
                      </div>
                    </ExpandCollapse>

                    <ExpandCollapse open={Boolean(qr)}>
                      <div style={{ display: "grid", gap: 8, justifyItems: "center" }}>
                        <div className="qr-frame" style={{ width: 152, height: 152, padding: 8 }}>
                          {qr && <img src={qr.qr_data_uri} alt="B站扫码登录二维码" />}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--accent)" }}>{qrMessage}</div>
                      </div>
                    </ExpandCollapse>
                    {!qr && qrMessage && <div style={{ fontSize: 12, color: "var(--muted)" }}>{qrMessage}</div>}

                    <ExpandCollapse open={showManual}>
                      <div className="card-subtle" style={{ display: "grid", gap: 8 }}>
                        <div className="field">
                          <label className="field-label">SESSDATA</label>
                          <input
                            className="input mono"
                            type="password"
                            value={manualForm.sessdata}
                            onChange={(e) => setManualForm({ ...manualForm, sessdata: e.target.value })}
                          />
                        </div>
                        <div className="field">
                          <label className="field-label">bili_jct</label>
                          <input
                            className="input mono"
                            value={manualForm.bili_jct}
                            onChange={(e) => setManualForm({ ...manualForm, bili_jct: e.target.value })}
                          />
                        </div>
                        <div className="field">
                          <label className="field-label">refresh_token</label>
                          <input
                            className="input mono"
                            value={manualForm.refresh_token}
                            onChange={(e) => setManualForm({ ...manualForm, refresh_token: e.target.value })}
                          />
                        </div>
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          onClick={async () => {
                            try {
                              await api.saveManualAuth(manualForm);
                              setShowManual(false);
                              setManualForm({ sessdata: "", bili_jct: "", refresh_token: "", buvid3: "" });
                              onNotify("凭据已验证并保存");
                              await onRefreshBootstrap();
                            } catch (err: any) {
                              onNotify(err.message);
                            }
                          }}
                        >
                          验证并保存
                        </button>
                      </div>
                    </ExpandCollapse>
                  </div>

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                    <button type="button" className={`btn btn-sm ${auth.logged_in ? "" : "btn-primary"}`} onClick={startQrLogin}>
                      {auth.logged_in ? "重新扫码" : "扫码登录"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={syncing || !auth.logged_in}
                      onClick={() => handleSync(true)}
                    >
                      <IconRefresh size={12} /> {syncing ? "拉取中" : "全量"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={syncing || !auth.logged_in}
                      onClick={() => handleSync(false)}
                    >
                      增量
                    </button>
                    <button type="button" className="btn btn-sm" onClick={() => setShowManual((v) => !v)}>
                      {showManual ? "收起" : "手动"}
                    </button>
                    {auth.logged_in && (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={async () => {
                          const r = await api.logout();
                          onNotify(r.message);
                          await onRefreshBootstrap();
                        }}
                      >
                        注销
                      </button>
                    )}
                  </div>
                </div>

                {/* 抖音 */}
                <div className={`card card-aligned ${platform === "douyin" ? "card-focus" : ""}`}>
                  <div className="card-head" style={{ marginBottom: 0 }}>
                    <div className="card-title">抖音</div>
                    <span className="sync-hint">
                      {dyRunning && <span className="status-dot warn" />}
                      <span>{dyRunning ? `同步中 · ${platCounts.douyin || 0} 条` : `${platCounts.douyin || 0} 条`}</span>
                    </span>
                  </div>

                  <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
                    <p style={{ fontSize: 13, color: "var(--muted)", lineHeight: 1.6 }}>
                      软件内直接弹出二维码，扫码后后台自动多策略滚动翻页并带回弹重试；实际可拉取深度以抖音网页端接口保留范围为限。
                    </p>

                    <ExpandCollapse open={Boolean(dySession?.qr_data_uri)}>
                      <div style={{ display: "grid", gap: 8, justifyItems: "center" }}>
                        <div className="qr-frame" style={{ width: 152, height: 152, padding: 8 }}>
                          {dySession?.qr_data_uri && <img src={dySession.qr_data_uri} alt="抖音扫码登录" />}
                        </div>
                      </div>
                    </ExpandCollapse>

                    <ExpandCollapse open={Boolean(dySession && dySession.state !== "idle")}>
                      {dySession && (
                        <div className="card-subtle" style={{ display: "grid", gap: 4, fontSize: 12 }}>
                          <div style={{ fontWeight: 500, color: dyRunning ? "var(--accent)" : "var(--text)" }}>
                            {dySession.message}
                          </div>
                          <div className="num" style={{ color: "var(--muted)" }}>
                            已捕获 {dySession.captured_count} 条 · 新增 {dySession.new_count} 条
                          </div>
                        </div>
                      )}
                    </ExpandCollapse>
                  </div>

                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {!dyRunning ? (
                      <>
                        <button
                          type="button"
                          className={`btn btn-sm ${(platCounts.douyin || 0) > 0 ? "btn-soft" : "btn-primary"}`}
                          onClick={() => handleStartCapture("douyin", "qr")}
                        >
                          扫码同步
                        </button>
                        <button type="button" className="btn btn-sm" onClick={() => handleStartCapture("douyin", "window")}>
                          官方窗口
                        </button>
                      </>
                    ) : (
                      <>
                        {!dySession?.window_visible && (
                          <button type="button" className="btn btn-sm" onClick={() => handleRevealCapture("douyin")}>
                            切出窗口
                          </button>
                        )}
                        <button type="button" className="btn btn-sm btn-danger" onClick={() => handleStopCapture("douyin")}>
                          结束保存
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className="btn btn-sm"
                      title="清理旧版误抓的占位记录"
                      onClick={async () => {
                        const r = await api.purgeDirtyDouyin();
                        onNotify(r.message);
                        invalidateCache();
                        await onRefreshBootstrap();
                      }}
                    >
                      <IconTrash size={12} /> 清理占位
                    </button>
                  </div>
                </div>

                {/* 油管 */}
                <div className={`card card-aligned ${platform === "youtube" ? "card-focus" : ""}`}>
                  <div className="card-head" style={{ marginBottom: 0 }}>
                    <div className="card-title">油管</div>
                    <span className="sync-hint">
                      {ytRunning && <span className="status-dot warn" />}
                      <span>{ytRunning ? `同步中 · ${platCounts.youtube || 0} 条` : `${platCounts.youtube || 0} 条`}</span>
                    </span>
                  </div>

                  <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
                    <p style={{ fontSize: 13, color: "var(--muted)", lineHeight: 1.6 }}>
                      推荐安装随包扩展，复用浏览器已登录态自动翻页同步（最高 40 页，免重复登录）；也可一键扫描本机多浏览器记录或导入 Takeout 压缩包。
                    </p>

                    <ExpandCollapse open={Boolean(ytSession && ytSession.state !== "idle")}>
                      {ytSession && (
                        <div className="card-subtle" style={{ display: "grid", gap: 4, fontSize: 12 }}>
                          <div style={{ fontWeight: 500, color: ytRunning ? "var(--accent)" : "var(--text)" }}>
                            {ytSession.message}
                          </div>
                          <div className="num" style={{ color: "var(--muted)" }}>
                            已捕获 {ytSession.captured_count} 条 · 新增 {ytSession.new_count} 条
                          </div>
                        </div>
                      )}
                    </ExpandCollapse>
                  </div>

                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className={`btn btn-sm ${(platCounts.youtube || 0) > 0 ? "btn-soft" : "btn-primary"}`}
                      title="打开随包扩展目录"
                      onClick={async () => {
                        try {
                          const r = await api.openLocalPath("extension");
                          if (r.ok) onNotify(`已打开扩展目录，请在浏览器扩展页重新加载：${r.path}`);
                        } catch (err: any) {
                          onNotify(err.message);
                        }
                      }}
                    >
                      装扩展
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      title="扫描本机浏览器油管观看记录"
                      disabled={browserSyncing === "youtube"}
                      onClick={() => handleBrowserSync("youtube")}
                    >
                      <IconRefresh size={12} /> {browserSyncing === "youtube" ? "扫描中" : "扫历史"}
                    </button>
                    <a
                      href="https://takeout.google.com/settings/takeout/custom/youtube"
                      target="_blank"
                      rel="noreferrer"
                      className="btn btn-sm"
                    >
                      Takeout <IconExternal size={11} />
                    </a>
                    {!ytRunning ? (
                      <button type="button" className="btn btn-sm" title="打开官方登录窗口同步" onClick={() => handleStartCapture("youtube", "window")}>
                        登录
                      </button>
                    ) : (
                      <button type="button" className="btn btn-sm btn-danger" onClick={() => handleStopCapture("youtube")}>
                        结束
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* 2. 全宽本地档案与文件导入条 */}
              <div className="card" style={{ display: "grid", gap: 16 }}>
                <div className="card-head" style={{ marginBottom: 0 }}>
                  <div className="card-title">本地档案与文件导入</div>
                  <span className="num" style={{ fontSize: 12, color: "var(--muted)" }}>
                    合计 {bootstrap.overview.total_items} 条
                  </span>
                </div>

                {runsData.runs[0] && (
                  <div className="card-subtle" style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    <span className="num" style={{ color: "var(--muted)", marginRight: 8 }}>
                      {formatSyncMinute(runsData.runs[0].finished_at || runsData.runs[0].started_at)}
                    </span>
                    {runsData.runs[0].message}
                  </div>
                )}

                {runsData.months.length > 0 && (
                  <div style={{ display: "grid", gap: 8 }}>
                    <div className="field-label">
                      <span>按月归档文件</span>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={async () => {
                          const r = await api.openLocalPath("history");
                          if (r.ok) onNotify(`已打开档案目录：${r.path}`);
                        }}
                      >
                        打开目录
                      </button>
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {runsData.months.map((m) => (
                        <button
                          key={m.month}
                          type="button"
                          className="pill pill-clickable num"
                          onClick={async () => {
                            const r = await api.openLocalPath("history", m.file);
                            if (r.ok) onNotify(`已打开：${r.path}`);
                          }}
                        >
                          {m.month} ({m.records})
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, paddingTop: 4 }}>
                  <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                    导入 B站 JSON / ZIP
                    <input type="file" accept=".json,.jsonl,.zip,.txt" hidden onChange={(e) => handleImportFile(e, "bilibili")} />
                  </label>
                  <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                    导入抖音导出包
                    <input type="file" accept=".zip,.json,.jsonl,.csv,.txt" hidden onChange={(e) => handleImportFile(e, "douyin")} />
                  </label>
                  <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                    导入油管 Takeout
                    <input type="file" accept=".zip,.json,.jsonl,.html,.htm" hidden onChange={(e) => handleImportFile(e, "youtube")} />
                  </label>
                </div>
              </div>
            </MotionStage>
          )}

          {subTab === "ai" && (
            <MotionStage key="set-ai" direction={subDir}>
              <div className="grid-12">
          <div className="card span-7" style={{ display: "grid", gap: 16 }}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <div className="card-title">
                <ProviderAvatar provider={aiForm.provider} size={22} /> AI 服务配置
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span className={`pill ${slotHasKey || aiForm.provider === "ollama" ? "pill-ok" : ""}`}>
                  {slotHasKey ? `已存 ${slotMasked}` : aiForm.provider === "ollama" ? "本地离线" : "未填 Key"}
                </span>
                <button type="button" className="btn btn-sm btn-soft" onClick={() => setShowAiGuide(true)}>
                  配置教程
                </button>
              </div>
            </div>

            <div className="field">
              <label className="field-label">
                <span>服务商（各厂商密钥独立保存）</span>
                <span style={{ display: "inline-flex", gap: 10 }}>
                  {activePreset?.key_url && (
                    <a href={activePreset.key_url} target="_blank" rel="noreferrer" style={{ color: "var(--accent)" }}>
                      获取 Key <IconExternal size={11} />
                    </a>
                  )}
                  {activePreset?.billing_url && (
                    <a href={activePreset.billing_url} target="_blank" rel="noreferrer" style={{ color: "var(--accent)" }}>
                      充值 <IconExternal size={11} />
                    </a>
                  )}
                </span>
              </label>
              <select
                className="select"
                value={aiForm.provider}
                onChange={(e) => {
                  const pid = e.target.value;
                  const preset = bootstrap.ai.presets.find((p) => p.id === pid);
                  const savedSlot = bootstrap.ai.saved_providers?.[pid];
                  setAiForm((prev) => ({
                    ...prev,
                    provider: pid,
                    base_url: savedSlot?.base_url || preset?.base_url || "",
                    model: savedSlot?.model || preset?.default_model || "",
                    api_key: "",
                  }));
                }}
              >
                {bootstrap.ai.presets.map((p) => {
                  const hasK = bootstrap.ai.saved_providers?.[p.id]?.has_api_key;
                  return (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {hasK ? "（已存密钥）" : ""}
                    </option>
                  );
                })}
              </select>
            </div>

            <div className="grid-2" style={{ gap: 12 }}>
              <div className="field">
                <label className="field-label">API Base URL</label>
                <input
                  className="input mono"
                  value={aiForm.base_url}
                  onChange={(e) => setAiForm({ ...aiForm, base_url: e.target.value })}
                />
              </div>
              <div className="field">
                <label className="field-label">模型名称</label>
                <input
                  className="input mono"
                  value={aiForm.model}
                  onChange={(e) => setAiForm({ ...aiForm, model: e.target.value })}
                />
              </div>
            </div>

            <div className="field">
              <label className="field-label">API Key</label>
              <input
                className="input mono"
                type="password"
                placeholder={slotHasKey ? `当前厂商已存（${slotMasked}），留空沿用` : "sk-..."}
                value={aiForm.api_key}
                onChange={(e) => setAiForm({ ...aiForm, api_key: e.target.value })}
              />
            </div>

            <div className="grid-2" style={{ gap: 12 }}>
              <div className="field">
                <label className="field-label">每日 Token 软上限（推荐 50000）</label>
                <input
                  className="input mono"
                  type="number"
                  min={0}
                  step={5000}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                />
              </div>
              <div className="field">
                <label className="field-label">后台同步间隔（分钟）</label>
                <input
                  className="input mono"
                  type="number"
                  min={15}
                  max={1440}
                  value={intervalMin}
                  onChange={(e) => setIntervalMin(Number(e.target.value))}
                />
              </div>
            </div>

            <div className="card-subtle">
              <ToggleSwitch
                checked={aiForm.enabled}
                onChange={(next) => setAiForm({ ...aiForm, enabled: next })}
                label="启用 AI 智能复盘"
                description="用于每日复盘、视频要点提炼与对话整理笔记"
              />
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="btn btn-primary" onClick={handleSaveAi}>
                保存并设为当前模型
              </button>
              <button type="button" className="btn" disabled={aiTesting} onClick={handleTestAi}>
                {aiTesting ? "测试中..." : "测试连通性"}
              </button>
            </div>
          </div>

          <div className="card span-5" style={{ display: "grid", gap: 16, alignContent: "start" }}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <div className="card-title">
                <IconWallet size={15} /> 余额与用量
              </div>
              <div style={{ display: "flex", gap: 6 }}>
                {activePreset?.billing_url && (
                  <a href={activePreset.billing_url} target="_blank" rel="noreferrer" className="btn btn-sm btn-soft">
                    充值 <IconExternal size={11} />
                  </a>
                )}
                <button type="button" className="btn btn-sm" onClick={loadBalance}>
                  <IconRefresh size={12} /> 刷新
                </button>
              </div>
            </div>

            {balance?.supported && balance.balance_infos?.length > 0 ? (
              balance.balance_infos.map((b) => (
                <div key={b.currency} className="card-subtle" style={{ display: "grid", gap: 6 }}>
                  <div className="kpi-label">可用总余额（{b.currency}）</div>
                  <div className="kpi-value">
                    {b.currency === "CNY" ? `¥${b.total_balance}` : `${b.total_balance} ${b.currency}`}
                  </div>
                  <div className="kpi-note num">
                    充值 {b.topped_up_balance} · 赠送 {b.granted_balance}
                  </div>
                </div>
              ))
            ) : (
              <div className="card-subtle" style={{ fontSize: 13, color: "var(--muted)" }}>
                {balance?.message || "填入 DeepSeek 密钥后可在此查看实时余额。"}
              </div>
            )}

            <div className="card-subtle" style={{ display: "grid", gap: 8 }}>
              <div className="kpi-label">本地 Token 消耗</div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                <span>今日已用</span>
                <span className="num">
                  {bootstrap.token_usage_today} / {budget}
                </span>
              </div>
              <div className="progress-track">
                <div
                  className="progress-fill"
                  style={{ width: `${Math.min(100, Math.round((bootstrap.token_usage_today / Math.max(1, budget)) * 100))}%` }}
                />
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--muted)" }}>
                <span>历史累计</span>
                <span className="num">{bootstrap.token_usage_total} tokens</span>
              </div>
            </div>
            </div>
          </div>
            </MotionStage>
          )}

          {subTab === "search" && (
            <MotionStage key="set-search" direction={subDir}>
              <div className="card" style={{ display: "grid", gap: 16 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ flex: 1, minWidth: 240 }}
              placeholder="搜标题、创作者、分区、摘要或个人笔记..."
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && runSearch()}
            />
            <select className="select" style={{ width: 124 }} value={searchCat} onChange={(e) => setSearchCat(e.target.value)}>
              <option value="">全部分类</option>
              <option value="learning">学习输入</option>
              <option value="entertainment">轻松解压</option>
              <option value="general">综合日常</option>
            </select>
            <select className="select" style={{ width: 144 }} value={searchStatus} onChange={(e) => setSearchStatus(e.target.value)}>
              <option value="">全部状态</option>
              <option value="completed">已看完</option>
              <option value="viewed">已浏览</option>
              <option value="in_progress">观看中</option>
              <option value="suspected_reset">进度 0 待核对</option>
              <option value="skimmed">略过</option>
            </select>
            <button type="button" className="btn btn-primary" onClick={runSearch}>
              <IconSearch size={14} /> 检索
            </button>
          </div>

          <div style={{ fontSize: 12, color: "var(--muted)" }} className="num">
            共找到 {searchRes.total} 条记录
          </div>

          <div className="bili-card-list">
            {searchRes.items.map((item) => (
              <VideoCard key={item.item_key} item={item} />
            ))}
          </div>
              </div>
            </MotionStage>
          )}

          {subTab === "privacy" && (
            <MotionStage key="set-privacy" direction={subDir}>
              <div style={{ display: "grid", gap: 20 }}>
          {/* 手机端局域网访问卡片 */}
          <div className="card" style={{ display: "grid", gap: 14 }}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <div className="card-title">
                <IconSmartphone size={16} /> 手机端局域网预览
              </div>
              <span className={`pill ${netInfo?.listening_all ? "pill-ok" : ""}`}>
                {netInfo?.listening_all ? "局域网已监听" : lanEnabled ? "已开启（重启生效）" : "仅本机访问"}
              </span>
            </div>

            <div style={{ display: "flex", gap: 20, alignItems: "center", flexWrap: "wrap" }}>
              {netInfo?.qr_data_uri && (
                <div className="qr-frame" style={{ width: 124, height: 124, padding: 8, flexShrink: 0 }}>
                  <img src={netInfo.qr_data_uri} alt="手机扫码访问" />
                </div>
              )}
              <div style={{ display: "grid", gap: 10, flex: 1, minWidth: 240 }}>
                <p style={{ fontSize: 13, color: "var(--muted)" }}>
                  开启后，同一 Wi-Fi 下的手机或平板浏览器可直接访问看板，所有数据仍在你的电脑本地处理，不经过公网服务器。
                </p>
                {netInfo && (
                  <div className="mono" style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    局域网地址：{netInfo.lan_url}
                  </div>
                )}
                {netInfo?.http_note && (
                  <div style={{ fontSize: 12, color: "var(--muted)", lineHeight: 1.55 }}>
                    {netInfo.http_note}
                  </div>
                )}
                {netInfo?.firewall_command && (
                  <div className="firewall-box">
                    <code className="mono" style={{ fontSize: 12, wordBreak: "break-all" }}>
                      {netInfo.firewall_command}
                    </code>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={async () => {
                        const ok = await copyTextSafe(netInfo.firewall_command || "");
                        onNotify(ok ? "已复制防火墙放行命令，请在管理员 PowerShell 中运行" : "复制失败，请手动选中命令复制");
                      }}
                    >
                      复制放行命令
                    </button>
                  </div>
                )}
                <div className="card-subtle">
                  <ToggleSwitch
                    checked={lanEnabled}
                    onChange={async (next) => {
                      setLanEnabled(next);
                      await api.updateSettings({ lan_access_enabled: next });
                      const ni = await api.getNetworkInfo();
                      setNetInfo(ni);
                      onNotify(next ? "已开启手机局域网访问（从托盘退出并重新打开程序后生效）" : "已恢复仅本机 127.0.0.1 访问");
                    }}
                    label="允许同一 Wi-Fi 下的手机浏览器访问"
                    description="变更后需从托盘退出并重新启动程序生效"
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card card-aligned">
              <div className="card-title">
                <IconShield size={15} /> 本地备份与目录
              </div>
              <div className="field" style={{ alignContent: "start" }}>
                <label className="field-label">备份目标目录（留空则默认存放在 data/backups/）</label>
                <input
                  className="input mono"
                  placeholder={bootstrap.paths?.backups_dir || "例如 backups/watch-echo"}
                  value={backupDir}
                  onChange={(e) => setBackupDir(e.target.value)}
                />
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={async () => {
                    await api.updateSettings({ backup_dir: backupDir.trim() });
                    const r = await api.runBackup(backupDir.trim() || undefined);
                    onNotify(r.message);
                    await onRefreshBootstrap();
                  }}
                >
                  <IconDownload size={14} /> 保存并立即备份
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={async () => {
                    const r = await api.openLocalPath("backups");
                    if (r.ok) onNotify(`已打开备份目录：${r.path}`);
                  }}
                >
                  打开备份目录
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={async () => {
                    const r = await api.openLocalPath("data");
                    if (r.ok) onNotify(`已打开数据目录：${r.path}`);
                  }}
                >
                  打开数据目录
                </button>
              </div>
            </div>

            <div className="card card-aligned">
              <div className="card-title" style={{ color: "var(--danger)" }}>
                清空全部本地数据
              </div>
              <div className="field" style={{ alignContent: "start" }}>
                <label className="field-label">
                  <span>输入 DESTROY 确认清空数据库、档案与密钥</span>
                  <span className="num">{formatSyncMinute(bootstrap.consent.accepted_at)}</span>
                </label>
                <input
                  className="input mono"
                  placeholder="输入 DESTROY 确认"
                  value={destroyConfirm}
                  onChange={(e) => setDestroyConfirm(e.target.value)}
                />
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={destroyConfirm !== "DESTROY"}
                  onClick={async () => {
                    const r = await api.destroyAllData();
                    setDestroyConfirm("");
                    onNotify(r.message);
                    invalidateCache();
                    await onRefreshBootstrap();
                  }}
                >
                  确认清空全部数据
                </button>
              </div>
            </div>
          </div>

          {legalDocs && (
            <div className="card" style={{ display: "grid", gap: 14 }}>
              <div className="card-title">隐私与协议原文</div>
              <div className="legal-doc">
                <MarkdownBlock content={legalDocs.privacy + "\n\n" + legalDocs.terms + "\n\n" + legalDocs.disclaimer} />
              </div>
            </div>
          )}
              </div>
            </MotionStage>
          )}
      </BuildItem>

      {createPortal(
        <AnimatePresence>
          {showAiGuide && (
            <motion.div
              key="guide-mask"
              className="modal-mask"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2, ease: EASE_APPLE }}
              onClick={() => setShowAiGuide(false)}
            >
              <motion.div
                key="guide-panel"
                className="modal-panel"
                initial={{ opacity: 0, scale: 0.96, y: 12 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.97, y: 8 }}
                transition={SPRING_SMOOTH}
                onClick={(e) => e.stopPropagation()}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <h2 style={{ fontSize: 18, fontWeight: 600 }}>AI 接入简明教程</h2>
                  <button type="button" className="btn btn-icon" onClick={() => setShowAiGuide(false)}>
                    <IconClose size={16} />
                  </button>
                </div>
                <div style={{ display: "grid", gap: 12 }}>
                  {bootstrap.ai.presets.map((p) => (
                    <div key={p.id} className="card-subtle" style={{ display: "grid", gap: 6 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <strong style={{ fontSize: 14 }}>{p.name}</strong>
                        <div style={{ display: "flex", gap: 6 }}>
                          {p.key_url && (
                            <a href={p.key_url} target="_blank" rel="noreferrer" className="btn btn-sm btn-soft">
                              获取 Key <IconExternal size={11} />
                            </a>
                          )}
                          {p.billing_url && (
                            <a href={p.billing_url} target="_blank" rel="noreferrer" className="btn btn-sm">
                              充值/用量 <IconExternal size={11} />
                            </a>
                          )}
                        </div>
                      </div>
                      {p.guide_hint && <div style={{ fontSize: 12, color: "var(--muted)" }}>{p.guide_hint}</div>}
                      {p.base_url && (
                        <div className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                          Base URL: {p.base_url} · 默认模型: {p.default_model}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </motion.div>
            </motion.div>
          )}
        </AnimatePresence>,
        document.body
      )}
    </BuildContainer>
  );
};
