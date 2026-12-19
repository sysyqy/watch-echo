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

function extractAllYtcfg(html) {
  const merged = {};
  const marker = "ytcfg.set(";
  let cursor = 0;
  while (cursor < html.length) {
    const idx = html.indexOf(marker, cursor);
    if (idx < 0) break;
    const start = html.indexOf("{", idx + marker.length);
    if (start < 0) break;
    let depth = 0;
    let inStr = false;
    let escaped = false;
    let endIdx = -1;
    for (let i = start; i < html.length; i++) {
      const ch = html[i];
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
          endIdx = i + 1;
          break;
        }
      }
    }
    if (endIdx < 0) break;
    try {
      const parsed = JSON.parse(html.slice(start, endIdx));
      if (parsed && typeof parsed === "object") {
        Object.assign(merged, parsed);
      }
    } catch (_) {
      // 跳过非 JSON 对象片段
    }
    cursor = endIdx;
  }
  return merged;
}

async function buildSapisidHash(sapisid, origin) {
  const ts = Math.floor(Date.now() / 1000);
  const input = `${ts} ${sapisid} ${origin}`;
  const data = new TextEncoder().encode(input);
  const digest = await crypto.subtle.digest("SHA-1", data);
  const hex = Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return `${ts}_${hex}`;
}

async function getYouTubeAuthHeaders(ytcfg) {
  const origin = "https://www.youtube.com";
  const headers = {
    "Content-Type": "application/json",
    "X-Origin": origin,
    "X-Goog-AuthUser": String(ytcfg?.SESSION_INDEX ?? 0),
  };
  if (ytcfg?.DELEGATED_SESSION_ID) {
    headers["X-Goog-PageId"] = String(ytcfg.DELEGATED_SESSION_ID);
  }
  if (!chrome.cookies || !chrome.cookies.get) return headers;

  const authParts = [];
  const candidates = [
    ["SAPISID", "SAPISIDHASH"],
    ["__Secure-1PAPISID", "SAPISID1PHASH"],
    ["__Secure-3PAPISID", "SAPISID3PHASH"],
  ];
  for (const [cookieName, scheme] of candidates) {
    try {
      const ck = await chrome.cookies.get({ url: origin, name: cookieName });
      if (ck && ck.value) {
        const hash = await buildSapisidHash(ck.value, origin);
        authParts.push(`${scheme} ${hash}`);
      }
    } catch (_) {
      // 忽略单个 cookie 读取异常
    }
  }
  if (authParts.length > 0) {
    headers["Authorization"] = authParts.join(" ");
  }
  return headers;
}

function findHistoryContinuationToken(node, seenTokens = new Set(), depth = 0) {
  // 优先精确匹配 history 流底部的 continuationItemRenderer
  const findStrict = (cur, d) => {
    if (!cur || typeof cur !== "object" || d > 28) return "";
    if (Array.isArray(cur)) {
      for (const item of cur) {
        const tok = findStrict(item, d + 1);
        if (tok) return tok;
      }
      return "";
    }
    const cir = cur.continuationItemRenderer;
    const strictTok = cir?.continuationEndpoint?.continuationCommand?.token;
    if (strictTok && !seenTokens.has(String(strictTok))) {
      return String(strictTok);
    }
    for (const val of Object.values(cur)) {
      if (val && typeof val === "object") {
        const tok = findStrict(val, d + 1);
        if (tok) return tok;
      }
    }
    return "";
  };
  const strictHit = findStrict(node, depth);
  if (strictHit) return strictHit;

  const findFallback = (cur, d) => {
    if (!cur || typeof cur !== "object" || d > 28) return "";
    if (Array.isArray(cur)) {
      for (const item of cur) {
        const tok = findFallback(item, d + 1);
        if (tok) return tok;
      }
      return "";
    }
    const tokRaw = cur.continuationCommand?.token;
    if (tokRaw && !seenTokens.has(String(tokRaw))) {
      return String(tokRaw);
    }
    for (const val of Object.values(cur)) {
      if (val && typeof val === "object") {
        const tok = findFallback(val, d + 1);
        if (tok) return tok;
      }
    }
    return "";
  };
  return findFallback(node, depth);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function toChromeMicroseconds(ms) {
  return Math.round((Number(ms || Date.now()) / 1000 + CHROME_EPOCH_OFFSET_SEC) * 1000000);
}

async function queryBrowserHistory(domainKeyword, days = 365) {
  const items = await chrome.history.search({
    text: domainKeyword,
    maxResults: 5000,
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
    const ytcfg = extractAllYtcfg(html);
    const payloads = initialData ? [initialData] : [];

    const apiKeyMatch = html.match(/"INNERTUBE_API_KEY":"([^"]+)"/);
    const apiKey = apiKeyMatch ? apiKeyMatch[1] : ytcfg.INNERTUBE_API_KEY || "";
    const context = ytcfg.INNERTUBE_CONTEXT;
    const authHeaders = await getYouTubeAuthHeaders(ytcfg);

    const seenTokens = new Set();
    let token = initialData ? findHistoryContinuationToken(initialData, seenTokens) : "";
    let pageCount = initialData ? 1 : 0;

    for (let page = 0; page < 40 && token && apiKey && context; page++) {
      seenTokens.add(token);
      if (page > 0) await sleep(180);
      const pageRes = await fetch(`https://www.youtube.com/youtubei/v1/browse?key=${encodeURIComponent(apiKey)}&prettyPrint=false`, {
        method: "POST",
        credentials: "include",
        headers: authHeaders,
        body: JSON.stringify({ context, continuation: token }),
      });
      if (!pageRes.ok) break;
      const pageJson = await pageRes.json();
      payloads.push(pageJson);
      pageCount++;
      const nextToken = findHistoryContinuationToken(pageJson, seenTokens);
      if (!nextToken || seenTokens.has(nextToken)) break;
      token = nextToken;
    }

    const historyRows = await queryBrowserHistory("youtube.com", 365);
    const out = await postIngest(base, "youtube", payloads, historyRows);
    const msg = out.message
      ? `${out.message}（历史分页 ${pageCount} 页）`
      : `同步油管 ${out.fetched || 0} 条（历史分页 ${pageCount} 页）`;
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
