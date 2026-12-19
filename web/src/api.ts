/** 后端 REST API 统一封装与核心类型定义（支持多平台分桶、精准时分格式化、本地目录唤起与笔记导出）。 */

export type PlatformKey = "all" | "bilibili" | "douyin" | "youtube";

export const PLATFORM_META: Record<PlatformKey, { label: string; brand: string; short: string }> = {
  all: { label: "全部", brand: "回响", short: "全部" },
  bilibili: { label: "B站", brand: "哔哩回响", short: "B站" },
  douyin: { label: "抖音", brand: "抖音回响", short: "抖音" },
  youtube: { label: "油管", brand: "油管回响", short: "油管" },
};

export interface ConsentStatus {
  accepted: boolean;
  version: string;
  required_version: string;
  accepted_at: string;
}

export interface AuthStatus {
  logged_in: boolean;
  health: string;
  health_message: string;
  has_refresh_token: boolean;
  has_buvid: boolean;
  logged_in_at?: string;
  last_refresh_check?: string;
  last_refreshed_at?: string;
  profile: {
    is_login?: boolean;
    mid?: number;
    uname?: string;
    face?: string;
    vip_label?: string;
  } | null;
}

export interface AIPreset {
  id: string;
  name: string;
  short_name?: string;
  base_url: string;
  default_model: string;
  models: string;
  key_url: string;
  billing_url?: string;
  guide_hint?: string;
}

export interface AIConfigPublic {
  enabled: boolean;
  provider: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_masked: string;
  presets: AIPreset[];
  saved_providers?: Record<
    string,
    { has_api_key: boolean; api_key_masked: string; base_url: string; model: string }
  >;
  token_usage_today?: number;
  token_usage_total?: number;
  daily_token_budget?: number;
}

export interface BalanceInfo {
  currency: string;
  total_balance: string;
  granted_balance: string;
  topped_up_balance: string;
}

export interface BalanceResponse {
  supported: boolean;
  is_available: boolean;
  balance_infos: BalanceInfo[];
  message: string;
}

export interface OverviewCounts {
  total_items: number;
  total_events: number;
  rewatch_items: number;
  total_days: number;
  total_hours: number;
  toview_count: number;
  fav_total: number;
  device_counts: Record<string, number>;
  platform_counts?: Record<string, number>;
  knowledge_counts: {
    inbox: number;
    mastered: number;
    review: number;
    dismissed: number;
  };
  available_years: number[];
}

export interface BootstrapPayload {
  version: string;
  today: string;
  platform?: PlatformKey;
  consent: ConsentStatus;
  auth: AuthStatus;
  ai: AIConfigPublic;
  settings: Record<string, any>;
  overview: OverviewCounts;
  last_sync?: { started_at: string; finished_at: string; status: string; message: string } | null;
  paths?: { data_dir: string; backups_dir: string; notes_md_dir: string; extension_dir?: string };
  token_usage_today: number;
  token_usage_total: number;
}

export interface HistoryItem {
  item_key: string;
  platform?: string;
  bvid: string;
  title: string;
  author_name: string;
  tag_name: string;
  tname: string;
  topic_label?: string;
  cover: string;
  url: string;
  duration: number;
  progress: number;
  view_at: number;
  view_date: string;
  watch_status: "completed" | "viewed" | "in_progress" | "suspected_reset" | "skimmed" | string;
  category_type: "learning" | "entertainment" | "general" | string;
  estimated_watch_seconds: number;
  watch_count: number;
  device_type?: string;
  page_num?: number;
  total_pages?: number;
  part_title?: string;
  is_fav: number | boolean;
  is_coin: number | boolean;
  is_like: number | boolean;
  source: string;
  knowledge_status?: string | null;
  knowledge_summary?: string | null;
  user_note?: string | null;
  content_source_level?: string | null;
}

export interface KnowledgeItem {
  item_key: string;
  platform?: string;
  status: "inbox" | "mastered" | "review" | "dismissed";
  confidence: string;
  source_level: string;
  ai_summary: string;
  takeaways: string[];
  topic_tags: string[];
  user_note: string;
  updated_at: string;
  title: string;
  author_name: string;
  tname: string;
  tag_name: string;
  topic_label?: string;
  cover: string;
  url: string;
  duration: number;
  progress: number;
  view_at?: number;
  view_date: string;
  watch_status: string;
  watch_count?: number;
  device_type?: string;
  is_fav: number;
  is_coin: number;
}

export interface CalendarDay {
  date: string;
  weekday: number;
  count: number;
  minutes: number;
  learning_minutes: number;
}

export interface SyncStatusPayload {
  running: boolean;
  full_backfill: boolean;
  stage: string;
  pages_fetched: number;
  items_fetched: number;
  new_count: number;
  message: string;
  started_at: string;
  finished_at: string;
  error: string;
  result?: any;
}

export interface PlatformSessionState {
  platform: string;
  state: string;
  mode?: string;
  captured_count: number;
  new_count: number;
  qr_data_uri?: string;
  window_visible?: boolean;
  needs_verify?: boolean;
  message: string;
  browser_found: boolean;
  has_profile: boolean;
}

export interface AiConversationSummary {
  id: string;
  title: string;
  platform: string;
  message_count?: number;
  created_at: string;
  updated_at: string;
}

export interface AiMessageRecord {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  batch_id?: string;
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
  model?: string;
  tokens_used?: number;
  created_at: string;
}

async function request<T>(path: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const isLong = path.includes("/api/ai/") || path.includes("/tldr") || path.includes("/api/sync/");
  const timeoutMs = init?.timeoutMs ?? (isLong ? 90000 : 20000);
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), timeoutMs);

  let resp: Response;
  try {
    resp = await fetch(path, {
      ...init,
      signal: ctrl.signal,
      headers: {
        ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        ...(init?.headers || {}),
      },
    });
  } catch (err: any) {
    window.clearTimeout(timer);
    if (err?.name === "AbortError") {
      throw new Error("请求超时：操作耗时较长或当前网络响应较慢，请稍后重试");
    }
    throw new Error("无法连接本地回响服务，请确认后台程序仍在运行（可检查右下角托盘图标）");
  }
  window.clearTimeout(timer);

  if (!resp.ok) {
    let msg = `请求失败（HTTP ${resp.status}）`;
    try {
      const err = await resp.json();
      if (err?.detail) msg = String(err.detail);
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  bootstrap: (platform: PlatformKey = "all") => request<BootstrapPayload>(`/api/bootstrap?platform=${platform}`),
  statusPanel: (includeBalance = true, platform: PlatformKey = "all") =>
    request<any>(`/api/status-panel?include_balance=${includeBalance}&platform=${platform}`),
  legalDocuments: () =>
    request<{ version: string; consent: ConsentStatus; documents: { privacy: string; terms: string; disclaimer: string } }>(
      "/api/legal/documents"
    ),
  acceptConsent: () => request<ConsentStatus>("/api/consent/accept", { method: "POST", body: JSON.stringify({ accepted: true }) }),

  generateQr: () => request<{ qrcode_key: string; url: string; qr_data_uri: string }>("/api/auth/qrcode/generate", { method: "POST" }),
  pollQr: (qrcodeKey: string) =>
    request<{ status: string; code: number; message: string; profile?: AuthStatus["profile"] }>(
      `/api/auth/qrcode/poll?qrcode_key=${encodeURIComponent(qrcodeKey)}`
    ),
  refreshAuth: (force = false) =>
    request<{ logged_in: boolean; status: string; message: string }>(`/api/auth/refresh?force=${force}`, { method: "POST" }),
  saveManualAuth: (payload: { sessdata: string; bili_jct: string; refresh_token: string; buvid3: string }) =>
    request<{ status: string; profile: AuthStatus["profile"] }>("/api/auth/manual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logout: () => request<{ status: string; revoked?: boolean; message: string }>("/api/auth/logout", { method: "POST" }),

  runSync: (fullBackfill = false) =>
    request<{ status: string; message: string; fetched: number; new: number }>("/api/sync/run", {
      method: "POST",
      body: JSON.stringify({ full_backfill: fullBackfill, async_mode: false }),
    }),
  runSyncAsync: (fullBackfill = true) =>
    request<SyncStatusPayload>("/api/sync/run", {
      method: "POST",
      body: JSON.stringify({ full_backfill: fullBackfill, async_mode: true }),
    }),
  getSyncStatus: () => request<SyncStatusPayload>("/api/sync/status"),
  syncBrowser: (platform: "douyin" | "youtube", days = 180) =>
    request<{ status: string; platform: string; message: string; fetched: number; new: number; browsers_scanned?: string[] }>(
      "/api/sync/browser",
      {
        method: "POST",
        body: JSON.stringify({ platform, days }),
      }
    ),
  syncRuns: () =>
    request<{
      runs: Array<{ id: number; started_at: string; finished_at?: string; status: string; fetched_count: number; new_count: number; source: string; message: string }>;
      months: Array<{ month: string; file: string; records: number; size_bytes: number }>;
    }>("/api/sync/runs"),
  importJsonFile: (file: File, platform: PlatformKey = "bilibili") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("platform", platform === "all" ? "bilibili" : platform);
    return request<{ status: string; message: string; fetched: number; new: number }>("/api/sync/import-file", {
      method: "POST",
      body: fd,
    });
  },
  seedDemo: () => request<{ status: string; message: string }>("/api/demo/seed", { method: "POST" }),
  clearDemo: () => request<{ status: string; message: string }>("/api/demo/clear", { method: "POST" }),

  getAiConfig: () => request<AIConfigPublic>("/api/ai/config"),
  saveAiConfig: (payload: Partial<{ enabled: boolean; provider: string; base_url: string; api_key: string; model: string }>) =>
    request<AIConfigPublic>("/api/ai/config", { method: "PUT", body: JSON.stringify(payload) }),
  getAiBalance: () => request<BalanceResponse>("/api/ai/balance"),
  testAi: (override?: Partial<{ provider: string; base_url: string; api_key: string; model: string }>) =>
    request<{ ok: boolean; model: string; reply: string; tokens_used: number }>("/api/ai/test", {
      method: "POST",
      body: JSON.stringify(override || {}),
    }),
  chatReview: (
    message: string,
    history: Array<{ role: string; content: string }>,
    platform: PlatformKey = "all",
    conversationId = ""
  ) =>
    request<{
      conversation_id: string;
      conversation_title: string;
      batch_id: string;
      reply: string;
      applied_changes: Array<{ item_key: string; title: string; status: string; category_type?: string; watch_status?: string; user_note: string; reason: string }>;
      saved_reflections?: Array<{ category: string; title: string; content: string }>;
      tokens_used: number;
      model: string;
    }>("/api/ai/chat-review", {
      method: "POST",
      body: JSON.stringify({ message, history, platform, conversation_id: conversationId }),
    }),
  listAiConversations: () => request<{ items: AiConversationSummary[] }>("/api/ai/conversations"),
  getAiConversation: (convId: string) =>
    request<AiConversationSummary & { messages: AiMessageRecord[] }>(`/api/ai/conversations/${encodeURIComponent(convId)}`),
  deleteAiConversation: (convId: string) =>
    request<{ status: string; id: string }>(`/api/ai/conversations/${encodeURIComponent(convId)}`, {
      method: "DELETE",
    }),
  undoChatReview: (batchId: string) =>
    request<{ batch_id: string; restored: number; message: string }>(`/api/ai/chat-review/undo/${encodeURIComponent(batchId)}`, {
      method: "POST",
    }),

  dailyCalendar: (days = 84, platform: PlatformKey = "all") =>
    request<{ today: string; days: CalendarDay[] }>(`/api/daily/calendar?days=${days}&platform=${platform}`),
  getDaily: (date: string, platform: PlatformKey = "all") =>
    request<{ date: string; today: string; stats: any; items: HistoryItem[]; report: any; ai_ready: boolean; last_sync_at?: string }>(
      `/api/daily/${date}?platform=${platform}`
    ),
  generateDaily: (date: string, platform: PlatformKey = "all") =>
    request<{ date: string; today: string; stats: any; items: HistoryItem[]; report: any; ai_ready: boolean }>(
      `/api/daily/${date}/generate?platform=${platform}`,
      { method: "POST" }
    ),

  getAntiDust: (platform: PlatformKey = "all", folderId = 0, q = "") => {
    const sp = new URLSearchParams({ platform });
    if (folderId > 0) sp.set("folder_id", String(folderId));
    if (q.trim()) sp.set("q", q.trim());
    return request<{
      half_watched: any[];
      suspected_reset: any[];
      dusty_favorites: any[];
      toview: any[];
      fav_folders: any[];
      fav_items: any[];
    }>(`/api/anti-dust?${sp.toString()}`);
  },
  tldrVideo: (itemKey: string) =>
    request<{ mode: string; result: any; knowledge_item: any; content_level: string }>(
      `/api/videos/${encodeURIComponent(itemKey)}/tldr`,
      { method: "POST" }
    ),

  listKnowledge: (status = "all", platform: PlatformKey = "all", zone = "", q = "") => {
    const sp = new URLSearchParams({ status, platform });
    if (zone) sp.set("zone", zone);
    if (q) sp.set("q", q);
    return request<{ items: KnowledgeItem[]; zones: string[]; counts: OverviewCounts["knowledge_counts"] }>(
      `/api/knowledge?${sp.toString()}`
    );
  },
  updateKnowledge: (itemKey: string, payload: { status?: string; user_note?: string }, platform: PlatformKey = "all") =>
    request<{ item: any; counts: OverviewCounts["knowledge_counts"] }>(
      `/api/knowledge/${encodeURIComponent(itemKey)}?platform=${platform}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),

  searchHistory: (params: { q?: string; category?: string; watch_status?: string; platform?: PlatformKey }) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.category) sp.set("category", params.category);
    if (params.watch_status) sp.set("watch_status", params.watch_status);
    if (params.platform && params.platform !== "all") sp.set("platform", params.platform);
    return request<{ total: number; items: HistoryItem[] }>(`/api/history/search?${sp.toString()}`);
  },

  getAnnual: (year: number, platform: PlatformKey = "all") =>
    request<any>(`/api/annual/${year}?platform=${platform}`),
  updateSettings: (patch: Record<string, any>) =>
    request<Record<string, any>>("/api/settings", { method: "PUT", body: JSON.stringify(patch) }),
  runBackup: (customDir?: string) =>
    request<{ status: string; backup_path: string; created_at: string; message: string }>("/api/data/backup", {
      method: "POST",
      body: JSON.stringify({ custom_dir: customDir || null }),
    }),
  openLocalPath: (target: string, filename = "") =>
    request<{ ok: boolean; path: string }>("/api/system/open-path", {
      method: "POST",
      body: JSON.stringify({ target, filename }),
    }),
  destroyAllData: () => request<{ status: string; message: string }>("/api/data/destroy", { method: "POST" }),

  startPlatformSession: (platform: "douyin" | "youtube", mode: "auto" | "qr" | "window" = "auto") =>
    request<PlatformSessionState>(`/api/platforms/${platform}/session/start`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),
  revealPlatformSession: (platform: "douyin" | "youtube") =>
    request<PlatformSessionState>(`/api/platforms/${platform}/session/reveal`, { method: "POST" }),
  getPlatformSessionStatus: (platform: "douyin" | "youtube") =>
    request<PlatformSessionState>(`/api/platforms/${platform}/session/status`),
  stopPlatformSession: (platform: "douyin" | "youtube") =>
    request<PlatformSessionState>(`/api/platforms/${platform}/session/stop`, { method: "POST" }),
  purgeDirtyDouyin: () =>
    request<{ status: string; removed: number; message: string }>("/api/platforms/douyin/purge-dirty", { method: "POST" }),
  getAiReflections: () =>
    request<{ items: Array<{ id: string; category: string; title: string; content: string; created_at: string }> }>(
      "/api/ai/reflections"
    ),
  getNetworkInfo: () =>
    request<{
      lan_enabled: boolean;
      listening_all: boolean;
      lan_ip: string;
      port: number;
      local_url: string;
      lan_url: string;
      qr_data_uri: string;
      firewall_command?: string;
      http_note?: string;
    }>("/api/system/network-info"),
};

export function coverSrc(cover?: string | null, itemKey?: string): string {
  if (cover && cover.startsWith("/api/")) return cover;
  if (cover && (cover.startsWith("http://") || cover.startsWith("https://"))) {
    return `/api/proxy/cover?url=${encodeURIComponent(cover)}`;
  }
  if (itemKey) return `/api/demo/cover/${encodeURIComponent(itemKey)}.svg`;
  return "";
}

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

export function formatDateTimeFull(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${day} ${hh}:${mm}`;
}

export function formatSyncMinute(iso?: string | null): string {
  if (!iso) return "";
  return String(iso).slice(0, 16);
}

export function platformLabel(p?: string): string {
  if (p === "douyin") return "抖音";
  if (p === "youtube") return "油管";
  return "B站";
}

export function deviceLabel(dev?: string): string {
  switch (dev) {
    case "web":
      return "电脑网页";
    case "mobile":
      return "手机";
    case "pad":
      return "平板";
    case "tv":
      return "电视";
    default:
      return "";
  }
}

export function statusLabel(status: string, duration: number, progress: number): { text: string; tone: string } {
  if (status === "viewed" || progress === -2) return { text: "已浏览", tone: "" };
  if (status === "completed" || progress === -1) return { text: "已看完", tone: "pill-ok" };
  if (status === "suspected_reset") return { text: "进度 0 · 待核对", tone: "pill-warn" };
  if (status === "in_progress") {
    const pct = duration > 0 ? Math.min(99, Math.round((Math.max(0, progress) / duration) * 100)) : 0;
    return { text: pct > 0 ? `看到 ${pct}%` : "观看中", tone: "pill-accent" };
  }
  return { text: "略过", tone: "" };
}

export function progressPercent(status: string, duration: number, progress: number): number {
  if (status === "viewed" || progress === -2) return 0;
  if (status === "completed" || progress === -1) return 100;
  if (duration <= 0 || progress <= 0) return 0;
  return Math.min(100, Math.max(2, Math.round((progress / duration) * 100)));
}

export async function copyTextSafe(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // 局域网 HTTP 环境降级到 textarea 复制
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function platformAccent(platform: PlatformKey, dark: boolean): string {
  switch (platform) {
    case "bilibili":
      return dark ? "#38bdf8" : "#0284c7";
    case "douyin":
      return dark ? "#2dd4bf" : "#0d9488";
    case "youtube":
      return dark ? "#fb7185" : "#be123c";
    default:
      return dark ? "#5aa2e8" : "#2e6da4";
  }
}

export function sourceLevelLabel(level?: string | null): string {
  switch (level) {
    case "L1_SUBTITLE":
      return "字幕提炼";
    case "L2_BILI_AI_SUMMARY":
      return "官方摘要";
    case "L3_DESC_PAGES":
      return "简介与分P";
    default:
      return "基础信息";
  }
}
