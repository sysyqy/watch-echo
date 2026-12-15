"""B站 Web 扫码登录、固定设备指纹（buvid3/buvid4）与官方 Cookie 自动续期闭环。"""

from __future__ import annotations

import base64
import io
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import qrcode
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from bili_echo.paths import AppPaths
from bili_echo.storage.crypto import LocalVault

CN_TZ = timezone(timedelta(hours=8))

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# B站官方 Web Cookie 刷新用 RSA 公钥（bilibili-API-collect）
BILI_CORRESPOND_RSA_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDLgd2OAkcGVtoE3ThUREbio0Eg
Uc/prcajMKXvkCKFCWhJYJcLkcM2DKKcSeFpD/j6Boy538YXnR6VhcuUJOhH2x71
nzPjfdTcqMz7djHum0qSZA0AyCBDABUqCrfNgCiJ00Ra7GmRj+YCK1NJEuewlb40
JNrRuoEUXpabUzGB8QIDAQAB
-----END PUBLIC KEY-----"""


def compute_correspond_path(timestamp_ms: int) -> str:
    """使用官方 RSA-OAEP(SHA-256) 公钥计算 CorrespondPath（小写 Hex）。"""
    public_key = serialization.load_pem_public_key(BILI_CORRESPOND_RSA_PUBLIC_KEY.encode("utf-8"))
    message = f"refresh_{int(timestamp_ms)}".encode("utf-8")
    ciphertext = public_key.encrypt(
        message,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None,
        ),
    )
    return ciphertext.hex()


def extract_refresh_csrf(html_text: str) -> str:
    """从 /correspond/1/{path} 页面 HTML 提取 refresh_csrf。"""
    match = re.search(r'<div\s+id="1-name"\s*>([^<]+)</div>', html_text)
    if match:
        return match.group(1).strip()
    return ""


def render_qrcode_data_uri(url: str) -> str:
    """本地生成二维码 PNG Data URI，零外部图片服务依赖。"""
    qr = qrcode.QRCode(version=None, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1D1D1F", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _now_str() -> str:
    return datetime.now(tz=CN_TZ).strftime("%Y-%m-%d %H:%M:%S")


class BiliAuthManager:
    """管理 B站加密会话、固定设备指纹与全自动 Cookie 续期。"""

    def __init__(self, paths: AppPaths, vault: LocalVault) -> None:
        self.paths = paths
        self.vault = vault

    def load_session(self) -> dict[str, Any] | None:
        return self.vault.load_json(self.paths.cred_path)

    def save_session(self, session: dict[str, Any]) -> None:
        session["updated_at"] = _now_str()
        self.vault.save_json(self.paths.cred_path, session)

    def clear_session(self) -> None:
        self.vault.delete(self.paths.cred_path)

    async def revoke_and_clear_session(self) -> dict[str, Any]:
        """先调用 B站官方 Web 登出接口主动吊销服务端登录设备，再删除本地加密凭据。"""
        session = self.load_session()
        revoked = False
        if session and (session.get("cookies") or {}).get("SESSDATA"):
            csrf = str((session.get("cookies") or {}).get("bili_jct") or "")
            if csrf:
                try:
                    async with self.build_client(session=session, timeout=10.0) as client:
                        resp = await client.post(
                            "https://passport.bilibili.com/login/exit/v2",
                            data={"biliCSRF": csrf},
                        )
                        if resp.status_code == 200 and int(resp.json().get("code", -1)) == 0:
                            revoked = True
                except Exception:
                    revoked = False
        self.clear_session()
        return {
            "revoked": revoked,
            "message": "已向 B站注销本次登录设备并清除本地凭据" if revoked else "已清除本地加密凭据（若曾离线，可在 B站安全中心核对设备）",
        }

    def build_headers(self, session: dict[str, Any] | None = None) -> dict[str, str]:
        ua = (session or {}).get("user_agent") or DEFAULT_USER_AGENT
        return {
            "User-Agent": ua,
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }

    def build_client(self, session: dict[str, Any] | None = None, timeout: float = 20.0) -> httpx.AsyncClient:
        sess = session if session is not None else self.load_session()
        cookies = dict((sess or {}).get("cookies") or {})
        return httpx.AsyncClient(
            headers=self.build_headers(sess),
            cookies=cookies,
            timeout=timeout,
            follow_redirects=True,
        )

    async def ensure_device_fingerprint(self, client: httpx.AsyncClient, cookies: dict[str, str]) -> dict[str, str]:
        """初始化并持久化 buvid3 / buvid4 设备指纹，维持稳定设备特征降低风控。"""
        merged = dict(cookies)
        if merged.get("buvid3") and merged.get("buvid4"):
            return merged

        try:
            home_resp = await client.get("https://www.bilibili.com/")
            for k in ("buvid3", "b_nut"):
                if k in home_resp.cookies and not merged.get(k):
                    merged[k] = str(home_resp.cookies[k])
        except httpx.HTTPError:
            pass

        if not merged.get("buvid3"):
            merged["buvid3"] = f"{uuid.uuid4()}infoc"

        try:
            spi_resp = await client.get(
                "https://api.bilibili.com/x/frontend/finger/spi",
                cookies=merged,
            )
            if spi_resp.status_code == 200:
                spi_data = (spi_resp.json().get("data") or {})
                if spi_data.get("b_3"):
                    merged["buvid3"] = str(spi_data["b_3"])
                if spi_data.get("b_4"):
                    merged["buvid4"] = str(spi_data["b_4"])
        except (httpx.HTTPError, ValueError):
            pass

        return merged

    async def generate_qrcode(self) -> dict[str, Any]:
        async with self.build_client(session={}) as client:
            resp = await client.get("https://passport.bilibili.com/x/passport-login/web/qrcode/generate")
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("code") != 0:
                raise RuntimeError(f"生成二维码失败：{payload.get('message') or payload.get('code')}")
            data = payload["data"]
            url = str(data["url"])
            qrcode_key = str(data["qrcode_key"])
            return {
                "qrcode_key": qrcode_key,
                "url": url,
                "qr_data_uri": render_qrcode_data_uri(url),
            }

    async def poll_qrcode(self, qrcode_key: str) -> dict[str, Any]:
        async with self.build_client(session={}) as client:
            resp = await client.get(
                "https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
                params={"qrcode_key": qrcode_key},
            )
            resp.raise_for_status()
            payload = resp.json()
            data = payload.get("data") or {}
            code = int(data.get("code", -1))

            if code == 86101:
                return {"status": "waiting", "code": code, "message": "等待手机哔哩哔哩 App 扫码"}
            if code == 86090:
                return {"status": "scanned", "code": code, "message": "已扫码，请在手机端点击确认登录"}
            if code == 86038:
                return {"status": "expired", "code": code, "message": "二维码已过期，请刷新重试"}
            if code != 0:
                return {"status": "error", "code": code, "message": str(data.get("message") or "登录未完成")}

            cookies: dict[str, str] = {}
            for k, v in resp.cookies.items():
                cookies[str(k)] = str(v)
            for k, v in client.cookies.items():
                cookies[str(k)] = str(v)

            cookies = await self.ensure_device_fingerprint(client, cookies)
            refresh_token = str(data.get("refresh_token") or "")

            profile = await self._fetch_profile_with_cookies(cookies)
            session = {
                "cookies": cookies,
                "refresh_token": refresh_token,
                "user_agent": DEFAULT_USER_AGENT,
                "profile": profile,
                "logged_in_at": _now_str(),
                "last_refresh_check": _now_str(),
                "last_refreshed_at": _now_str(),
                "health": "healthy",
                "health_message": "登录态正常（已启用自动续期保护）",
            }
            self.save_session(session)
            return {
                "status": "confirmed",
                "code": 0,
                "message": "登录成功，凭据已本地加密保存",
                "profile": profile,
            }

    async def save_manual_credentials(
        self,
        sessdata: str,
        bili_jct: str,
        refresh_token: str = "",
        buvid3: str = "",
    ) -> dict[str, Any]:
        """高级模式：手动填入或更新本地会话凭据（用于极端风控备选）。"""
        cookies = {
            "SESSDATA": sessdata.strip(),
            "bili_jct": bili_jct.strip(),
        }
        if buvid3.strip():
            cookies["buvid3"] = buvid3.strip()

        async with self.build_client(session={"cookies": cookies, "user_agent": DEFAULT_USER_AGENT}) as client:
            cookies = await self.ensure_device_fingerprint(client, cookies)

        profile = await self._fetch_profile_with_cookies(cookies)
        if not profile.get("is_login"):
            raise RuntimeError("提供的 SESSDATA 无效或已失效，请检查后重试")

        session = {
            "cookies": cookies,
            "refresh_token": refresh_token.strip(),
            "user_agent": DEFAULT_USER_AGENT,
            "profile": profile,
            "logged_in_at": _now_str(),
            "last_refresh_check": _now_str(),
            "last_refreshed_at": _now_str(),
            "health": "healthy",
            "health_message": "手动凭据验证通过" + ("（支持自动续期）" if refresh_token.strip() else "（未填 refresh_token，仅静态凭据）"),
        }
        self.save_session(session)
        return profile

    async def _fetch_profile_with_cookies(self, cookies: dict[str, str]) -> dict[str, Any]:
        async with self.build_client(session={"cookies": cookies, "user_agent": DEFAULT_USER_AGENT}) as client:
            resp = await client.get("https://api.bilibili.com/x/web-interface/nav")
            resp.raise_for_status()
            data = (resp.json().get("data") or {})
            return {
                "is_login": bool(data.get("isLogin")),
                "mid": int(data.get("mid") or 0),
                "uname": str(data.get("uname") or ""),
                "face": str(data.get("face") or ""),
                "vip_label": str(((data.get("vip") or {}).get("label") or {}).get("text") or ""),
            }

    async def check_and_refresh_cookie(self, force: bool = False) -> dict[str, Any]:
        """
        主动巡检会话健康度并执行 B站官方 4 步 Cookie 自动续期闭环：
        1. GET cookie/info 判断是否需刷新
        2. RSA-OAEP 生成 CorrespondPath -> GET correspond/1/{path} 提取 refresh_csrf
        3. POST cookie/refresh 换取新 Cookie 与新 refresh_token
        4. POST confirm/refresh 确认使旧 token 闭环失效
        """
        session = self.load_session()
        if not session or not (session.get("cookies") or {}).get("SESSDATA"):
            return {"logged_in": False, "status": "not_logged_in", "message": "尚未登录 B站账号"}

        cookies = dict(session.get("cookies") or {})
        csrf = cookies.get("bili_jct", "")
        old_refresh_token = str(session.get("refresh_token") or "")

        async with self.build_client(session=session) as client:
            # 顺便确保设备指纹完整
            cookies = await self.ensure_device_fingerprint(client, cookies)
            session["cookies"] = cookies

            info_resp = await client.get(
                "https://passport.bilibili.com/x/passport-login/web/cookie/info",
                params={"csrf": csrf},
            )
            info_resp.raise_for_status()
            info_json = info_resp.json()
            code = int(info_json.get("code", -1))

            if code == -101:
                session["health"] = "expired"
                session["health_message"] = "登录态已失效（可能在其他端退出或修改密码），请重新扫码恢复"
                session["last_refresh_check"] = _now_str()
                self.save_session(session)
                return {"logged_in": False, "status": "expired", "message": session["health_message"]}

            if code != 0:
                msg = str(info_json.get("message") or f"巡检返回异常码 {code}")
                session["last_refresh_check"] = _now_str()
                self.save_session(session)
                return {"logged_in": True, "status": "warning", "message": msg}

            data = info_json.get("data") or {}
            need_refresh = bool(data.get("refresh")) or force
            timestamp_ms = int(data.get("timestamp") or 0)
            session["last_refresh_check"] = _now_str()

            if not need_refresh:
                session["health"] = "healthy"
                session["health_message"] = "登录态健康，无需刷新"
                self.save_session(session)
                return {"logged_in": True, "status": "healthy", "refreshed": False, "message": "登录态健康"}

            if not old_refresh_token:
                session["health"] = "needs_token"
                session["health_message"] = "B站建议刷新登录态，但当前会话缺少 refresh_token，请重新扫码以启用自动续期"
                self.save_session(session)
                return {"logged_in": True, "status": "needs_token", "refreshed": False, "message": session["health_message"]}

            # Step 2: 计算 CorrespondPath 并获取 refresh_csrf
            correspond_path = compute_correspond_path(timestamp_ms)
            corr_resp = await client.get(f"https://www.bilibili.com/correspond/1/{correspond_path}")
            corr_resp.raise_for_status()
            refresh_csrf = extract_refresh_csrf(corr_resp.text)
            if not refresh_csrf:
                session["health"] = "warning"
                session["health_message"] = "自动续期未提取到 refresh_csrf，将在下次同步重试"
                self.save_session(session)
                return {"logged_in": True, "status": "warning", "refreshed": False, "message": session["health_message"]}

            # Step 3: POST cookie/refresh 换新 Cookie + 新 refresh_token
            refresh_resp = await client.post(
                "https://passport.bilibili.com/x/passport-login/web/cookie/refresh",
                data={
                    "csrf": csrf,
                    "refresh_csrf": refresh_csrf,
                    "source": "main_web",
                    "refresh_token": old_refresh_token,
                },
            )
            refresh_resp.raise_for_status()
            refresh_json = refresh_resp.json()
            if int(refresh_json.get("code", -1)) != 0:
                msg = str(refresh_json.get("message") or "Cookie 刷新接口返回失败")
                session["health"] = "warning"
                session["health_message"] = f"自动续期暂未成功：{msg}"
                self.save_session(session)
                return {"logged_in": True, "status": "warning", "refreshed": False, "message": session["health_message"]}

            new_cookies = dict(cookies)
            for k, v in refresh_resp.cookies.items():
                new_cookies[str(k)] = str(v)
            new_refresh_token = str((refresh_json.get("data") or {}).get("refresh_token") or old_refresh_token)
            new_csrf = new_cookies.get("bili_jct", csrf)

            # 立刻持久化新凭证，防止 confirm 阶段中断导致丢新 token
            session["cookies"] = new_cookies
            session["refresh_token"] = new_refresh_token
            session["last_refreshed_at"] = _now_str()
            session["health"] = "healthy"
            session["health_message"] = "已自动续期最新登录态"
            self.save_session(session)

            # Step 4: POST confirm/refresh 使旧 refresh_token 正式作废闭环
            try:
                async with self.build_client(session=session) as confirm_client:
                    await confirm_client.post(
                        "https://passport.bilibili.com/x/passport-login/web/confirm/refresh",
                        data={
                            "csrf": new_csrf,
                            "refresh_token": old_refresh_token,
                        },
                    )
            except httpx.HTTPError:
                pass

            return {
                "logged_in": True,
                "status": "refreshed",
                "refreshed": True,
                "message": "登录态已自动无感续期",
            }

    def get_public_status(self) -> dict[str, Any]:
        """返回脱敏后的账号状态给前端，绝不暴露 SESSDATA / refresh_token。"""
        session = self.load_session()
        if not session or not (session.get("cookies") or {}).get("SESSDATA"):
            return {
                "logged_in": False,
                "health": "not_logged_in",
                "health_message": "未绑定 B站账号",
                "has_refresh_token": False,
                "has_buvid": False,
                "profile": None,
            }
        cookies = session.get("cookies") or {}
        return {
            "logged_in": True,
            "health": session.get("health", "healthy"),
            "health_message": session.get("health_message", "登录态正常"),
            "has_refresh_token": bool(session.get("refresh_token")),
            "has_buvid": bool(cookies.get("buvid3")),
            "logged_in_at": session.get("logged_in_at", ""),
            "last_refresh_check": session.get("last_refresh_check", ""),
            "last_refreshed_at": session.get("last_refreshed_at", ""),
            "profile": session.get("profile") or {},
        }
