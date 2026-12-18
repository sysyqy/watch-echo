const API_BASES = ["http://127.0.0.1:18765", "http://localhost:18765"];
const CHROME_EPOCH_OFFSET_SEC = 11644473600;
const ALARM_NAME = "watchEchoAutoSync";

async function findActiveBase() {
  for (const base of API_BASES) {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 2200);
      const res = await fetch(`${base}/api/health`, { signal: ctrl.signal });
      clearTimeout(timer);
      if (res.ok) return base;
    } catch (_) {
      // 继续尝试下一个本地地址
    }
  }
  return "";
}

function extractBalancedJson(text, markerList) {
  for (const marker of markerList) {
    const idx = text.indexOf(marker);
    if (idx < 0) continue;
    const start = text.indexOf("{", idx + marker.length);
    if (start < 0) continue;
    let depth = 0;
    let inStr = false;
    let escaped = false;
    for (let i = start; i < text.length; i++) {
      const ch = text[i];
      if (inStr) {
        if (escaped) {
          escaped = false;
        } else if (ch === "\\") {
          escaped = true;
        } else if (ch === '"') {
          inStr = false;
        }
        continue;
      }
      if (ch === '"') {
        inStr = true;
      } else if (ch === "{") {
        depth++;
      } else if (ch === "}") {
        depth--;
        if (depth === 0) {
          try {
            return JSON.parse(text.slice(start, i + 1));
          } catch (_) {
            break;
          }
        }
      }
    }
  }
  return null;
}

function findContinuationToken(node, depth = 0) {
  if (!node || typeof node !== "object" || depth > 24) return "";
  if (Array.isArray(node)) {
    for (const item of node) {
      const tok = findContinuationToken(item, depth + 1);
      if (tok) return tok;
    }
    return "";
  }
  if (node.continuationCommand && node.continuationCommand.token) {
    return String(node.continuationCommand.token);
  }
  for (const val of Object.values(node)) {
    if (val && typeof val === "object") {
      const tok = findContinuationToken(val, depth + 1);
      if (tok) return tok;
    }
  }
  return "";
}

function toChromeMicroseconds(ms) {
  return Math.round((Number(ms || Date.now()) / 1000 + CHROME_EPOCH_OFFSET_SEC) * 1000000);
}

async function queryBrowserHistory(domainKeyword, days = 90) {
  const items = await chrome.history.search({
    text: domainKeyword,
    maxResults: 400,
    startTime: Date.now() - days * 86400 * 1000,
  });
  return items.map((it) => ({
    url: it.url || "",
    title: it.title || "",
    visit_count: it.visitCount || 1,
    last_visit_time: toChromeMicroseconds(it.lastVisitTime),
  }));
}

async function postIngest(base, platform, payloads, historyRows) {
  const res = await fetch(`${base}/api/platforms/extension/ingest`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ platform, payloads, history_rows: historyRows }),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return data;
}

async function saveStatus(patch) {
  const prev = await chrome.storage.local.get(["lastSync", "autoSync"]);
  await chrome.storage.local.set({
    lastSync: { ...(prev.lastSync || {}), ...patch, updatedAt: new Date().toLocaleString() },
  });
}

async function syncYouTube() {
  const base = await findActiveBase();
  if (!base) return { ok: false, message: "本地回响服务未运行，请先启动 watch-echo" };

  try {
    const resp = await fetch("https://www.youtube.com/feed/history", { credentials: "include" });
    if (!resp.ok) throw new Error(`访问油管历史页失败（HTTP ${resp.status}）`);
    const html = await resp.text();
    const initialData = extractBalancedJson(html, [
      "var ytInitialData =",
      'window["ytInitialData"] =',
      "ytInitialData =",
    ]);
    const ytcfg = extractBalancedJson(html, ["ytcfg.set(", '"YTCFG":']);
    const payloads = initialData ? [initialData] : [];

    const apiKeyMatch = html.match(/"INNERTUBE_API_KEY":"([^"]+)"/);
    const apiKey = apiKeyMatch ? apiKeyMatch[1] : (ytcfg && ytcfg.INNERTUBE_API_KEY) || "";
    const context = ytcfg && ytcfg.INNERTUBE_CONTEXT;

    let token = initialData ? findContinuationToken(initialData) : "";
    for (let page = 0; page < 4 && token && apiKey && context; page++) {
      const pageRes = await fetch(`https://www.youtube.com/youtubei/v1/browse?key=${encodeURIComponent(apiKey)}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ context, continuation: token }),
      });
      if (!pageRes.ok) break;
      const pageJson = await pageRes.json();
      payloads.push(pageJson);
      const nextToken = findContinuationToken(pageJson);
      if (!nextToken || nextToken === token) break;
      token = nextToken;
    }

    const historyRows = await queryBrowserHistory("youtube.com", 90);
    const out = await postIngest(base, "youtube", payloads, historyRows);
    const msg = out.message || `同步油管 ${out.fetched || 0} 条`;
    await saveStatus({ youtube: msg });
    return { ok: true, message: msg, data: out };
  } catch (err) {
    const msg = err.message || "油管同步失败";
    await saveStatus({ youtube: msg });
    return { ok: false, message: msg };
  }
}

async function syncDouyin() {
  const base = await findActiveBase();
  if (!base) return { ok: false, message: "本地回响服务未运行，请先启动 watch-echo" };
  try {
    const historyRows = await queryBrowserHistory("douyin.com", 90);
    const out = await postIngest(base, "douyin", [], historyRows);
    const msg = out.message || `同步抖音 ${out.fetched || 0} 条`;
    await saveStatus({ douyin: msg });
    return { ok: true, message: msg, data: out };
  } catch (err) {
    const msg = err.message || "抖音同步失败";
    await saveStatus({ douyin: msg });
    return { ok: false, message: msg };
  }
}

async function ensureAlarm() {
  const { autoSync } = await chrome.storage.local.get("autoSync");
  if (autoSync === false) {
    await chrome.alarms.clear(ALARM_NAME);
  } else {
    await chrome.alarms.create(ALARM_NAME, { periodInMinutes: 60 });
  }
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.local.get("autoSync", (res) => {
    if (res.autoSync === undefined) {
      chrome.storage.local.set({ autoSync: true });
    }
    ensureAlarm();
  });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_NAME) {
    syncYouTube().catch(() => {});
  }
});

chrome.runtime.onMessage.addListener((req, _sender, sendResponse) => {
  (async () => {
    if (req.type === "GET_STATUS") {
      const base = await findActiveBase();
      const stored = await chrome.storage.local.get(["lastSync", "autoSync"]);
      sendResponse({
        connected: Boolean(base),
        base,
        autoSync: stored.autoSync !== false,
        lastSync: stored.lastSync || null,
      });
    } else if (req.type === "SYNC_YOUTUBE") {
      sendResponse(await syncYouTube());
    } else if (req.type === "SYNC_DOUYIN") {
      sendResponse(await syncDouyin());
    } else if (req.type === "SET_AUTO_SYNC") {
      await chrome.storage.local.set({ autoSync: Boolean(req.enabled) });
      await ensureAlarm();
      sendResponse({ ok: true });
    }
  })();
  return true;
});
