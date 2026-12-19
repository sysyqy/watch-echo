/** 应用顶层壳：统一陶感轻玻璃顶栏、framer-motion 可打断方向感知过场与 Toast 入退场动效。 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";
import { api, BootstrapPayload, coverSrc, PlatformKey, PLATFORM_META } from "./api";
import { AiChatDrawer } from "./components/AiChatDrawer";
import { ConsentGate } from "./components/ConsentGate";
import { GlassTabs } from "./components/GlassTabs";
import {
  IconBook,
  IconCalendar,
  IconChart,
  IconChat,
  IconClock,
  IconEcho,
  IconSliders,
} from "./components/Icons";
import { MotionStage, SPRING_SNAPPY } from "./components/Motion";
import { StatusDrawer } from "./components/StatusDrawer";
import { ThemeToggle } from "./components/ThemeToggle";
import { getCache, invalidateCache, setCache } from "./store/cache";
import { AiChatView } from "./views/AiChatView";
import { AnnualView } from "./views/AnnualView";
import { AntiDustView } from "./views/AntiDustView";
import { DailyView } from "./views/DailyView";
import { KnowledgeView } from "./views/KnowledgeView";
import { SettingsSubTab, SettingsView } from "./views/SettingsView";

type TabKey = "daily" | "antidust" | "knowledge" | "annual" | "chat" | "settings";

const TAB_ORDER: TabKey[] = ["daily", "antidust", "knowledge", "annual", "chat", "settings"];

const MAIN_NAV: Array<{ key: Exclude<TabKey, "settings">; label: string; icon: React.ReactNode }> = [
  { key: "daily", label: "今日", icon: <IconCalendar size={14} /> },
  { key: "antidust", label: "待看", icon: <IconClock size={14} /> },
  { key: "knowledge", label: "笔记", icon: <IconBook size={14} /> },
  { key: "annual", label: "年报", icon: <IconChart size={14} /> },
  { key: "chat", label: "对话", icon: <IconChat size={14} /> },
];

const PLATFORMS: PlatformKey[] = ["all", "bilibili", "douyin", "youtube"];

export const App: React.FC = () => {
  const [platform, setPlatform] = useState<PlatformKey>(() => {
    const saved = localStorage.getItem("echo-platform") as PlatformKey | null;
    return saved && PLATFORMS.includes(saved) ? saved : "all";
  });
  const [bootstrap, setBootstrap] = useState<BootstrapPayload | null>(() => getCache<BootstrapPayload>(`boot:${platform}`));
  const [bootError, setBootError] = useState<string>("");
  const [activeTab, setActiveTab] = useState<TabKey>("daily");
  const [settingsSubTab, setSettingsSubTab] = useState<SettingsSubTab>("account");
  const [statusOpen, setStatusOpen] = useState(false);
  const [aiChatOpen, setAiChatOpen] = useState(false);
  const [activeConversationId, setActiveConversationId] = useState("");
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [dark, setDark] = useState<boolean>(() => {
    const saved = localStorage.getItem("bili-echo-theme");
    if (saved) return saved === "dark";
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
  });
  const [visualDark, setVisualDark] = useState<boolean>(dark);
  const [toast, setToast] = useState<string>("");
  const [stageDir, setStageDir] = useState<number>(0);

  const prevTabRef = useRef<TabKey>(activeTab);
  const prevPlatRef = useRef<PlatformKey>(platform);
  const themeTimer = useRef<number | null>(null);

  const notify = useCallback((msg: string) => setToast(msg), []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(""), 3800);
    return () => window.clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    localStorage.setItem("bili-echo-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    document.documentElement.setAttribute("data-platform", platform);
    localStorage.setItem("echo-platform", platform);
    document.title = PLATFORM_META[platform].brand;
  }, [platform]);

  useEffect(() => {
    return () => {
      if (themeTimer.current) window.clearTimeout(themeTimer.current);
    };
  }, []);

  const switchPlatform = useCallback((nextPlat: PlatformKey) => {
    const prevIdx = PLATFORMS.indexOf(prevPlatRef.current);
    const nextIdx = PLATFORMS.indexOf(nextPlat);
    if (prevIdx !== nextIdx) {
      setStageDir(nextIdx > prevIdx ? 1 : -1);
      prevPlatRef.current = nextPlat;
      setPlatform(nextPlat);
    }
  }, []);

  const switchTab = useCallback((nextTab: TabKey) => {
    const prevIdx = TAB_ORDER.indexOf(prevTabRef.current);
    const nextIdx = TAB_ORDER.indexOf(nextTab);
    if (prevIdx !== nextIdx) {
      setStageDir(nextIdx > prevIdx ? 1 : -1);
      prevTabRef.current = nextTab;
      setActiveTab(nextTab);
    }
  }, []);

  const handleThemeToggle = (e: React.MouseEvent<HTMLButtonElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    const endRadius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
    document.documentElement.style.setProperty("--vt-x", `${x}px`);
    document.documentElement.style.setProperty("--vt-y", `${y}px`);
    document.documentElement.style.setProperty("--vt-r", `${endRadius}px`);

    const nextDark = !visualDark;
    setVisualDark(nextDark);
    if (themeTimer.current) window.clearTimeout(themeTimer.current);

    themeTimer.current = window.setTimeout(() => {
      const docAny = document as any;
      if (typeof docAny.startViewTransition === "function") {
        document.documentElement.classList.add("theme-switching");
        const vt = docAny.startViewTransition(() => {
          document.documentElement.setAttribute("data-theme", nextDark ? "dark" : "light");
          localStorage.setItem("bili-echo-theme", nextDark ? "dark" : "light");
          flushSync(() => setDark(nextDark));
        });
        vt.finished.finally(() => {
          document.documentElement.classList.remove("theme-switching");
        });
      } else {
        setDark(nextDark);
      }
    }, 55);
  };

  const loadBootstrap = useCallback(async () => {
    const cached = getCache<BootstrapPayload>(`boot:${platform}`);
    if (cached) setBootstrap(cached);
    setBootError("");
    const data = await api.bootstrap(platform);
    setCache(`boot:${platform}`, data);
    setBootstrap(data);
  }, [platform]);

  useEffect(() => {
    loadBootstrap().catch((err) => {
      setBootError(err?.message || "无法连接到本地回响服务");
      notify(err.message);
    });
  }, [loadBootstrap, notify]);

  const goSettings = useCallback(
    (sub: SettingsSubTab = "account") => {
      setSettingsSubTab(sub);
      switchTab("settings");
    },
    [switchTab]
  );

  if (!bootstrap) {
    if (bootError) {
      return (
        <div className="app-layer consent-shell">
          <div className="consent-box" style={{ maxWidth: 500 }}>
            <h2 style={{ fontSize: 19, fontWeight: 600 }}>无法连接回响本地服务</h2>
            <p style={{ fontSize: 13.5, color: "var(--muted)", lineHeight: 1.6 }}>{bootError}</p>
            <div className="card-subtle" style={{ fontSize: 12.5, color: "var(--text-secondary)", lineHeight: 1.6 }}>
              如果你正在用手机扫码打开：请在电脑端「设置 -&gt; 数据与手机端」勾选允许局域网访问、重启回响程序，并确保 Windows 防火墙已放行 18765 端口，手机与电脑连接同一 Wi-Fi。
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  loadBootstrap().catch((err) => setBootError(err?.message || "连接仍未成功"));
                }}
              >
                重试连接
              </button>
            </div>
          </div>
        </div>
      );
    }
    return <div className="app-layer consent-shell">正在连接本地回响服务...</div>;
  }

  if (!bootstrap.consent.accepted) {
    return (
      <>
        <div className="app-layer">
          <ConsentGate
            onAccepted={async () => {
              invalidateCache();
              await loadBootstrap();
            }}
          />
        </div>
        <AnimatePresence>
          {toast && (
            <motion.div
              key="toast"
              className="toast"
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 12, scale: 0.96 }}
              transition={SPRING_SNAPPY}
            >
              {toast}
            </motion.div>
          )}
        </AnimatePresence>
      </>
    );
  }

  const defaultYear = Number(bootstrap.today.slice(0, 4)) || new Date().getFullYear();
  const aiReady = Boolean(bootstrap.ai.enabled && (bootstrap.ai.has_api_key || bootstrap.ai.provider === "ollama"));
  const uname = bootstrap.auth.logged_in ? bootstrap.auth.profile?.uname || "已绑定" : "未登录";

  return (
    <div className="app-layer">
      <div className="header-shell">
        <header className="floating-bar">
          <div className="brand-cluster">
            <a
              href="https://github.com/sysyqy/watch-echo"
              target="_blank"
              rel="noreferrer"
              className="brand"
              title="打开 GitHub 项目主页"
            >
              <span className="brand-mark">
                <IconEcho size={17} />
              </span>
              <span>{PLATFORM_META[platform].brand}</span>
            </a>

            <GlassTabs
              size="md"
              value={platform}
              onChange={(pk) => switchPlatform(pk as PlatformKey)}
              ariaLabel="平台切换"
              items={PLATFORMS.map((pk) => ({
                key: pk,
                label: PLATFORM_META[pk].short,
              }))}
            />
          </div>

          <div className="nav-center">
            <GlassTabs
              size="md"
              value={activeTab === "settings" ? "daily" : activeTab}
              hideThumb={activeTab === "settings"}
              onChange={(k) => switchTab(k as TabKey)}
              ariaLabel="主导航"
              items={MAIN_NAV.map((item) => ({
                key: item.key,
                label: (
                  <>
                    {item.icon}
                    <span>{item.label}</span>
                  </>
                ),
              }))}
            />
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="profile-chip"
              onClick={() => setStatusOpen(true)}
              title="打开状态面板"
            >
              <span className="avatar-circle">
                {bootstrap.auth.profile?.face ? (
                  <img src={coverSrc(bootstrap.auth.profile.face)} alt={uname} />
                ) : (
                  uname.slice(0, 1)
                )}
              </span>
              <span className="profile-name">{uname}</span>
              <span className={`status-dot ${bootstrap.auth.logged_in ? "ok" : "warn"}`} />
            </button>

            <button
              type="button"
              className={`btn btn-icon ${activeTab === "settings" ? "btn-soft" : ""}`}
              onClick={() => goSettings("account")}
              aria-label="设置"
              title="设置"
            >
              <IconSliders size={15} />
            </button>

            <ThemeToggle dark={visualDark} onToggle={handleThemeToggle} />
          </div>
        </header>
      </div>

      <main className="page">
        <AnimatePresence mode="popLayout" initial={false} custom={stageDir}>
          <MotionStage key={`${platform}:${activeTab}`} direction={stageDir}>
            {activeTab === "daily" && (
              <DailyView
                key={`daily-${refreshNonce}`}
                today={bootstrap.today}
                platform={platform}
                dark={dark}
                onNotify={notify}
                onRefreshBootstrap={loadBootstrap}
                onGoSettings={goSettings}
                onOpenAiChat={() => setAiChatOpen(true)}
              />
            )}
            {activeTab === "antidust" && (
              <AntiDustView
                key={`dust-${refreshNonce}`}
                platform={platform}
                onNotify={notify}
                onRefreshBootstrap={loadBootstrap}
              />
            )}
            {activeTab === "knowledge" && (
              <KnowledgeView
                key={`kb-${refreshNonce}`}
                platform={platform}
                onNotify={notify}
                onRefreshBootstrap={loadBootstrap}
                onOpenAiChat={() => setAiChatOpen(true)}
              />
            )}
            {activeTab === "annual" && (
              <AnnualView
                key={`annual-${refreshNonce}`}
                platform={platform}
                availableYears={bootstrap.overview.available_years}
                defaultYear={defaultYear}
                dark={dark}
                onNotify={notify}
              />
            )}
            {activeTab === "chat" && (
              <AiChatView
                platform={platform}
                aiReady={aiReady}
                provider={bootstrap.ai.provider || "deepseek"}
                userName={uname}
                activeConversationId={activeConversationId}
                onSelectConversation={setActiveConversationId}
                onNotify={notify}
                onDataChanged={async () => {
                  invalidateCache();
                  await loadBootstrap();
                  setRefreshNonce((n) => n + 1);
                }}
                onGoAiSettings={() => goSettings("ai")}
              />
            )}
            {activeTab === "settings" && (
              <SettingsView
                bootstrap={bootstrap}
                platform={platform}
                initialSubTab={settingsSubTab}
                onNotify={notify}
                onRefreshBootstrap={async () => {
                  invalidateCache();
                  await loadBootstrap();
                }}
              />
            )}
          </MotionStage>
        </AnimatePresence>
      </main>

      <StatusDrawer
        open={statusOpen}
        platform={platform}
        onClose={() => setStatusOpen(false)}
        onNotify={notify}
        onGoSettings={goSettings}
        onRefreshBootstrap={async () => {
          invalidateCache();
          await loadBootstrap();
          setRefreshNonce((n) => n + 1);
        }}
      />

      <AiChatDrawer
        open={aiChatOpen}
        platform={platform}
        aiReady={aiReady}
        provider={bootstrap.ai.provider || "deepseek"}
        activeConversationId={activeConversationId}
        onConversationChange={setActiveConversationId}
        onExpandFullView={() => switchTab("chat")}
        onClose={() => setAiChatOpen(false)}
        onNotify={notify}
        onDataChanged={async () => {
          invalidateCache();
          await loadBootstrap();
          setRefreshNonce((n) => n + 1);
        }}
        onGoAiSettings={() => goSettings("ai")}
      />

      <AnimatePresence>
        {toast && (
          <motion.div
            key="toast"
            className="toast"
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.96 }}
            transition={SPRING_SNAPPY}
          >
            {toast}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
