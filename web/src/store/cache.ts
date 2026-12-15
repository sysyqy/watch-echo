/** 轻量全局内存 + sessionStorage 持久化缓存（SWR 模式：切页/切平台 0ms 秒出上次数据，后台静默更新）。 */

const mem = new Map<string, unknown>();
const PREFIX = "echo:cache:";

export function getCache<T>(key: string): T | null {
  if (mem.has(key)) {
    return mem.get(key) as T;
  }
  try {
    const raw = sessionStorage.getItem(PREFIX + key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as T;
    mem.set(key, parsed);
    return parsed;
  } catch {
    return null;
  }
}

export function setCache<T>(key: string, value: T): void {
  mem.set(key, value);
  try {
    sessionStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // sessionStorage 空间满时自动忽略，保留内存缓存
  }
}

export function invalidateCache(prefix?: string): void {
  if (!prefix) {
    mem.clear();
    try {
      const toRemove: string[] = [];
      for (let i = 0; i < sessionStorage.length; i++) {
        const k = sessionStorage.key(i);
        if (k && k.startsWith(PREFIX)) toRemove.push(k);
      }
      for (const k of toRemove) sessionStorage.removeItem(k);
    } catch {
      // 忽略
    }
    return;
  }
  for (const k of Array.from(mem.keys())) {
    if (k.startsWith(prefix)) mem.delete(k);
  }
  try {
    const fullPrefix = PREFIX + prefix;
    const toRemove: string[] = [];
    for (let i = 0; i < sessionStorage.length; i++) {
      const k = sessionStorage.key(i);
      if (k && k.startsWith(fullPrefix)) toRemove.push(k);
    }
    for (const k of toRemove) sessionStorage.removeItem(k);
  } catch {
    // 忽略
  }
}
