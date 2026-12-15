/** 「待看与收藏」视图：细分半截长视频 / 进度 0 待核对 / 稍后再看 / 个人收藏夹明细（支持按收藏夹与关键词筛选预览）。 */

import React, { useEffect, useState } from "react";
import { api, coverSrc, formatDateTimeFull, formatDuration, PlatformKey } from "../api";
import { IconExternal, IconSearch } from "../components/Icons";
import { VideoCard } from "../components/VideoCard";
import { getCache, invalidateCache, setCache } from "../store/cache";

interface Props {
  platform: PlatformKey;
  onNotify: (msg: string) => void;
  onRefreshBootstrap: () => Promise<void>;
}

type DustTab = "half_watched" | "suspected_reset" | "toview" | "favorites" | "dusty_favorites";

export const AntiDustView: React.FC<Props> = ({ platform, onNotify, onRefreshBootstrap }) => {
  const [selectedFolder, setSelectedFolder] = useState<number>(0);
  const [favQuery, setFavQuery] = useState<string>("");
  const [data, setData] = useState<{
    half_watched: any[];
    suspected_reset: any[];
    dusty_favorites: any[];
    toview: any[];
    fav_folders: any[];
    fav_items: any[];
  }>(
    () =>
      getCache(`dust:${platform}:0:`) || {
        half_watched: [],
        suspected_reset: [],
        dusty_favorites: [],
        toview: [],
        fav_folders: [],
        fav_items: [],
      }
  );
  const [tab, setTab] = useState<DustTab>("half_watched");
  const [zoneFilter, setZoneFilter] = useState<string>("");
  const [busyKey, setBusyKey] = useState("");

  const load = async (fid = selectedFolder, q = favQuery) => {
    const ck = `dust:${platform}:${fid}:${q}`;
    const cached = getCache<any>(ck);
    if (cached) setData(cached);
    try {
      const res = await api.getAntiDust(platform, fid, q);
      setCache(ck, res);
      setData(res);
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  useEffect(() => {
    load(selectedFolder, favQuery);
  }, [platform, selectedFolder]);

  const handleAction = async (itemKey: string, status: "mastered" | "review" | "dismissed") => {
    try {
      await api.updateKnowledge(itemKey, { status });
      invalidateCache("dust:");
      invalidateCache("kb:");
      invalidateCache("daily:");
      const labels: Record<string, string> = {
        mastered: "已标为「已掌握」",
        review: "已加入笔记「需回看」",
        dismissed: "已移出待看",
      };
      onNotify(labels[status]);
      await load();
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    }
  };

  const handleTldr = async (itemKey: string) => {
    setBusyKey(itemKey);
    try {
      const res = await api.tldrVideo(itemKey);
      invalidateCache("dust:");
      invalidateCache("kb:");
      invalidateCache("daily:");
      onNotify(`要点已提炼（${res.content_level}），并同步到笔记`);
      await load();
      await onRefreshBootstrap();
    } catch (err: any) {
      onNotify(err.message);
    } finally {
      setBusyKey("");
    }
  };

  const rawList = tab === "half_watched" || tab === "suspected_reset" || tab === "dusty_favorites" ? data[tab] || [] : [];
  const zones = Array.from(new Set(rawList.map((x: any) => x.tname).filter(Boolean))) as string[];
  const list = zoneFilter ? rawList.filter((x: any) => x.tname === zoneFilter) : rawList;

  return (
    <div className="view-stage">
      <div className="section-header">
        <h1 className="section-title">待看与收藏</h1>
        <div className="sub-tabs" role="tablist">
          <button
            type="button"
            className={`sub-tab ${tab === "half_watched" ? "active" : ""}`}
            onClick={() => {
              setTab("half_watched");
              setZoneFilter("");
            }}
          >
            没看完的长视频 ({data.half_watched.length})
          </button>
          <button
            type="button"
            className={`sub-tab ${tab === "suspected_reset" ? "active" : ""}`}
            onClick={() => {
              setTab("suspected_reset");
              setZoneFilter("");
            }}
          >
            进度 0 待核对 ({data.suspected_reset.length})
          </button>
          <button type="button" className={`sub-tab ${tab === "toview" ? "active" : ""}`} onClick={() => setTab("toview")}>
            稍后再看 ({data.toview.length})
          </button>
          <button type="button" className={`sub-tab ${tab === "favorites" ? "active" : ""}`} onClick={() => setTab("favorites")}>
            个人收藏夹 ({data.fav_folders.length})
          </button>
          <button
            type="button"
            className={`sub-tab ${tab === "dusty_favorites" ? "active" : ""}`}
            onClick={() => {
              setTab("dusty_favorites");
              setZoneFilter("");
            }}
          >
            收藏吃灰 ({data.dusty_favorites.length})
          </button>
        </div>
      </div>

      {/* 按个人收藏夹浏览与筛选 */}
      {tab === "favorites" ? (
        <div className="sub-stage" style={{ display: "grid", gap: 16 }}>
          <div className="card" style={{ display: "grid", gap: 14 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <button
                type="button"
                className={`pill pill-clickable ${selectedFolder === 0 ? "pill-accent" : ""}`}
                onClick={() => setSelectedFolder(0)}
              >
                全部收藏夹 ({data.fav_items.length})
              </button>
              {data.fav_folders.map((f: any) => (
                <button
                  key={f.folder_id}
                  type="button"
                  className={`pill pill-clickable num ${selectedFolder === f.folder_id ? "pill-accent" : ""}`}
                  onClick={() => setSelectedFolder(f.folder_id)}
                >
                  {f.title} · {f.media_count}
                </button>
              ))}
            </div>

            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                placeholder="在收藏夹中按关键词筛选（如 数学 / 技巧 / Python / UP主）..."
                value={favQuery}
                onChange={(e) => setFavQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && load(selectedFolder, favQuery)}
              />
              <button type="button" className="btn btn-primary" onClick={() => load(selectedFolder, favQuery)}>
                <IconSearch size={14} /> 筛选
              </button>
            </div>
          </div>

          <div className="card">
            {data.fav_items.length === 0 ? (
              <div className="empty-state">
                <div style={{ fontWeight: 600, color: "var(--text)" }}>暂无收藏夹视频明细</div>
                <p>在状态板点击一次「立即同步最新记录」，即可把你各个收藏夹里的视频分类拉取下来预览。</p>
              </div>
            ) : (
              <div className="bili-card-list">
                {data.fav_items.map((fi: any) => (
                  <div key={`${fi.folder_id}-${fi.bvid}`} className="bili-card">
                    <a href={fi.url} target="_blank" rel="noreferrer" className="bili-thumb">
                      <img src={coverSrc(fi.cover, fi.bvid)} alt={fi.title} loading="lazy" />
                      <span className="bili-thumb-badge">{fi.folder_title || "收藏夹"}</span>
                      {fi.duration > 0 && <span className="bili-thumb-dur">{formatDuration(fi.duration)}</span>}
                    </a>
                    <div className="bili-body">
                      <a href={fi.url} target="_blank" rel="noreferrer" className="bili-title">
                        {fi.title}
                      </a>
                      <div className="bili-meta">
                        <span style={{ color: "var(--text)", fontWeight: 600 }}>{fi.author_name || "未知 UP"}</span>
                        {fi.fav_time > 0 && <span className="mono">收藏于 {formatDateTimeFull(fi.fav_time)}</span>}
                        <span className="pill pill-accent">{fi.folder_title || "默认收藏夹"}</span>
                      </div>
                      {fi.intro && <div style={{ fontSize: 12.5, color: "var(--muted)" }}>{fi.intro}</div>}
                    </div>
                    <div className="bili-actions">
                      <a href={fi.url} target="_blank" rel="noreferrer" className="btn btn-sm btn-primary">
                        去观看 <IconExternal size={12} />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="card sub-stage" style={{ display: "grid", gap: 14 }}>
          {zones.length > 1 && (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <span style={{ fontSize: 12, color: "var(--muted)" }}>按分区筛选：</span>
              <button
                type="button"
                className={`pill pill-clickable ${zoneFilter === "" ? "pill-accent" : ""}`}
                onClick={() => setZoneFilter("")}
              >
                全部
              </button>
              {zones.slice(0, 14).map((z) => (
                <button
                  key={z}
                  type="button"
                  className={`pill pill-clickable ${zoneFilter === z ? "pill-accent" : ""}`}
                  onClick={() => setZoneFilter(z)}
                >
                  {z}
                </button>
              ))}
            </div>
          )}

          {tab === "toview" ? (
            data.toview.length === 0 ? (
              <div className="empty-state">
                <div style={{ fontWeight: 600, color: "var(--text)" }}>暂无「稍后再看」记录</div>
                <p>绑定 B站账号同步后，会自动把你加入「稍后再看」的视频汇总在这里。</p>
              </div>
            ) : (
              <div className="bili-card-list">
                {data.toview.map((tv: any) => (
                  <div key={tv.bvid} className="bili-card">
                    <a href={tv.url} target="_blank" rel="noreferrer" className="bili-thumb">
                      <img src={coverSrc(tv.cover, tv.bvid)} alt={tv.title} loading="lazy" />
                      <span className="bili-thumb-badge">稍后再看</span>
                      {tv.duration > 0 && <span className="bili-thumb-dur">{formatDuration(tv.duration)}</span>}
                    </a>
                    <div className="bili-body">
                      <a href={tv.url} target="_blank" rel="noreferrer" className="bili-title">
                        {tv.title}
                      </a>
                      <div className="bili-meta">
                        <span style={{ color: "var(--text)", fontWeight: 600 }}>{tv.author_name || "未知 UP"}</span>
                        <span>{tv.tname || "未分类"}</span>
                        {tv.add_at > 0 && <span className="mono">加入于 {formatDateTimeFull(tv.add_at)}</span>}
                      </div>
                    </div>
                    <div className="bili-actions">
                      <a href={tv.url} target="_blank" rel="noreferrer" className="btn btn-sm btn-primary">
                        去观看 <IconExternal size={12} />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : list.length === 0 ? (
            <div className="empty-state">
              <div style={{ fontWeight: 600, color: "var(--text)" }}>这一栏很清爽，没有积压内容</div>
            </div>
          ) : (
            <div className="bili-card-list">
              {list.map((item) => (
                <VideoCard
                  key={item.item_key}
                  item={item}
                  busyTldr={busyKey === item.item_key}
                  onTldr={handleTldr}
                  onMarkStatus={handleAction}
                  extraNote={item.reason}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
