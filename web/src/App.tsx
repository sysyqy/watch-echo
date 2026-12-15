/** 应用顶层壳：Apple Liquid Glass Q 弹滑块导航、无缝昼夜切换动效、多平台分桶与悬浮状态板。 */

import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, BootstrapPayload, coverSrc, PlatformKey, PLATFORM_META } from "./api";
import { AiChatDrawer } from "./components/AiChatDrawer";
import { ConsentGate } from "./components/ConsentGate";
import {
  IconBook,
  IconCalendar,
  IconChart,
  IconClock,
  IconEcho,
  IconSliders,
} from "./components/Icons";
import { StatusDrawer } from "./components/StatusDrawer";
import { ThemeToggle } from "./components/ThemeToggle";
import { getCache, invalidateCache, setCache } from "./store/cache";
import { AnnualView } from "./views/AnnualView";
import { AntiDustView } from "./views/AntiDustView";
import { DailyView } from "./views/DailyView";
import { KnowledgeView } from "./views/KnowledgeView";
import { SettingsSubTab, SettingsView } from "./views/SettingsView";

type TabKey = "daily" | "antidust" | "knowledge" | "annual" | "settings";

const MAIN_NAV: Array<{ key: Exclude<TabKey, "settings">; label: string; icon: React.ReactNode }> = [
  { key: "daily", label: "今日", icon: <IconCalendar size={15} /> },
  { key: "antidust", label: "待看", icon: <IconClock size={15} /> },
  { key: "knowledge", label: "笔记", icon: <IconBook size={15} /> },
  { key: "annual", label: "年度报告", icon: <IconChart size={15} /> },
];

const PLATFORMS: PlatformKey[] = ["all", "bilibili", "douyin", "youtube"];

interface ThumbState {
  left: number;
  width: number;
  stretchX: number;
  squashY: number;
  gliding: boolean;
}

export const App: React.FC = () => {
  const [platform, setPlatform] = useState<PlatformKey>(() => {
    const saved = localStorage.getItem("echo-platform") as PlatformKey | null;
    return saved && PLATFORMS.includes(saved) ? saved : "all";
  });
  const [bootstrap, setBootstrap] = useState<BootstrapPayload | null>(() => getCache<BootstrapPayload>(`boot:${platform}`));
  const [activeTab, setActiveTab] = useState<TabKey>("daily");
  const [settingsSubTab, setSettingsSubTab] = useState<SettingsSubTab>("account");
  const [statusOpen, setStatusOpen] = useState(false);
  const [aiChatOpen, setAiChatOpen] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [dark, setDark] = useState<boolean>(() => {
    const saved = localStorage.getItem("bili-echo-theme");
    if (saved) return saved === "dark";
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
  });
  const [visualDark, setVisualDark] = useState<boolean>(dark);
  const [toast, setToast] = useState<string>("");

  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const platRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const lastNavX = useRef<number>(0);
  const lastPlatX = useRef<number>(0);
  const navTimer = useRef<number | null>(null);
  const platTimer = useRef<number | null>(null);
  const themeTimer = useRef<number | null>(null);

  const [navThumb, setNavThumb] = useState<ThumbState>({ left: 4, width: 0, stretchX: 1, squashY: 1, gliding: false });
  const [platThumb, setPlatThumb] = useState<ThumbState>({ left: 4, width: 0, stretchX: 1, squashY: 1, gliding: false });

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

    // 先让液态玻璃开关滑块丝滑启动位移，再触发全屏 View Transition 圆形扩散
    themeTimer.current = window.setTimeout(() => {
      const docAny = document as any;
      if (typeof docAny.startViewTransition === "function") {
        document.documentElement.classList.add("theme-switching");
        const vt = docAny.startViewTransition(() => {
          setDark(nextDark);
        });
        vt.finished.finally(() => {
          document.documentElement.classList.remove("theme-switching");
        });
      } else {
        setDark(nextDark);
      }
    }, 110);
  };

  const loadBootstrap = useCallback(async () => {
    const cached = getCache<BootstrapPayload>(`boot:${platform}`);
    if (cached) setBootstrap(cached);
    const data = await api.bootstrap(platform);
    setCache(`boot:${platform}`, data);
    setBootstrap(data);
  }, [platform]);

  useEffect(() => {
    loadBootstrap().catch((err) => notify(err.message));
  }, [loadBootstrap, notify]);

  const animatePill = useCallback(
    (
      btn: HTMLButtonElement | null | undefined,
      lastRef: React.MutableRefObject<number>,
      timerRef: React.MutableRefObject<number | null>,
      setter: React.Dispatch<React.SetStateAction<ThumbState>>,
      animate: boolean
    ) => {
      if (!btn) {
        setter((prev) => ({ ...prev, width: 0, gliding: false }));
        return;
      }
      const x = btn.offsetLeft;
      const w = btn.offsetWidth;
      if (w <= 0) return;

      if (!animate) {
        lastRef.current = x;
        setter({ left: x, width: w, stretchX: 1, squashY: 1, gliding: false });
        return;
      }

      const travel = Math.abs(x - lastRef.current);
      lastRef.current = x;
      const stretchX = travel > 2 ? 1 + Math.min(0.2, travel / 640) : 1;
      const squashY = Math.max(0.87, 1 - (stretchX - 1) * 0.6);

      setter({ left: x, width: w, stretchX, squashY, gliding: false });
      window.requestAnimationFrame(() => {
        setter((prev) => ({ ...prev, gliding: true }));
      });
      if (timerRef.current) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => {
        setter((prev) => ({ ...prev, stretchX: 1, squashY: 1, gliding: false }));
      }, 360);
    },
    []
  );

  useLayoutEffect(() => {
    if (activeTab === "settings") {
      setNavThumb((prev) => ({ ...prev, width: 0, gliding: false }));
    } else {
      animatePill(tabRefs.current[activeTab], lastNavX, navTimer, setNavThumb, true);
    }
  }, [activeTab, animatePill, bootstrap?.consent.accepted]);

  useLayoutEffect(() => {
    animatePill(platRefs.current[platform], lastPlatX, platTimer, setPlatThumb, true);
  }, [platform, animatePill, bootstrap?.consent.accepted]);

  useEffect(() => {
    const onResize = () => {
      if (activeTab !== "settings") {
        animatePill(tabRefs.current[activeTab], lastNavX, navTimer, setNavThumb, false);
      }
      animatePill(platRefs.current[platform], lastPlatX, platTimer, setPlatThumb, false);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [activeTab, platform, animatePill]);

  const goSettings = useCallback((sub: SettingsSubTab = "account") => {
    setSettingsSubTab(sub);
    setActiveTab("settings");
  }, []);

  if (!bootstrap) {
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
        {toast && <div className="toast">{toast}</div>}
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
            <button type="button" className="brand" onClick={() => setActiveTab("daily")}>
              <span className="brand-mark">
                <IconEcho size={18} />
              </span>
              <span>{PLATFORM_META[platform].brand}</span>
            </button>

            <div className="platform-switcher" role="tablist" aria-label="平台切换">
              {platThumb.width > 0 && (
                <div
                  className={`liquid-pill platform-thumb ${platThumb.gliding ? "gliding" : ""}`}
                  style={{
                    transform: `translateX(${platThumb.left}px) scaleX(${platThumb.stretchX.toFixed(3)}) scaleY(${platThumb.squashY.toFixed(3)})`,
                    width: `${platThumb.width}px`,
                  }}
                />
              )}
              {PLATFORMS.map((pk) => (
                <button
                  key={pk}
                  ref={(el) => {
                    platRefs.current[pk] = el;
                  }}
                  type="button"
                  className={`platform-btn ${platform === pk ? "active" : ""}`}
                  onClick={() => setPlatform(pk)}
                >
                  {PLATFORM_META[pk].short}
                </button>
              ))}
            </div>
          </div>

          <div className="nav-center">
            <nav className="nav-track" aria-label="主导航">
              {navThumb.width > 0 && (
                <div
                  className={`liquid-pill nav-slider ${navThumb.gliding ? "gliding" : ""}`}
                  style={{
                    transform: `translateX(${navThumb.left}px) scaleX(${navThumb.stretchX.toFixed(3)}) scaleY(${navThumb.squashY.toFixed(3)})`,
                    width: `${navThumb.width}px`,
                  }}
                />
              )}
              {MAIN_NAV.map((item) => (
                <button
                  key={item.key}
                  ref={(el) => {
                    tabRefs.current[item.key] = el;
                  }}
                  type="button"
                  className={`nav-tab ${activeTab === item.key ? "active" : ""}`}
                  onClick={() => setActiveTab(item.key)}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </button>
              ))}
            </nav>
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
        onClose={() => setAiChatOpen(false)}
        onNotify={notify}
        onDataChanged={async () => {
          invalidateCache();
          await loadBootstrap();
          setRefreshNonce((n) => n + 1);
        }}
        onGoAiSettings={() => goSettings("ai")}
      />

      {toast && <div className="toast">{toast}</div>}
    </div>
  );
};
