"""BYOK AI 客户端：多厂家预设（含 DeepSeek 实时余额、直达充值/获取 Key 链接）、未保存表单直测防 401、专属复盘 Skill 与受控本地写入。"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from bili_echo.net import resolve_httpx_proxy
from bili_echo.paths import AppPaths
from bili_echo.storage.crypto import LocalVault
from bili_echo.storage.db import LocalDatabase

DEFAULT_AI_CONFIG: dict[str, Any] = {
    "enabled": False,
    "provider": "deepseek",
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "",
    "model": "deepseek-chat",
}

PRESET_PROVIDERS: list[dict[str, str]] = [
    {
        "id": "deepseek",
        "name": "DeepSeek（推荐，支持账户余额直查）",
        "short_name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "models": "deepseek-chat,deepseek-reasoner",
        "key_url": "https://platform.deepseek.com/api_keys",
        "billing_url": "https://platform.deepseek.com/top_up",
        "guide_hint": "国内直连稳定、价格极低；注册后在「API Keys」新建密钥，建议先充值 10 元即可用很久。",
    },
    {
        "id": "siliconflow",
        "name": "硅基流动（国内聚合，兼容多模型）",
        "short_name": "硅基流动",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "deepseek-ai/DeepSeek-V3",
        "models": "deepseek-ai/DeepSeek-V3,Qwen/Qwen2.5-72B-Instruct",
        "key_url": "https://cloud.siliconflow.cn/account/ak",
        "billing_url": "https://cloud.siliconflow.cn/expensebill",
        "guide_hint": "国内直连，新号通常自带体验额度，可直接切换 DeepSeek / Qwen 等开源大模型。",
    },
    {
        "id": "g_family",
        "name": "G家（OpenAI 兼容入口 / 免费层友好）",
        "short_name": "G家",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "models": "gemini-2.5-flash,gemini-2.5-pro",
        "key_url": "https://aistudio.google.com/apikey",
        "billing_url": "https://aistudio.google.com/usage",
        "guide_hint": "需自备合规网络或兼容中转地址；支持长上下文，适合一次性总结大量视频笔记。",
    },
    {
        "id": "o_family",
        "name": "O家（标准 OpenAI 协议）",
        "short_name": "O家",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": "gpt-4o-mini,gpt-4.1-mini,gpt-4o",
        "key_url": "https://platform.openai.com/api-keys",
        "billing_url": "https://platform.openai.com/settings/organization/billing/overview",
        "guide_hint": "支持官方入口或你自建的兼容 Base URL，填写对应 API Key 即可测试。",
    },
    {
        "id": "c_family",
        "name": "C家（经兼容聚合网关调用）",
        "short_name": "C家",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "anthropic/claude-3.5-sonnet",
        "models": "anthropic/claude-3.5-sonnet,anthropic/claude-3.7-sonnet",
        "key_url": "https://openrouter.ai/keys",
        "billing_url": "https://openrouter.ai/credits",
        "guide_hint": "原生接口与 OpenAI 格式不同，建议通过 OpenRouter 或兼容中转网关统一接入。",
    },
    {
        "id": "ollama",
        "name": "本地 Ollama（100% 离线零费用）",
        "short_name": "Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b",
        "models": "qwen2.5:7b,deepseek-r1:8b",
        "key_url": "https://ollama.com/download",
        "billing_url": "",
        "guide_hint": "无需 API Key，数据完全不出本机；安装 Ollama 后运行 `ollama pull qwen2.5:7b` 即可。",
    },
    {
        "id": "custom",
        "name": "自定义兼容接口",
        "short_name": "自定义",
        "base_url": "",
        "default_model": "",
        "models": "",
        "key_url": "",
        "billing_url": "",
        "guide_hint": "填入任何支持 `/chat/completions` 的 Base URL、模型名与密钥。",
    },
]

VALID_KB_STATUSES = {"inbox", "mastered", "review", "dismissed"}
VALID_CATEGORIES = {"learning", "entertainment", "general"}
VALID_WATCH_STATUSES = {"completed", "viewed", "in_progress", "skimmed", "suspected_reset"}


class BudgetExceededError(RuntimeError):
    """触发用户设定的每日 Token 软预算上限。"""


def mask_api_key(key: str) -> str:
    clean = (key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "*" * len(clean)
    return f"{clean[:4]}...{clean[-4:]}"


def _clean_api_key(raw: str) -> str:
    """清理用户粘贴密钥时误带的空格、引号、换行或 Bearer 前缀。"""
    s = (raw or "").strip().strip('"').strip("'")
    if s.lower().startswith("bearer "):
        s = s[7:].strip()
    return "".join(s.split())


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.S)
    candidate = fence.group(1) if fence else cleaned
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else {}
    except ValueError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(candidate[start : end + 1])
                return obj if isinstance(obj, dict) else {}
            except ValueError:
                return {}
        return {}


class AIConfigManager:
    """本地加密保存与读取用户自带的 AI Key 配置（分厂商独立保存槽位，切换不覆写）。"""

    def __init__(self, paths: AppPaths, vault: LocalVault) -> None:
        self.paths = paths
        self.vault = vault

    def _preset_for(self, pid: str) -> dict[str, str]:
        return next((p for p in PRESET_PROVIDERS if p["id"] == pid), PRESET_PROVIDERS[-1])

    def _read_raw_store(self) -> dict[str, Any]:
        saved = self.vault.load_json(self.paths.ai_config_path) or {}
        providers = dict(saved.get("providers") or {})
        active_pid = str(saved.get("provider") or "deepseek")
        if active_pid not in providers and (saved.get("api_key") or saved.get("base_url") or saved.get("model")):
            providers[active_pid] = {
                "api_key": str(saved.get("api_key") or ""),
                "base_url": str(saved.get("base_url") or ""),
                "model": str(saved.get("model") or ""),
            }
        return {
            "enabled": bool(saved.get("enabled", False)),
            "provider": active_pid,
            "providers": providers,
        }

    def load(self) -> dict[str, Any]:
        store = self._read_raw_store()
        pid = store["provider"]
        preset = self._preset_for(pid)
        slot = dict(store["providers"].get(pid) or {})
        return {
            "enabled": store["enabled"],
            "provider": pid,
            "base_url": str(slot.get("base_url") or preset.get("base_url") or ""),
            "api_key": str(slot.get("api_key") or ""),
            "model": str(slot.get("model") or preset.get("default_model") or ""),
            "providers": store["providers"],
        }

    def save(self, update: dict[str, Any]) -> dict[str, Any]:
        store = self._read_raw_store()
        pid = str(update.get("provider") or store["provider"] or "deepseek").strip()
        store["provider"] = pid
        preset = self._preset_for(pid)

        providers = store["providers"]
        slot = dict(providers.get(pid) or {})
        if not slot.get("base_url"):
            slot["base_url"] = preset.get("base_url", "")
        if not slot.get("model"):
            slot["model"] = preset.get("default_model", "")

        for field in ("base_url", "model"):
            if field in update and update[field] is not None:
                val = str(update[field]).strip()
                slot[field] = val.rstrip("/") if field == "base_url" else val

        if "api_key" in update and update["api_key"] is not None:
            raw_key = _clean_api_key(str(update["api_key"]))
            if raw_key == "__CLEAR__":
                slot["api_key"] = ""
            elif raw_key and "..." not in raw_key:
                slot["api_key"] = raw_key

        providers[pid] = slot

        if "enabled" in update and update["enabled"] is not None:
            store["enabled"] = bool(update["enabled"])
        elif slot.get("api_key") or pid == "ollama":
            store["enabled"] = True

        self.vault.save_json(self.paths.ai_config_path, store)
        return self.get_public_config()

    def clear(self) -> None:
        self.vault.delete(self.paths.ai_config_path)

    def get_public_config(self) -> dict[str, Any]:
        cfg = self.load()
        providers = cfg.get("providers") or {}
        saved_providers: dict[str, dict[str, Any]] = {}
        for p in PRESET_PROVIDERS:
            pid = p["id"]
            slot = providers.get(pid) or {}
            key_str = str(slot.get("api_key") or "")
            saved_providers[pid] = {
                "has_api_key": bool(key_str),
                "api_key_masked": mask_api_key(key_str),
                "base_url": str(slot.get("base_url") or p.get("base_url") or ""),
                "model": str(slot.get("model") or p.get("default_model") or ""),
            }
        return {
            "enabled": bool(cfg.get("enabled")),
            "provider": str(cfg.get("provider") or "deepseek"),
            "base_url": str(cfg.get("base_url") or ""),
            "model": str(cfg.get("model") or "deepseek-chat"),
            "has_api_key": bool(cfg.get("api_key")),
            "api_key_masked": mask_api_key(str(cfg.get("api_key") or "")),
            "presets": PRESET_PROVIDERS,
            "saved_providers": saved_providers,
        }


class BYOKAIClient:
    """基于 OpenAI 标准的轻量化 AI 分析、余额查询与受控复盘执行客户端。"""

    def __init__(self, config_mgr: AIConfigManager, db: LocalDatabase) -> None:
        self.config_mgr = config_mgr
        self.db = db

    def is_ready(self) -> bool:
        cfg = self.config_mgr.load()
        if not cfg.get("enabled"):
            return False
        if not cfg.get("base_url") or not cfg.get("model"):
            return False
        if cfg.get("provider") == "ollama":
            return True
        return bool(cfg.get("api_key"))

    def _resolve_effective_config(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self.config_mgr.load()
        if override:
            pid = str(override.get("provider") or cfg.get("provider") or "deepseek").strip()
            slot = dict((cfg.get("providers") or {}).get(pid) or {})
            cfg["provider"] = pid
            if slot.get("api_key"):
                cfg["api_key"] = str(slot["api_key"])
            elif override.get("provider") and override.get("provider") != cfg.get("provider"):
                cfg["api_key"] = ""
            for field in ("base_url", "model"):
                v = override.get(field)
                if v is not None and str(v).strip():
                    cfg[field] = str(v).strip()
            raw_key = override.get("api_key")
            if raw_key is not None:
                cleaned = _clean_api_key(str(raw_key))
                if cleaned and "..." not in cleaned:
                    cfg["api_key"] = cleaned
        return cfg

    def build_chat_request(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1200,
        temperature: float = 0.3,
        override_cfg: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        cfg = self._resolve_effective_config(override_cfg)
        base_url = str(cfg.get("base_url") or "").rstrip("/")
        if not base_url:
            raise RuntimeError("尚未填写 API Base URL")
        provider = str(cfg.get("provider") or "deepseek")
        api_key = _clean_api_key(str(cfg.get("api_key") or ""))
        if provider != "ollama" and not api_key:
            raise RuntimeError("尚未填写 API Key，请先在输入框填入密钥（支持直接测试，无需担心未保存）")

        endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key or 'ollama'}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": str(cfg.get("model") or "deepseek-chat"),
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        return endpoint, headers, payload

    def build_deepseek_balance_url(self) -> str | None:
        cfg = self.config_mgr.load()
        provider = str(cfg.get("provider") or "")
        base_url = str(cfg.get("base_url") or "")
        parsed = urlparse(base_url)
        host = (parsed.hostname or "").lower()
        if provider == "deepseek" or "deepseek.com" in host:
            origin = f"{parsed.scheme or 'https'}://{parsed.netloc or 'api.deepseek.com'}"
            return f"{origin}/user/balance"
        return None

    async def fetch_balance(self) -> dict[str, Any]:
        """查询 DeepSeek 官方账户余额（GET /user/balance），非 DeepSeek 接口优雅降级。"""
        cfg = self.config_mgr.load()
        api_key = _clean_api_key(str(cfg.get("api_key") or ""))
        url = self.build_deepseek_balance_url()
        if not url:
            return {
                "supported": False,
                "is_available": False,
                "balance_infos": [],
                "message": "当前服务商未开放余额接口，本地会继续统计 Token 用量",
            }
        if not api_key:
            return {
                "supported": True,
                "is_available": False,
                "balance_infos": [],
                "message": "填入 DeepSeek 密钥即可实时查看账户余额",
            }

        try:
            proxy = resolve_httpx_proxy()
            async with httpx.AsyncClient(timeout=12.0, proxy=proxy, follow_redirects=True) as client:
                resp = await client.get(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
                )
                if resp.status_code == 401:
                    return {
                        "supported": True,
                        "is_available": False,
                        "balance_infos": [],
                        "message": "密钥鉴权未通过（HTTP 401），请核对是否复制完整或已被吊销",
                    }
                if resp.status_code != 200:
                    return {
                        "supported": True,
                        "is_available": False,
                        "balance_infos": [],
                        "message": f"余额查询失败（HTTP {resp.status_code}）",
                    }
                data = resp.json()
                return {
                    "supported": True,
                    "is_available": bool(data.get("is_available")),
                    "balance_infos": data.get("balance_infos") or [],
                    "message": "已同步最新余额",
                }
        except Exception as exc:
            return {
                "supported": True,
                "is_available": False,
                "balance_infos": [],
                "message": f"余额查询暂不可用：{exc}",
            }

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1200,
        temperature: float = 0.3,
        override_cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        settings = self.db.get_settings()
        budget = int(settings.get("daily_token_budget", 120000))
        used = self.db.get_daily_token_usage()
        if budget > 0 and used >= budget:
            raise BudgetExceededError(f"今日 AI Token 用量（{used}）已达本地预算上限（{budget}），可在设置中调高。")

        endpoint, headers, payload = self.build_chat_request(
            messages, max_tokens=max_tokens, temperature=temperature, override_cfg=override_cfg
        )
        proxy = resolve_httpx_proxy()
        try:
            async with httpx.AsyncClient(timeout=55.0, proxy=proxy, follow_redirects=True) as client:
                resp = await client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise RuntimeError("AI 接口响应超时，请稍后重试或检查网络连接") from exc
        except httpx.ProxyError as exc:
            raise RuntimeError(f"系统代理连接失败，请检查本地代理端口设置（{exc}）") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"无法连接到 AI 服务地址（{exc}）") from exc

        if resp.status_code == 401:
            raise RuntimeError(
                "鉴权失败（HTTP 401）：API Key 无效、已过期，或与当前服务商 Base URL 不匹配，请核对后重试。"
            )
        if resp.status_code == 402:
            raise RuntimeError("余额不足（HTTP 402）：请先前往对应平台充值后再试。")
        if resp.status_code >= 400:
            detail = resp.text[:240]
            raise RuntimeError(f"AI 接口调用失败（HTTP {resp.status_code}）：{detail}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise RuntimeError("AI 接口返回了非 JSON 格式内容，请检查 Base URL 是否填写到 /v1 层级") from exc

        choices = data.get("choices") or []
        content = str(((choices[0].get("message") or {}).get("content") or "")) if choices else ""
        usage = data.get("usage") or {}
        tokens = int(usage.get("total_tokens") or 0)
        if tokens > 0:
            self.db.add_daily_token_usage(tokens)

        return {
            "content": content.strip(),
            "tokens_used": tokens,
            "model": str(data.get("model") or payload["model"]),
        }

    async def test_connection(self, override_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        res = await self.chat_completion(
            [{"role": "user", "content": "请只回复 OK"}],
            max_tokens=16,
            temperature=0.0,
            override_cfg=override_cfg,
        )
        return {
            "ok": True,
            "model": res["model"],
            "reply": res["content"][:32],
            "tokens_used": res["tokens_used"],
        }

    async def summarize_video(self, item: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
        source_level = str(content.get("source_level") or "L4_META_ONLY")
        context_parts = [
            f"平台：{item.get('platform') or 'bilibili'}",
            f"标题：{item.get('title')}",
            f"创作者：{item.get('author_name') or '未知'}",
            f"分区：{item.get('tname') or item.get('tag_name') or '未分类'}",
            f"时长：{int(item.get('duration') or 0)} 秒",
            f"内容来源层级：{source_level}",
        ]
        if content.get("bili_summary"):
            context_parts.append(f"官方摘要：{str(content['bili_summary'])[:800]}")
        elif content.get("subtitle_excerpt"):
            context_parts.append(f"字幕节选：{str(content['subtitle_excerpt'])[:1800]}")
        if content.get("bili_outline"):
            context_parts.append(f"章节大纲：{json.dumps(content['bili_outline'], ensure_ascii=False)[:800]}")
        if content.get("description") and not content.get("bili_summary"):
            context_parts.append(f"视频简介：{str(content['description'])[:450]}")
        if content.get("pages") and len(content["pages"]) > 1:
            pages_text = "、".join(str(p.get("part") or "") for p in content["pages"][:10])
            context_parts.append(f"分P目录：{pages_text}")

        system_prompt = (
            "你是克制精准的学习整理助手。严格基于上下文提炼要点，严禁编造；无字幕无简介时注明仅依标题推断。"
            '只返回合法 JSON：{"summary":"一句话总结(<=60字)","takeaways":["要点1","要点2"],"topic_tags":["标签1"]}'
        )
        res = await self.chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": "\n".join(context_parts)},
            ],
            max_tokens=700,
            temperature=0.2,
        )
        parsed = _extract_json_block(res["content"])
        return {
            "summary": str(parsed.get("summary") or res["content"][:120]).strip(),
            "takeaways": [str(x).strip() for x in (parsed.get("takeaways") or []) if str(x).strip()][:5],
            "topic_tags": [str(x).strip() for x in (parsed.get("topic_tags") or []) if str(x).strip()][:4],
            "source_level": source_level,
            "tokens_used": res["tokens_used"],
            "model": res["model"],
        }

    async def generate_daily_digest(
        self,
        report_date: str,
        stats: dict[str, Any],
        enriched_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        compact_items = []
        for it in enriched_items[:20]:
            compact_items.append(
                {
                    "p": it.get("platform") or "bilibili",
                    "t": it.get("title"),
                    "u": it.get("author_name"),
                    "z": it.get("tname") or it.get("tag_name"),
                    "c": it.get("category_type"),
                    "s": it.get("watch_status"),
                    "m": round(int(it.get("duration") or 0) / 60, 1),
                    "note": (it.get("bili_summary") or it.get("subtitle_excerpt") or it.get("content_desc") or "")[:220],
                }
            )

        user_payload = {
            "date": report_date,
            "stats": {
                "total": stats.get("total_videos"),
                "learn_min": stats.get("learning_minutes"),
                "ent_min": stats.get("entertainment_minutes"),
                "learn_pct": stats.get("learning_ratio"),
                "late": stats.get("late_night_videos"),
            },
            "videos": compact_items,
        }

        system_prompt = (
            "你是「回响」观影自省助手。基于今日记录客观总结时间花向（真收获 vs 碎片消耗），语言平实不说教、零 emoji、不编造。"
            '只返回合法 JSON：{"headline":"一句话概览","learned_points":["收获1"],"entertainment_note":"放松简评","anti_dust_suggestion":"今日最值得收尾的一条","markdown":"精炼 Markdown 日报"}'
        )

        res = await self.chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            max_tokens=1400,
            temperature=0.3,
        )
        parsed = _extract_json_block(res["content"])
        markdown = str(parsed.get("markdown") or res["content"]).strip()
        return {
            "markdown": markdown,
            "structured": {
                "headline": str(parsed.get("headline") or f"{report_date} 今日回响"),
                "learned_points": [str(x) for x in (parsed.get("learned_points") or [])][:6],
                "entertainment_note": str(parsed.get("entertainment_note") or ""),
                "anti_dust_suggestion": str(parsed.get("anti_dust_suggestion") or ""),
            },
            "tokens_used": res["tokens_used"],
            "model": res["model"],
        }

    def parse_chat_review_output(self, raw_text: str, valid_keys: set[str]) -> dict[str, Any]:
        """解析 AI 复盘对话的结构化回复、视频更新动作与分类反思笔记。"""
        parsed = _extract_json_block(raw_text)
        reply = str(parsed.get("reply") or raw_text).strip()
        raw_actions = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
        cleaned_actions: list[dict[str, Any]] = []
        for act in raw_actions:
            if not isinstance(act, dict):
                continue
            item_key = str(act.get("item_key") or "").strip()
            if item_key not in valid_keys:
                continue
            status = str(act.get("status") or "").strip()
            category_type = str(act.get("category_type") or "").strip()
            watch_status = str(act.get("watch_status") or "").strip()
            user_note = str(act.get("user_note") or "").strip()
            reason = str(act.get("reason") or "").strip()
            topic_tags = [str(t).strip() for t in (act.get("topic_tags") or []) if str(t).strip()][:5] if isinstance(act.get("topic_tags"), list) else []

            if status not in VALID_KB_STATUSES:
                status = ""
            if category_type not in VALID_CATEGORIES:
                category_type = ""
            if watch_status not in VALID_WATCH_STATUSES:
                watch_status = ""
            if not any([status, category_type, watch_status, user_note, topic_tags]):
                continue
            cleaned_actions.append(
                {
                    "item_key": item_key,
                    "status": status,
                    "category_type": category_type,
                    "watch_status": watch_status,
                    "user_note": user_note,
                    "topic_tags": topic_tags,
                    "reason": reason,
                }
            )

        raw_notes = parsed.get("reflections") if isinstance(parsed.get("reflections"), list) else []
        reflections: list[dict[str, str]] = []
        for rn in raw_notes:
            if not isinstance(rn, dict):
                continue
            category = str(rn.get("category") or "daily").strip()
            title = str(rn.get("title") or "").strip()
            content = str(rn.get("content") or "").strip()
            if content:
                reflections.append({"category": category[:32], "title": title[:80], "content": content[:1500]})

        return {"reply": reply, "actions": cleaned_actions, "reflections": reflections}

    async def chat_review(
        self,
        user_message: str,
        recent_items: list[dict[str, Any]],
        conversation_history: list[dict[str, str]] | None = None,
        stats_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """专属复盘对话：基于准确统计上下文回答问题，并支持修改本地状态、分类与反思笔记。"""
        catalog = []
        valid_keys: set[str] = set()
        for it in recent_items[:55]:
            k = str(it["item_key"])
            valid_keys.add(k)
            catalog.append(
                {
                    "k": k,
                    "p": it.get("platform") or "bilibili",
                    "t": it.get("title"),
                    "z": it.get("topic_label") or it.get("tname") or it.get("tag_name"),
                    "d": it.get("view_date"),
                    "cat": it.get("category_type"),
                    "ws": it.get("watch_status"),
                    "ks": it.get("knowledge_status") or "none",
                    "note": it.get("user_note") or "",
                    "sum": (it.get("knowledge_summary") or it.get("bili_summary") or it.get("subtitle_excerpt") or "")[:120],
                }
            )

        system_prompt = (
            "你是「回响」观影复盘助手，可改本地状态(mastered/review/inbox/dismissed)、分类(learning/entertainment/general)、观看状态(completed/viewed/in_progress/skimmed)、user_note 与 reflections。\n"
            "硬性规则：\n"
            "1. 提及某天或总体的观看条数与时长时，必须严格以统计汇总(daily_counts_last_14d 与 overview_counts)为准，绝不能靠数明细列表推算总数；若用户问今天而今天汇总无记录，请如实说明今天暂无观看记录，不要拿前几天的数据充数。\n"
            "2. 可参考 user_notes 了解用户过往个人笔记。\n"
            "3. 修改视频记录时只能使用给定列表中的 k 作为 item_key；纯聊天不修改数据时 actions 返回 []；禁用 emoji。\n"
            '只返回合法 JSON：{"reply":"回复正文","actions":[{"item_key":"...","status":"review","category_type":"learning","watch_status":"in_progress","user_note":"备注","topic_tags":[],"reason":"原因"}],"reflections":[{"category":"reflection","title":"标题","content":"内容"}]}'
        )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
        ]
        if stats_context:
            messages.append(
                {
                    "role": "system",
                    "content": "真实统计汇总与个人笔记（JSON）：\n" + json.dumps(stats_context, ensure_ascii=False),
                }
            )
        messages.append(
            {
                "role": "system",
                "content": "相关观看明细目录（JSON，最多 55 条，勿把它当成全天总数）：\n" + json.dumps(catalog, ensure_ascii=False),
            }
        )
        for turn in (conversation_history or [])[-8:]:
            role = turn.get("role")
            text = str(turn.get("content") or "").strip()
            if role in {"user", "assistant"} and text:
                messages.append({"role": role, "content": text})
        messages.append({"role": "user", "content": user_message})

        res = await self.chat_completion(messages, max_tokens=1400, temperature=0.25)
        parsed = self.parse_chat_review_output(res["content"], valid_keys)
        return {
            "reply": parsed["reply"],
            "actions": parsed["actions"],
            "reflections": parsed["reflections"],
            "tokens_used": res["tokens_used"],
            "model": res["model"],
        }
