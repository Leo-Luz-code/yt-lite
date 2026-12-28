#!/usr/bin/env python3
"""YT-Lite: cliente web ultraleve, rápido e zero-rastro para YouTube (InnerTube + yt-dlp in-process + mpv IPC)."""

from __future__ import annotations

import base64
import configparser
import gzip
import hmac
import http.client
import importlib
import importlib.util
import json
import os
import queue
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

sys.dont_write_bytecode = True

yt_dlp: Any = None
HAS_INPROC_YTDLP = importlib.util.find_spec("yt_dlp") is not None
_ytdlp_import_lock = threading.Lock()


def _get_ytdlp() -> Any:
    global yt_dlp, HAS_INPROC_YTDLP
    if yt_dlp is not None:
        return yt_dlp
    if not HAS_INPROC_YTDLP:
        return None
    with _ytdlp_import_lock:
        if yt_dlp is not None:
            return yt_dlp
        try:
            # Carrega apenas os ~20 extratores do YouTube em vez dos ~1.800 sites do yt-dlp (-10 MB RAM!)
            try:
                if "yt_dlp.extractor.lazy_extractors" not in sys.modules:
                    fake_lazy = types.ModuleType("yt_dlp.extractor.lazy_extractors")
                    fake_lazy._CLASS_LOOKUP = {}  # type: ignore[attr-defined]
                    sys.modules["yt_dlp.extractor.lazy_extractors"] = fake_lazy
                    yt_ie_pkg = importlib.import_module("yt_dlp.extractor.youtube")
                    fake_lazy._CLASS_LOOKUP.update(  # type: ignore[attr-defined]
                        {k: getattr(yt_ie_pkg, k) for k in dir(yt_ie_pkg) if k.endswith("IE")}
                    )
                import yt_dlp as _mod  # type: ignore

                importlib.import_module("yt_dlp.extractor.extractors")
            except Exception:
                sys.modules.pop("yt_dlp.extractor.lazy_extractors", None)
                import yt_dlp as _mod  # type: ignore

            yt_dlp = _mod
            return yt_dlp
        except Exception:
            HAS_INPROC_YTDLP = False
            return None

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
CONFIG_FILE = BASE_DIR / "config.json"
FAVORITES_FILE = BASE_DIR / "favorites.json"
COOKIES_FILE = BASE_DIR / "cookies.txt"
MPV_SCRIPT_FILE = BASE_DIR / "ytlite-mpv.lua"
NORM_AF = "@norm:lavfi=[dynaudnorm=f=150:g=15]"
ALLOWED_SUB_LANGS = {"off", "pt", "en"}

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
MIX_LIST_RE = re.compile(r"^RD([A-Za-z0-9_-]{11})$")
SHORTS_PATH_RE = re.compile(r"^/(?:shorts|live|embed)/([A-Za-z0-9_-]{11})(?:/|$)")
TRACKING_PARAMS = {
    "si",
    "pp",
    "feature",
    "ab_channel",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "embeds_referring_euri",
    "source_ve_path",
    "rco",
}

ALLOWED_BROWSERS = {"firefox", "chromium", "chrome", "brave", "edge", "opera", "vivaldi"}
ALLOWED_QUALITIES = {"360", "480", "720", "1080"}
ALLOWED_PROXY_SCHEMES = ("http://", "https://", "socks5://", "socks5h://")
ALLOWED_THUMB_HOSTS = {
    "i.ytimg.com",
    "i9.ytimg.com",
    "img.youtube.com",
    "yt3.ggpht.com",
    "yt3.googleusercontent.com",
}
FEED_URLS = {
    "home": "https://www.youtube.com/",
    "subs": "https://www.youtube.com/feed/subscriptions",
    "watchlater": "https://www.youtube.com/playlist?list=WL",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8765,
    "quality": "720",
    "cookie_mode": "auto",  # auto | file | browser | none
    "cookie_browser": "firefox",
    "feed_limit": 24,
    "search_limit": 20,
    "cache_ttl_seconds": 600,
    "window_maximized": False,
    "proxy": "",
    "ephemeral": False,
    "volume": 100,
    "speed": 1.0,
    "sub_lang": "off",  # off | pt | en
    "audio_norm": False,
}

CLEAN_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
THUMB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"

SESSION_TOKEN = secrets.token_urlsafe(24)
PIPE_SECRET = secrets.token_hex(6)
SSL_CTX = ssl.create_default_context()

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": (
        "accelerometer=(), attribution-reporting=(), browsing-topics=(), "
        "camera=(), geolocation=(), gyroscope=(), interest-cohort=(), "
        "magnetometer=(), microphone=(), payment=(), usb=()"
    ),
}

_config_lock = threading.Lock()
_runtime_config: dict[str, Any] | None = None

_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_inflight: dict[str, threading.Event] = {}

_tool_cache_lock = threading.Lock()
_tool_version_cache: dict[str, tuple[float, str | None]] = {}

_stream_lock = threading.Lock()
_stream_cache: dict[tuple[str, str, str, str], tuple[float, dict[str, Any]]] = {}
_stream_inflight: dict[tuple[str, str, str, str], threading.Event] = {}

_ydl_pool_lock = threading.Lock()
_ydl_pools: dict[tuple[Any, ...], queue.LifoQueue[Any]] = {}

_thumb_lock = threading.Lock()
_thumb_cache: OrderedDict[str, tuple[str, bytes]] = OrderedDict()
_thumb_inflight: dict[str, threading.Event] = {}
_thumb_cache_bytes = 0
THUMB_CACHE_MAX_ITEMS = 160
THUMB_CACHE_MAX_BYTES = 4 * 1024 * 1024

_index_cache_lock = threading.Lock()
_index_cache: tuple[int, bytes, bytes] | None = None

_prefetch_lock = threading.Lock()
_prefetch_pending: tuple[str, str, str, str] | None = None
_prefetch_running = False

_dl_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ytlite-dl")

_fav_lock = threading.Lock()
_runtime_favorites: list[dict[str, Any]] | None = None

_dl_lock = threading.Lock()
_downloads: OrderedDict[str, dict[str, Any]] = OrderedDict()


def cleanup_legacy_temp_log() -> None:
    try:
        stale = Path(tempfile.gettempdir()) / "ytlite-mpv.log"
        if stale.exists():
            stale.unlink()
    except OSError:
        pass


def validate_proxy(raw: Any) -> str:
    val = str(raw or "").strip()
    if not val:
        return ""
    if len(val) > 256 or any(ch.isspace() or ord(ch) < 32 for ch in val):
        raise ValueError("Proxy inválido (contém espaços ou caracteres de controle).")
    if not val.startswith(ALLOWED_PROXY_SCHEMES):
        raise ValueError("Proxy deve começar com http://, https://, socks5:// ou socks5h://.")
    parsed = urlparse(val)
    if not parsed.hostname:
        raise ValueError("Proxy inválido (host ausente).")
    return val


def load_config() -> dict[str, Any]:
    with _config_lock:
        if _runtime_config is not None:
            return dict(_runtime_config)
        cfg = dict(DEFAULT_CONFIG)
        if CONFIG_FILE.exists():
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg.update(saved)
            except (OSError, json.JSONDecodeError):
                pass
        try:
            cfg["proxy"] = validate_proxy(cfg.get("proxy", ""))
        except ValueError:
            cfg["proxy"] = ""
        return cfg


def save_config(new_values: dict[str, Any]) -> dict[str, Any]:
    global _runtime_config
    cfg = load_config()
    if "quality" in new_values and str(new_values["quality"]) in ALLOWED_QUALITIES:
        cfg["quality"] = str(new_values["quality"])
    if "cookie_mode" in new_values and new_values["cookie_mode"] in {"auto", "file", "browser", "none"}:
        cfg["cookie_mode"] = new_values["cookie_mode"]
    if "cookie_browser" in new_values and new_values["cookie_browser"] in ALLOWED_BROWSERS:
        cfg["cookie_browser"] = new_values["cookie_browser"]
    if "feed_limit" in new_values:
        try:
            cfg["feed_limit"] = max(6, min(60, int(new_values["feed_limit"])))
        except (TypeError, ValueError):
            pass
    if "search_limit" in new_values:
        try:
            cfg["search_limit"] = max(6, min(40, int(new_values["search_limit"])))
        except (TypeError, ValueError):
            pass
    if "window_maximized" in new_values:
        cfg["window_maximized"] = bool(new_values["window_maximized"])
    if "proxy" in new_values:
        cfg["proxy"] = validate_proxy(new_values["proxy"])
    if "ephemeral" in new_values:
        cfg["ephemeral"] = bool(new_values["ephemeral"])
    if "volume" in new_values:
        try:
            cfg["volume"] = max(0, min(150, int(round(float(new_values["volume"])))))
        except (TypeError, ValueError):
            pass
    if "speed" in new_values:
        try:
            cfg["speed"] = max(0.25, min(3.0, round(float(new_values["speed"]), 2)))
        except (TypeError, ValueError):
            pass
    if "sub_lang" in new_values:
        val = str(new_values["sub_lang"]).strip().lower()
        if val in ALLOWED_SUB_LANGS:
            cfg["sub_lang"] = val
    if "audio_norm" in new_values:
        cfg["audio_norm"] = bool(new_values["audio_norm"])

    with _config_lock:
        if cfg.get("ephemeral"):
            _runtime_config = dict(cfg)
        else:
            _runtime_config = None
            CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return cfg


def resolve_ytdlp_bin() -> str | None:
    local_bin = Path.home() / ".local" / "bin" / "yt-dlp"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    return shutil.which("yt-dlp")


def detect_active_firefox_profile() -> str | None:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            return None
        profiles_ini = Path(appdata) / "Mozilla" / "Firefox" / "profiles.ini"
    else:
        profiles_ini = Path.home() / ".mozilla" / "firefox" / "profiles.ini"
    if not profiles_ini.exists():
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(profiles_ini, encoding="utf-8")
    except Exception:
        return None
    for section in parser.sections():
        if section.startswith("Install") and parser.has_option(section, "Default"):
            rel = parser.get(section, "Default").strip()
            if rel and (profiles_ini.parent / rel).is_dir():
                if os.name == "nt":
                    norm = rel.replace("\\", "/")
                    if norm.lower().startswith("profiles/"):
                        return norm.split("/", 1)[1]
                return rel
    return None


def get_tool_version(cmd: str) -> str | None:
    if cmd == "yt-dlp" and HAS_INPROC_YTDLP:
        if yt_dlp is not None:
            return f"{yt_dlp.version.__version__} (in-memory)"
        return "in-memory (aquecendo…)"

    now = time.time()
    with _tool_cache_lock:
        cached = _tool_version_cache.get(cmd)
        if cached and (now - cached[0]) < 300 and cached[1] is not None:
            return cached[1]

    resolved = resolve_ytdlp_bin() if cmd == "yt-dlp" else shutil.which(cmd)
    if not resolved:
        return None
    try:
        res = subprocess.run(
            [resolved, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        first_line = (res.stdout or res.stderr).strip().splitlines()
        ver = first_line[0] if first_line else "instalado"
    except Exception:
        ver = "instalado"

    with _tool_cache_lock:
        _tool_version_cache[cmd] = (now, ver)
    return ver


def normalize_youtube_url(url: str) -> tuple[str, str, bool]:
    """Limpa parâmetros de rastreio, canoniza youtu.be/shorts e corrige Mixes RD."""
    url = (url or "").strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return url, "", False

    host = (parsed.hostname or "").lower()
    qs = parse_qs(parsed.query)
    list_id = (qs.get("list") or [""])[0].strip()
    video_id = (qs.get("v") or [""])[0].strip()
    time_param = (qs.get("t") or [""])[0].strip()
    index_param = (qs.get("index") or [""])[0].strip()

    if host == "youtu.be":
        cand = parsed.path.strip("/").split("/", 1)[0]
        if VIDEO_ID_RE.match(cand):
            video_id = cand
    else:
        m = SHORTS_PATH_RE.match(parsed.path or "")
        if m:
            video_id = m.group(1)

    if list_id:
        mix_match = MIX_LIST_RE.match(list_id)
        if mix_match and not video_id:
            video_id = mix_match.group(1)
        if video_id and VIDEO_ID_RE.match(video_id):
            params: dict[str, str] = {"v": video_id, "list": list_id}
            if index_param.isdigit():
                params["index"] = index_param
            if time_param:
                params["t"] = time_param
            return f"https://www.youtube.com/watch?{urlencode(params)}", video_id, True
        return f"https://www.youtube.com/playlist?{urlencode({'list': list_id})}", video_id, True

    if video_id and VIDEO_ID_RE.match(video_id):
        params = {"v": video_id}
        if time_param:
            params["t"] = time_param
        return f"https://www.youtube.com/watch?{urlencode(params)}", video_id, False

    # Fallback: remove tracking query params from any other YouTube URL
    clean_pairs: list[tuple[str, str]] = []
    for k, vals in qs.items():
        if k.lower() in TRACKING_PARAMS or k.lower().startswith("utm_"):
            continue
        for v in vals:
            clean_pairs.append((k, v))
    clean_query = urlencode(clean_pairs)
    rebuilt = urllib.parse.urlunparse((parsed.scheme or "https", parsed.netloc, parsed.path, "", clean_query, ""))
    return rebuilt, video_id, False


def is_allowed_youtube_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def is_allowed_thumb_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username or parsed.password or parsed.port is not None:
        return False
    host = (parsed.hostname or "").lower()
    return host in ALLOWED_THUMB_HOSTS


def make_thumb_proxy_url(video_id: str, raw_url: str = "") -> str:
    if video_id and VIDEO_ID_RE.match(video_id):
        return f"/api/thumb?id={video_id}"
    if raw_url and is_allowed_thumb_url(raw_url):
        encoded = base64.urlsafe_b64encode(raw_url.encode("utf-8")).decode("ascii").rstrip("=")
        return f"/api/thumb?u={encoded}"
    return ""


def build_cookie_args(cfg: dict[str, Any]) -> tuple[list[str], str]:
    mode = cfg.get("cookie_mode", "auto")
    browser = cfg.get("cookie_browser", "firefox")

    def browser_arg(name: str) -> tuple[list[str], str]:
        if name == "firefox":
            profile = detect_active_firefox_profile()
            if profile:
                return ["--cookies-from-browser", f"firefox:{profile}"], f"firefox ({profile})"
        return ["--cookies-from-browser", name], f"navegador ({name})"

    if mode == "none":
        return [], "sem cookies"
    if mode == "file":
        if COOKIES_FILE.exists():
            return ["--cookies", str(COOKIES_FILE)], "cookies.txt"
        return [], "cookies.txt não encontrado"
    if mode == "browser":
        return browser_arg(browser)

    if COOKIES_FILE.exists():
        return ["--cookies", str(COOKIES_FILE)], "cookies.txt"
    if browser in ALLOWED_BROWSERS:
        return browser_arg(browser)
    return [], "sem cookies"


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return ""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def pick_thumbnail(entry: dict[str, Any], video_id: str) -> str:
    if video_id and VIDEO_ID_RE.match(video_id):
        return make_thumb_proxy_url(video_id)
    thumbs = entry.get("thumbnails")
    if isinstance(thumbs, list) and thumbs:
        for t in thumbs:
            if not isinstance(t, dict) or not t.get("url"):
                continue
            width = t.get("width") or 0
            if 280 <= width <= 500 and is_allowed_thumb_url(str(t["url"])):
                return make_thumb_proxy_url("", str(t["url"]))
        for t in reversed(thumbs):
            if isinstance(t, dict) and t.get("url") and is_allowed_thumb_url(str(t["url"])):
                return make_thumb_proxy_url("", str(t["url"]))
    if entry.get("thumbnail") and is_allowed_thumb_url(str(entry["thumbnail"])):
        return make_thumb_proxy_url("", str(entry["thumbnail"]))
    return ""


class HTTPSConnectionPool:
    """Pool thread-safe de conexões HTTPS keep-alive reutilizáveis por host."""

    def __init__(self, max_per_host: int = 6, timeout: float = 10.0) -> None:
        self._max_per_host = max_per_host
        self._timeout = timeout
        self._lock = threading.Lock()
        self._pools: dict[str, queue.LifoQueue[http.client.HTTPSConnection]] = {}

    def _get_queue(self, host: str) -> queue.LifoQueue[http.client.HTTPSConnection]:
        with self._lock:
            q = self._pools.get(host)
            if q is None:
                q = queue.LifoQueue(maxsize=self._max_per_host)
                self._pools[host] = q
            return q

    def request(
        self,
        method: str,
        host: str,
        path: str,
        headers: dict[str, str],
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        q = self._get_queue(host)
        last_exc: Exception | None = None
        for attempt in range(2):
            conn: http.client.HTTPSConnection | None = None
            if attempt == 0:
                try:
                    conn = q.get_nowait()
                except queue.Empty:
                    conn = None
            if conn is None:
                conn = http.client.HTTPSConnection(host, timeout=self._timeout, context=SSL_CTX)
            try:
                if conn.sock is None:
                    conn.connect()
                    try:
                        conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    except OSError:
                        pass
                conn.request(method, path, body=body, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                status = resp.status
                if resp.will_close:
                    conn.close()
                else:
                    try:
                        q.put_nowait(conn)
                    except queue.Full:
                        conn.close()
                return status, resp_headers, raw
            except (OSError, http.client.HTTPException) as exc:
                last_exc = exc
                try:
                    conn.close()
                except Exception:
                    pass
                continue
        raise last_exc or OSError("Falha de conexão HTTPS")

    def clear(self) -> None:
        with self._lock:
            for q in self._pools.values():
                while True:
                    try:
                        conn = q.get_nowait()
                        conn.close()
                    except queue.Empty:
                        break
                    except Exception:
                        pass
            self._pools.clear()


_http_pool = HTTPSConnectionPool(max_per_host=6, timeout=10.0)


def http_fetch(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None = None,
    proxy: str = "",
) -> tuple[int, dict[str, str], bytes]:
    parsed = urlparse(url)
    if not proxy:
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        return _http_pool.request(method, parsed.hostname or "", path, headers, body)

    # Com proxy configurado (http/https/socks5/socks5h): usa requests se disponível (suporta socks5h), senão urllib
    try:
        import requests  # type: ignore

        r = requests.request(
            method,
            url,
            headers=headers,
            data=body,
            proxies={"http": proxy, "https": proxy},
            timeout=12,
        )
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content
    except Exception:
        if proxy.startswith(("http://", "https://")):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            with opener.open(req, timeout=12) as resp:
                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        raise


def fetch_thumbnail(thumb_id: str | None, thumb_u: str | None, proxy: str) -> tuple[int, str, bytes]:
    if thumb_id:
        if not VIDEO_ID_RE.match(thumb_id):
            return 400, "text/plain; charset=utf-8", b"ID invalido"
        cache_key = f"id:{thumb_id}"
        candidates = [
            f"https://i.ytimg.com/vi/{thumb_id}/mqdefault.jpg",
            f"https://i.ytimg.com/vi/{thumb_id}/hqdefault.jpg",
        ]
    elif thumb_u:
        try:
            pad = "=" * (-len(thumb_u) % 4)
            decoded = base64.urlsafe_b64decode((thumb_u + pad).encode("ascii")).decode("utf-8")
        except Exception:
            return 400, "text/plain; charset=utf-8", b"URL invalida"
        if not is_allowed_thumb_url(decoded):
            return 403, "text/plain; charset=utf-8", b"Host nao permitido"
        cache_key = f"u:{decoded}"
        candidates = [decoded]
    else:
        return 400, "text/plain; charset=utf-8", b"Parametro ausente"

    global _thumb_cache_bytes
    with _thumb_lock:
        hit = _thumb_cache.get(cache_key)
        if hit is not None:
            _thumb_cache.move_to_end(cache_key)
            return 200, hit[0], hit[1]
        ev = _thumb_inflight.get(cache_key)
        if ev is None:
            ev = threading.Event()
            _thumb_inflight[cache_key] = ev
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        ev.wait(timeout=10)
        with _thumb_lock:
            hit = _thumb_cache.get(cache_key)
            if hit is not None:
                _thumb_cache.move_to_end(cache_key)
                return 200, hit[0], hit[1]
        return 404, "text/plain; charset=utf-8", b"Thumbnail indisponivel"

    headers = {
        "User-Agent": THUMB_UA,
        "Accept": "image/jpeg,image/webp,image/*;q=0.8",
        "Connection": "keep-alive",
    }
    try:
        for url in candidates:
            try:
                status, resp_headers, raw = http_fetch("GET", url, headers, None, proxy)
                if status == 200 and raw and len(raw) <= 512 * 1024:
                    ctype = resp_headers.get("content-type", "image/jpeg").split(";", 1)[0].strip()
                    if not ctype.startswith("image/"):
                        continue
                    with _thumb_lock:
                        if cache_key not in _thumb_cache:
                            _thumb_cache[cache_key] = (ctype, raw)
                            _thumb_cache_bytes += len(raw)
                            while (
                                len(_thumb_cache) > THUMB_CACHE_MAX_ITEMS
                                or _thumb_cache_bytes > THUMB_CACHE_MAX_BYTES
                            ):
                                _, (_, evicted) = _thumb_cache.popitem(last=False)
                                _thumb_cache_bytes -= len(evicted)
                    return 200, ctype, raw
            except Exception:
                continue
        return 404, "text/plain; charset=utf-8", b"Thumbnail indisponivel"
    finally:
        with _thumb_lock:
            done_ev = _thumb_inflight.pop(cache_key, None)
            if done_ev:
                done_ev.set()


def _extract_text(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    if "simpleText" in obj and isinstance(obj["simpleText"], str):
        return obj["simpleText"].strip()
    if "content" in obj and isinstance(obj["content"], str):
        return obj["content"].strip()
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text", "")) for r in runs if isinstance(r, dict)).strip()
    return ""


def _walk_innertube_renderers(obj: Any, out: list[tuple[str, dict[str, Any]]]) -> None:
    if isinstance(obj, dict):
        for key in ("videoRenderer", "playlistRenderer", "lockupViewModel"):
            if key in obj and isinstance(obj[key], dict):
                out.append((key, obj[key]))
                return
        for v in obj.values():
            _walk_innertube_renderers(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _walk_innertube_renderers(item, out)


def innertube_search(query: str, limit: int, proxy: str = "") -> dict[str, Any]:
    """Busca anônima ultra-rápida via InnerTube keep-alive TLS + gzip (~500-850 ms)."""
    payload = json.dumps(
        {
            "context": {
                "client": {
                    "hl": "pt",
                    "gl": "BR",
                    "clientName": "WEB",
                    "clientVersion": "2.20261215.01.00",
                }
            },
            "query": query,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": CLEAN_UA,
        "Connection": "keep-alive",
    }
    status, resp_headers, raw = http_fetch(
        "POST",
        "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
        headers,
        payload,
        proxy,
    )
    if status != 200:
        raise RuntimeError(f"InnerTube HTTP {status}")
    if resp_headers.get("content-encoding", "").lower() == "gzip":
        raw = gzip.decompress(raw)
    data = json.loads(raw.decode("utf-8"))

    renderers: list[tuple[str, dict[str, Any]]] = []
    _walk_innertube_renderers(data, renderers)

    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    for kind, r in renderers:
        if len(items) >= limit:
            break
        if kind == "videoRenderer":
            vid = str(r.get("videoId") or "").strip()
            if not VIDEO_ID_RE.match(vid) or vid in seen:
                continue
            title = _extract_text(r.get("title"))
            if not title:
                continue
            seen.add(vid)
            channel = (
                _extract_text(r.get("ownerText"))
                or _extract_text(r.get("longBylineText"))
                or _extract_text(r.get("shortBylineText"))
            )
            dur = _extract_text(r.get("lengthText"))
            is_live = False
            if not dur:
                for badge in r.get("badges") or []:
                    b = badge.get("metadataBadgeRenderer") if isinstance(badge, dict) else None
                    if isinstance(b, dict) and (
                        "LIVE" in str(b.get("style", "")).upper()
                        or "LIVE" in str(b.get("label", "")).upper()
                        or "AO VIVO" in str(b.get("label", "")).upper()
                    ):
                        is_live = True
                        break
                for ov in r.get("thumbnailOverlays") or []:
                    tr = ov.get("thumbnailOverlayTimeStatusRenderer") if isinstance(ov, dict) else None
                    if isinstance(tr, dict) and str(tr.get("style", "")).upper() == "LIVE":
                        is_live = True
                        break
            items.append(
                {
                    "id": vid,
                    "title": title,
                    "channel": channel,
                    "duration": "AO VIVO" if is_live else dur,
                    "thumbnail": make_thumb_proxy_url(vid),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "is_live": is_live,
                    "is_playlist": False,
                    "view_count": None,
                }
            )
        elif kind == "playlistRenderer":
            pid = str(r.get("playlistId") or "").strip()
            if not pid or pid in seen:
                continue
            title = _extract_text(r.get("title"))
            if not title:
                continue
            seen.add(pid)
            channel = _extract_text(r.get("shortBylineText")) or _extract_text(r.get("longBylineText"))
            raw_url = f"https://www.youtube.com/playlist?list={pid}"
            norm_url, seed_vid, _ = normalize_youtube_url(raw_url)
            thumb_raw = ""
            thumbs = (r.get("thumbnails") or [{}])[0].get("thumbnails") if isinstance(r.get("thumbnails"), list) and r.get("thumbnails") else []
            if isinstance(thumbs, list) and thumbs:
                thumb_raw = str(thumbs[-1].get("url") or "")
            items.append(
                {
                    "id": seed_vid or pid,
                    "title": title,
                    "channel": channel,
                    "duration": "PLAYLIST",
                    "thumbnail": make_thumb_proxy_url(seed_vid, thumb_raw),
                    "url": norm_url,
                    "is_live": False,
                    "is_playlist": True,
                    "view_count": None,
                }
            )
        elif kind == "lockupViewModel":
            if str(r.get("contentType", "")) != "LOCKUP_CONTENT_TYPE_PLAYLIST":
                continue
            pid = str(r.get("contentId") or "").strip()
            if not pid or pid in seen:
                continue
            meta = r.get("metadata", {}).get("lockupMetadataViewModel", {})
            title = _extract_text(meta.get("title"))
            if not title:
                continue
            seen.add(pid)
            raw_url = f"https://www.youtube.com/playlist?list={pid}"
            norm_url, seed_vid, _ = normalize_youtube_url(raw_url)
            thumb_raw = ""
            sources = (
                r.get("contentImage", {})
                .get("collectionThumbnailViewModel", {})
                .get("primaryThumbnail", {})
                .get("thumbnailViewModel", {})
                .get("image", {})
                .get("sources", [])
            )
            if isinstance(sources, list) and sources:
                thumb_raw = str(sources[-1].get("url") or "")
            items.append(
                {
                    "id": seed_vid or pid,
                    "title": title,
                    "channel": "",
                    "duration": "PLAYLIST",
                    "thumbnail": make_thumb_proxy_url(seed_vid, thumb_raw),
                    "url": norm_url,
                    "is_live": False,
                    "is_playlist": True,
                    "view_count": None,
                }
            )

    if not items:
        raise RuntimeError("InnerTube retornou 0 resultados")

    return {
        "ok": True,
        "items": items,
        "cookie_source": "anônimo",
        "engine": "InnerTube",
        "fetched_at": int(time.time()),
    }


def normalize_entries(raw: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    entries = raw.get("entries")
    if entries is None and raw.get("id") and raw.get("title"):
        entries = [raw]
    elif entries is None:
        entries = []

    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get("id") or "")
        url = str(entry.get("url") or entry.get("webpage_url") or "")
        if not url and VIDEO_ID_RE.match(vid):
            url = f"https://www.youtube.com/watch?v={vid}"
        elif url and not url.startswith("http"):
            if VIDEO_ID_RE.match(vid):
                url = f"https://www.youtube.com/watch?v={vid}"
            else:
                continue

        if not entry.get("title") or not is_allowed_youtube_url(url):
            continue

        url, seed_vid, is_playlist = normalize_youtube_url(url)
        if not vid and seed_vid:
            vid = seed_vid

        thumb_vid = seed_vid if (is_playlist and seed_vid) else vid
        dedup_key = vid or url
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        live_status = entry.get("live_status") or ""
        is_live = live_status == "is_live" or entry.get("is_live") is True
        badge = "AO VIVO" if is_live else ("PLAYLIST" if is_playlist else format_duration(entry.get("duration")))

        items.append(
            {
                "id": thumb_vid,
                "title": str(entry.get("title", "")).strip(),
                "channel": str(entry.get("channel") or entry.get("uploader") or "").strip(),
                "duration": badge,
                "thumbnail": pick_thumbnail(entry, thumb_vid),
                "url": url,
                "is_live": is_live,
                "is_playlist": is_playlist,
                "view_count": entry.get("view_count"),
            }
        )
        if len(items) >= limit:
            break

    return items


class _SilentYdlLogger:
    def __init__(self) -> None:
        self.last_error = ""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        self.last_error = str(msg).strip()


def _checkout_ydl(pool_key: tuple[Any, ...], cli_args: list[str], extra_opts: dict[str, Any]) -> tuple[Any, _SilentYdlLogger]:
    with _ydl_pool_lock:
        q = _ydl_pools.get(pool_key)
        if q is None:
            q = queue.LifoQueue(maxsize=3)
            _ydl_pools[pool_key] = q
    try:
        ydl = q.get_nowait()
        logger = _SilentYdlLogger()
        ydl.params["logger"] = logger
        return ydl, logger
    except queue.Empty:
        mod = _get_ytdlp()
        parsed = mod.parse_options(cli_args)
        opts = dict(parsed.ydl_opts)
        logger = _SilentYdlLogger()
        opts.update(
            {
                "quiet": True,
                "no_warnings": True,
                "noprogress": True,
                "cachedir": False,
                "ignoreconfig": True,
                "mark_watched": False,
                "no_color": True,
                "logger": logger,
            }
        )
        opts.update(extra_opts)
        return mod.YoutubeDL(opts), logger


def _checkin_ydl(pool_key: tuple[Any, ...], ydl: Any) -> None:
    with _ydl_pool_lock:
        q = _ydl_pools.get(pool_key)
    if q is None:
        try:
            ydl.close()
        except Exception:
            pass
        return
    try:
        q.put_nowait(ydl)
    except queue.Full:
        try:
            ydl.close()
        except Exception:
            pass


def _clear_ydl_pools() -> None:
    with _ydl_pool_lock:
        for q in _ydl_pools.values():
            while True:
                try:
                    ydl = q.get_nowait()
                    ydl.close()
                except queue.Empty:
                    break
                except Exception:
                    pass
        _ydl_pools.clear()


def run_ytdlp_list(
    target_url: str,
    limit: int,
    use_cookies: bool,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    proxy = str(cfg.get("proxy") or "").strip()
    cookie_args: list[str] = []
    cookie_source = "não usado"
    if use_cookies:
        cookie_args, cookie_source = build_cookie_args(cfg)

    base_args = [
        "--flat-playlist",
        "--no-warnings",
        "--quiet",
        "--no-cache-dir",
        "--ignore-config",
        "--no-mark-watched",
        "--playlist-end",
        str(limit),
    ]
    if proxy:
        base_args.extend(["--proxy", proxy])
    base_args.extend(cookie_args)

    if HAS_INPROC_YTDLP and _get_ytdlp() is not None:
        pool_key = ("list", tuple(cookie_args), proxy, limit)
        ydl = None
        logger = _SilentYdlLogger()
        try:
            ydl, logger = _checkout_ydl(
                pool_key,
                base_args,
                {"extract_flat": "in_playlist", "skip_download": True},
            )
            info = ydl.extract_info(target_url, download=False, process=True)
            _checkin_ydl(pool_key, ydl)
            ydl = None
            if not isinstance(info, dict):
                return {
                    "ok": False,
                    "error": logger.last_error or "Resposta vazia do yt-dlp.",
                    "items": [],
                    "cookie_source": cookie_source,
                }
            items = normalize_entries(info, limit)
            return {
                "ok": True,
                "items": items,
                "cookie_source": cookie_source,
                "engine": "yt-dlp RAM",
                "fetched_at": int(time.time()),
            }
        except Exception as exc:
            if ydl is not None:
                try:
                    ydl.close()
                except Exception:
                    pass
            msg = logger.last_error or str(exc)
            short_err = "\n".join(msg.strip().splitlines()[-4:])
            return {
                "ok": False,
                "error": short_err or "Erro ao consultar yt-dlp em memória.",
                "items": [],
                "cookie_source": cookie_source,
            }

    ytdlp_bin = resolve_ytdlp_bin()
    if not ytdlp_bin:
        return {
            "ok": False,
            "error": "yt-dlp não está instalado (Linux: sudo apt install -y mpv yt-dlp | Windows: winget install yt-dlp.yt-dlp).",
            "items": [],
        }

    cmd = [ytdlp_bin, "--dump-single-json", *base_args, target_url]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": "yt-dlp demorou demais para responder (timeout de 60s).",
            "items": [],
            "cookie_source": cookie_source,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Falha ao executar yt-dlp: {exc}",
            "items": [],
            "cookie_source": cookie_source,
        }

    if res.returncode != 0:
        err = (res.stderr or res.stdout or "Erro desconhecido do yt-dlp.").strip()
        return {
            "ok": False,
            "error": "\n".join(err.splitlines()[-4:]),
            "items": [],
            "cookie_source": cookie_source,
        }

    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "error": "Não foi possível ler a resposta JSON do yt-dlp.",
            "items": [],
            "cookie_source": cookie_source,
        }

    return {
        "ok": True,
        "items": normalize_entries(data, limit),
        "cookie_source": cookie_source,
        "engine": "yt-dlp CLI",
        "fetched_at": int(time.time()),
    }


def cached_fetch(
    cache_key: str,
    force_refresh: bool,
    ttl: int,
    fetcher,
    stale_ttl: int = 3600,
) -> dict[str, Any]:
    now = time.time()
    trigger_bg = False

    with _cache_lock:
        hit = _cache.get(cache_key)
        if hit and not force_refresh:
            age = now - hit[0]
            if age < ttl:
                payload = dict(hit[1])
                payload["cached"] = True
                payload["stale"] = False
                return payload
            if age < stale_ttl:
                if cache_key not in _inflight:
                    _inflight[cache_key] = threading.Event()
                    trigger_bg = True
                payload = dict(hit[1])
                payload["cached"] = True
                payload["stale"] = True
                if trigger_bg:
                    def _bg_refresh() -> None:
                        try:
                            res = fetcher()
                            if res.get("ok"):
                                with _cache_lock:
                                    _cache[cache_key] = (time.time(), res)
                        finally:
                            with _cache_lock:
                                ev = _inflight.pop(cache_key, None)
                                if ev:
                                    ev.set()

                    threading.Thread(target=_bg_refresh, daemon=True).start()
                return payload

        wait_ev = _inflight.get(cache_key)
        if wait_ev is None:
            wait_ev = threading.Event()
            _inflight[cache_key] = wait_ev
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        wait_ev.wait(timeout=45)
        with _cache_lock:
            hit = _cache.get(cache_key)
            if hit:
                payload = dict(hit[1])
                payload["cached"] = True
                payload["stale"] = False
                return payload

    try:
        result = fetcher()
        if result.get("ok"):
            with _cache_lock:
                if len(_cache) >= 40 and cache_key not in _cache:
                    oldest_key = min(_cache, key=lambda k: _cache[k][0])
                    _cache.pop(oldest_key, None)
                _cache[cache_key] = (time.time(), result)
        result["cached"] = False
        result["stale"] = False
        return result
    finally:
        with _cache_lock:
            ev = _inflight.pop(cache_key, None)
            if ev:
                ev.set()


def _format_selector(mode: str, quality: str) -> str:
    if mode == "audio":
        return "bestaudio[protocol^=m3u8]/234/233/bestaudio/best"
    # Prioriza H.264/VP9 (decodificação 100% por hardware em GPUs Vega/Intel/notebooks) com fallback completo para AV1
    return (
        f"bestvideo[height<={quality}][vcodec!^=av01][protocol^=m3u8]+bestaudio[protocol^=m3u8]"
        f"/best[height<={quality}][vcodec!^=av01][protocol^=m3u8]"
        f"/bestvideo[height<={quality}][protocol^=m3u8]+bestaudio[protocol^=m3u8]"
        f"/best[height<={quality}][protocol^=m3u8]"
        f"/bestvideo[height<={quality}][vcodec!^=av01]+bestaudio"
        f"/bestvideo[height<={quality}]+bestaudio"
        f"/best[height<={quality}]/best"
    )


def _pick_subtitles(info: dict[str, Any]) -> dict[str, str]:
    """Seleciona URLs de legendas (manuais preferidas, automáticas como fallback) para PT e EN."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    pref_exts = ("vtt", "srt", "ttml", "srv3")

    def find_lang(preferred_keys: tuple[str, ...], prefix: str) -> str:
        for source in (manual, auto):
            if not isinstance(source, dict):
                continue
            cand_keys: list[str] = [k for k in preferred_keys if k in source]
            for k in source.keys():
                if k not in cand_keys and str(k).lower().startswith(prefix):
                    cand_keys.append(k)
            for key in cand_keys:
                tracks = source.get(key)
                if not isinstance(tracks, list):
                    continue
                for ext in pref_exts:
                    for tr in tracks:
                        if isinstance(tr, dict) and tr.get("ext") == ext:
                            u = str(tr.get("url") or "")
                            if u.startswith("https://"):
                                return u
        return ""

    out: dict[str, str] = {}
    pt_url = find_lang(("pt-BR", "pt", "pt-PT"), "pt")
    en_url = find_lang(("en", "en-US", "en-GB", "en-orig"), "en")
    if pt_url:
        out["pt"] = pt_url
    if en_url:
        out["en"] = en_url
    return out


def load_favorites() -> list[dict[str, Any]]:
    with _fav_lock:
        if _runtime_favorites is not None:
            return list(_runtime_favorites)
        if FAVORITES_FILE.exists():
            try:
                raw = json.loads(FAVORITES_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [x for x in raw if isinstance(x, dict) and x.get("url")]
            except (OSError, json.JSONDecodeError):
                pass
        return []


def toggle_favorite(raw_item: dict[str, Any]) -> tuple[bool, int]:
    global _runtime_favorites
    url = str(raw_item.get("url") or "").strip()
    if not is_allowed_youtube_url(url):
        raise ValueError("URL inválida para favorito.")
    norm_url, vid, is_playlist = normalize_youtube_url(url)
    raw_thumb = str(raw_item.get("thumbnail") or "").strip()
    if vid and VIDEO_ID_RE.match(vid):
        thumb = make_thumb_proxy_url(vid)
    elif raw_thumb.startswith("/api/thumb?"):
        thumb = raw_thumb
    else:
        thumb = ""

    clean_item = {
        "id": vid or str(raw_item.get("id") or ""),
        "title": str(raw_item.get("title") or "Vídeo do YouTube").strip()[:200],
        "channel": str(raw_item.get("channel") or "").strip()[:120],
        "duration": str(raw_item.get("duration") or "").strip()[:32],
        "thumbnail": thumb,
        "url": norm_url,
        "is_live": bool(raw_item.get("is_live")),
        "is_playlist": is_playlist,
        "saved_at": int(time.time()),
    }

    cfg = load_config()
    with _fav_lock:
        if _runtime_favorites is not None:
            items = list(_runtime_favorites)
        elif FAVORITES_FILE.exists():
            try:
                loaded = json.loads(FAVORITES_FILE.read_text(encoding="utf-8"))
                items = [x for x in loaded if isinstance(x, dict) and x.get("url")] if isinstance(loaded, list) else []
            except (OSError, json.JSONDecodeError):
                items = []
        else:
            items = []

        existing_idx = next((i for i, it in enumerate(items) if it.get("url") == norm_url), None)
        if existing_idx is not None:
            items.pop(existing_idx)
            saved = False
        else:
            items.insert(0, clean_item)
            items = items[:500]
            saved = True

        if cfg.get("ephemeral"):
            _runtime_favorites = items
        else:
            _runtime_favorites = None
            FAVORITES_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return saved, len(items)


def _downloads_base_path() -> Path:
    dl_home = Path.home() / "Downloads"
    return (dl_home if dl_home.is_dir() else (BASE_DIR / "downloads")) / "YT-Lite"


def get_downloads_dir() -> Path:
    target = _downloads_base_path()
    target.mkdir(parents=True, exist_ok=True)
    return target


def start_download(url: str, kind: str, quality: str) -> dict[str, Any]:
    if not is_allowed_youtube_url(url):
        raise ValueError("URL inválida (apenas links do YouTube são permitidos).")
    kind = kind.strip().lower()
    if kind not in {"mp3", "mp4"}:
        raise ValueError("Formato inválido (use mp3 ou mp4).")
    if quality not in ALLOWED_QUALITIES:
        quality = "720"

    norm_url, vid, _ = normalize_youtube_url(url)
    dl_dir = get_downloads_dir()
    job_id = secrets.token_hex(6)
    job: dict[str, Any] = {
        "id": job_id,
        "url": norm_url,
        "kind": kind,
        "status": "running",
        "percent": 0,
        "title": vid or "Preparando…",
        "file": "",
        "error": "",
    }
    with _dl_lock:
        _downloads[job_id] = job
        while len(_downloads) > 20:
            evict_key = next((k for k, v in _downloads.items() if v.get("status") != "running"), next(iter(_downloads)))
            _downloads.pop(evict_key, None)

    def _worker() -> None:
        cfg = load_config()
        proxy = str(cfg.get("proxy") or "").strip()
        ffmpeg_bin = shutil.which("ffmpeg")
        outtmpl = str(dl_dir / "%(title).110B [%(id)s].%(ext)s")

        def _hook(d: dict[str, Any]) -> None:
            info_d = d.get("info_dict") or {}
            t = str(info_d.get("title") or "").strip()
            fn = str(d.get("filename") or "").strip()
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = int(min(99, max(0, (done / total) * 100))) if total else 0
            with _dl_lock:
                rec = _downloads.get(job_id)
                if rec:
                    if t:
                        rec["title"] = t[:120]
                    if fn:
                        rec["file"] = Path(fn).name
                    if d.get("status") == "downloading" and pct > rec["percent"]:
                        rec["percent"] = pct

        mod = _get_ytdlp() if HAS_INPROC_YTDLP else None
        if mod is not None:
            logger = _SilentYdlLogger()
            opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "noprogress": True,
                "cachedir": False,
                "ignoreconfig": True,
                "mark_watched": False,
                "noplaylist": True,
                "windowsfilenames": True,
                "outtmpl": outtmpl,
                "progress_hooks": [_hook],
                "logger": logger,
            }
            if proxy:
                opts["proxy"] = proxy
            if ffmpeg_bin:
                opts["ffmpeg_location"] = str(Path(ffmpeg_bin).parent)
            if kind == "mp3":
                opts["format"] = "bestaudio/best"
                if ffmpeg_bin:
                    opts["postprocessors"] = [
                        {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
                    ]
            else:
                opts["format"] = (
                    f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]"
                    f"/bestvideo[height<={quality}]+bestaudio"
                    f"/best[height<={quality}]/best"
                )
                if ffmpeg_bin:
                    opts["merge_output_format"] = "mp4"
            try:
                with mod.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(norm_url, download=True)
                final_title = str((info or {}).get("title") or "").strip()
                with _dl_lock:
                    rec = _downloads.get(job_id)
                    if rec:
                        if final_title:
                            rec["title"] = final_title[:120]
                        if kind == "mp3" and ffmpeg_bin and rec["file"] and not rec["file"].lower().endswith(".mp3"):
                            rec["file"] = str(Path(rec["file"]).with_suffix(".mp3"))
                        rec["percent"] = 100
                        rec["status"] = "done"
                return
            except Exception as exc:
                msg = logger.last_error or str(exc)
                with _dl_lock:
                    rec = _downloads.get(job_id)
                    if rec:
                        rec["status"] = "error"
                        rec["error"] = msg[:180]
                return

        # Fallback CLI se yt_dlp in-process não estiver disponível
        ytdlp_bin = resolve_ytdlp_bin()
        if not ytdlp_bin:
            with _dl_lock:
                rec = _downloads.get(job_id)
                if rec:
                    rec["status"] = "error"
                    rec["error"] = "yt-dlp não encontrado."
            return
        cmd = [ytdlp_bin, "--no-cache-dir", "--ignore-config", "--no-mark-watched", "--no-playlist", "--windows-filenames", "-o", outtmpl]
        if proxy:
            cmd.extend(["--proxy", proxy])
        if kind == "mp3":
            cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "192K"])
        else:
            cmd.extend(["-f", f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]/best", "--merge-output-format", "mp4"])
        cmd.append(norm_url)
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
            with _dl_lock:
                rec = _downloads.get(job_id)
                if rec:
                    if res.returncode == 0:
                        rec["percent"] = 100
                        rec["status"] = "done"
                    else:
                        rec["status"] = "error"
                        rec["error"] = (res.stderr or res.stdout or "Erro no download")[-180:]
        except Exception as exc:
            with _dl_lock:
                rec = _downloads.get(job_id)
                if rec:
                    rec["status"] = "error"
                    rec["error"] = str(exc)[:180]

    _dl_executor.submit(_worker)
    return {"ok": True, "job": dict(job), "dir": str(dl_dir)}


def _stream_expiry_ts(play_url: str, now: float) -> float:
    """Calcula expiração segura do stream em RAM (até 30 min, respeitando parâmetro expire= do YouTube)."""
    try:
        exp_raw = (parse_qs(urlparse(play_url).query).get("expire") or [""])[0]
        if exp_raw.isdigit():
            exp_ts = float(int(exp_raw))
            if exp_ts > now + 360:
                return min(now + 1800.0, exp_ts - 300.0)
    except Exception:
        pass
    return now + 900.0


def resolve_stream(url: str, mode: str, quality: str, proxy: str = "") -> dict[str, Any] | None:
    """Resolve URL direta de mídia in-process via pool unificado yt_dlp (reutiliza base.js + TLS em RAM)."""
    if not HAS_INPROC_YTDLP or _get_ytdlp() is None:
        return None
    norm_url, _, is_playlist = normalize_youtube_url(url)
    if is_playlist or not is_allowed_youtube_url(norm_url):
        return None

    key = (norm_url, mode, quality, proxy)
    now = time.time()
    with _stream_lock:
        hit = _stream_cache.get(key)
        if hit and now < hit[0]:
            return dict(hit[1])
        ev = _stream_inflight.get(key)
        if ev is None:
            ev = threading.Event()
            _stream_inflight[key] = ev
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        ev.wait(timeout=20)
        with _stream_lock:
            hit = _stream_cache.get(key)
            return dict(hit[1]) if hit and time.time() < hit[0] else None

    fmt = _format_selector(mode, quality)
    cli_args = ["--no-cache-dir", "--ignore-config", "--no-mark-watched", "--no-playlist"]
    if proxy:
        cli_args.extend(["--proxy", proxy])
    # Pool unificado por proxy: compartilha _player_cache (base.js) e sessões TLS entre todas as qualidades/áudio!
    pool_key = ("stream", proxy)
    ydl = None
    try:
        ydl, _ = _checkout_ydl(pool_key, cli_args, {"skip_download": True, "format": fmt})
        ydl.params["format"] = fmt
        ydl.format_selector = ydl.build_format_selector(fmt)
        info = ydl.extract_info(norm_url, download=False)
        _checkin_ydl(pool_key, ydl)
        ydl = None
        if not isinstance(info, dict):
            return None

        title = str(info.get("title") or "YT-Lite").strip()
        req_fmts = info.get("requested_formats")
        play_url = ""
        audio_url = ""
        if isinstance(req_fmts, list) and len(req_fmts) >= 2:
            v_url = str(req_fmts[0].get("url") or "")
            a_url = str(req_fmts[1].get("url") or "")
            if v_url and a_url:
                if os.name == "nt" and ";" not in a_url:
                    play_url = v_url
                    audio_url = a_url
                else:
                    return None
        elif info.get("url"):
            play_url = str(info["url"])

        if not play_url:
            return None

        resolved = {
            "play_url": play_url,
            "audio_url": audio_url,
            "title": title,
            "subs": _pick_subtitles(info),
        }
        exp_ts = _stream_expiry_ts(play_url, time.time())
        with _stream_lock:
            if len(_stream_cache) >= 80:
                oldest = min(_stream_cache, key=lambda k: _stream_cache[k][0])
                _stream_cache.pop(oldest, None)
            _stream_cache[key] = (exp_ts, resolved)
        return dict(resolved)
    except Exception:
        if ydl is not None:
            try:
                ydl.close()
            except Exception:
                pass
        return None
    finally:
        with _stream_lock:
            done_ev = _stream_inflight.pop(key, None)
            if done_ev:
                done_ev.set()


def _prefetch_loop() -> None:
    global _prefetch_pending, _prefetch_running
    while True:
        with _prefetch_lock:
            job = _prefetch_pending
            _prefetch_pending = None
            if job is None:
                _prefetch_running = False
                return
        norm_url, mode, quality, proxy = job
        try:
            resolve_stream(norm_url, mode, quality, proxy)
        except Exception:
            pass


def schedule_prefetch(url: str, mode: str, quality: str) -> None:
    """Latest-Intent-Wins: no máximo 1 prefetch em curso; passar o mouse por vários cards não acumula fila."""
    global _prefetch_pending, _prefetch_running
    if not HAS_INPROC_YTDLP:
        return
    norm_url, _, is_playlist = normalize_youtube_url(url)
    if is_playlist or not is_allowed_youtube_url(norm_url):
        return
    cfg = load_config()
    proxy = str(cfg.get("proxy") or "")
    key = (norm_url, mode, quality, proxy)
    with _stream_lock:
        hit = _stream_cache.get(key)
        if hit and time.time() < hit[0]:
            return
        if key in _stream_inflight:
            return
    with _prefetch_lock:
        _prefetch_pending = key
        if not _prefetch_running:
            _prefetch_running = True
            threading.Thread(target=_prefetch_loop, daemon=True, name="ytlite-prefetch").start()


class MpvController:
    """Gerenciador thread-safe de instância única do mpv com controle via IPC (Named Pipe / Unix Socket)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[Any] | None = None
        self._pip_active = False
        self._current_subs: dict[str, str] = {}
        self._play_gen = 0
        self._sleep_timer: threading.Timer | None = None
        self._sleep_deadline: float | None = None
        if os.name == "nt":
            self.pipe_path = rf"\\.\pipe\ytlite-mpv-{os.getpid()}-{PIPE_SECRET}"
        else:
            runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
            self.pipe_path = str(Path(runtime_dir) / f"ytlite-mpv-{os.getuid()}-{os.getpid()}-{PIPE_SECRET}.sock")

    def _cancel_sleep_locked(self) -> None:
        if self._sleep_timer is not None:
            self._sleep_timer.cancel()
            self._sleep_timer = None
        self._sleep_deadline = None

    def _on_sleep_fire(self) -> None:
        with self._lock:
            self._sleep_timer = None
            self._sleep_deadline = None
            if self._is_alive():
                self._ipc_exchange(["show-text", "🌙 Sleep Timer: encerrando…", 1000], 98)
        self.stop()

    def set_sleep_timer(self, minutes: int) -> int:
        with self._lock:
            self._cancel_sleep_locked()
            if minutes <= 0:
                if self._is_alive():
                    self._ipc_exchange(["show-text", "🌙 Sleep Timer: cancelado", 1400], 96)
                return 0
            clamped = max(1, min(360, int(minutes)))
            secs = clamped * 60
            self._sleep_deadline = time.time() + secs
            t = threading.Timer(secs, self._on_sleep_fire)
            t.daemon = True
            t.start()
            self._sleep_timer = t
            if self._is_alive():
                self._ipc_exchange(["show-text", f"🌙 Sleep Timer: {clamped} min", 1500], 97)
            return secs

    def get_sleep_remaining(self) -> int:
        with self._lock:
            if self._sleep_deadline is None:
                return 0
            return max(0, int(round(self._sleep_deadline - time.time())))

    def _apply_sub_async(self, gen: int, lang: str, subs: dict[str, str]) -> None:
        sub_url = subs.get(lang) or subs.get("pt" if lang == "en" else "en")
        actual_lang = lang if subs.get(lang) else ("pt" if subs.get("pt") else ("en" if subs.get("en") else ""))
        for _ in range(25):
            time.sleep(0.14)
            with self._lock:
                if gen != self._play_gen or not self._is_alive():
                    return
                ping = self._ipc_exchange(["get_property", "mpv-version"], 59)
                if ping and ping.get("error") == "success":
                    if sub_url:
                        self._ipc_exchange(["sub-remove"], 60)
                        self._ipc_exchange(["sub-add", sub_url, "select", f"YouTube ({actual_lang.upper()})", actual_lang], 61)
                    self._ipc_exchange(["set_property", "sub-visibility", True], 62)
                    return

    def _is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _ipc_batch(self, commands: list[tuple[list[Any], int]]) -> dict[int, dict[str, Any]]:
        """Executa múltiplos comandos IPC abrindo o Named Pipe / Unix Socket apenas UMA vez."""
        if not commands:
            return {}
        results: dict[int, dict[str, Any]] = {}
        if os.name == "nt":
            try:
                with open(self.pipe_path, "r+b", buffering=0) as f:
                    for cmd, req_id in commands:
                        payload = (json.dumps({"command": cmd, "request_id": req_id}) + "\n").encode("utf-8")
                        f.write(payload)
                        for _ in range(30):
                            line = f.readline()
                            if not line:
                                break
                            try:
                                msg = json.loads(line.decode("utf-8", "replace"))
                            except json.JSONDecodeError:
                                continue
                            if msg.get("request_id") == req_id:
                                results[req_id] = msg
                                break
            except OSError:
                return results
            return results

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        try:
            sock.connect(self.pipe_path)
            buf = b""
            for cmd, req_id in commands:
                payload = (json.dumps({"command": cmd, "request_id": req_id}) + "\n").encode("utf-8")
                sock.sendall(payload)
                found = False
                for _ in range(30):
                    while b"\n" in buf:
                        raw_line, buf = buf.split(b"\n", 1)
                        try:
                            msg = json.loads(raw_line.decode("utf-8", "replace"))
                        except json.JSONDecodeError:
                            continue
                        if msg.get("request_id") == req_id:
                            results[req_id] = msg
                            found = True
                            break
                    if found:
                        break
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
        except OSError:
            return results
        finally:
            try:
                sock.close()
            except Exception:
                pass
        return results

    def _ipc_exchange(self, command: list[Any], req_id: int) -> dict[str, Any] | None:
        return self._ipc_batch([(command, req_id)]).get(req_id)

    def _send_loadfile(self, play_url: str, mode: str, mpv_action: str, opts: dict[str, str]) -> bool:
        batch: list[tuple[list[Any], int]] = []
        if mpv_action == "replace":
            batch.append((["set_property", "vid", "no" if mode == "audio" else "auto"], 10))
            batch.append((["set_property", "pause", False], 11))
        # mpv 0.38+ / 0.42.0 exige 5 argumentos: ["loadfile", url, flags, index, options]
        batch.append((["loadfile", play_url, mpv_action, -1, opts], 12))
        res = self._ipc_batch(batch)
        resp = res.get(12)
        if resp and resp.get("error") == "success":
            return True
        # Fallback para mpv < 0.38 (Ubuntu/Debian antigos): 4 argumentos
        resp_old = self._ipc_exchange(["loadfile", play_url, mpv_action, opts], 13)
        return bool(resp_old and resp_old.get("error") == "success")

    def play(self, url: str, mode: str, quality: str, action: str = "replace") -> tuple[bool, str]:
        if not shutil.which("mpv"):
            return (
                False,
                "mpv não está instalado (Linux: sudo apt install -y mpv yt-dlp | Windows: winget install mpv-player.mpv-CI.MSVC).",
            )
        if not is_allowed_youtube_url(url):
            return False, "URL inválida (apenas links do YouTube são permitidos)."
        if quality not in ALLOWED_QUALITIES:
            quality = "720"

        norm_url, _, is_playlist = normalize_youtube_url(url)
        cfg = load_config()
        proxy = str(cfg.get("proxy") or "").strip()
        mpv_action = "append-play" if action == "append" else "replace"

        # Resolve stream direto em RAM (instantâneo se já houve hover prefetch!)
        resolved = None if is_playlist else resolve_stream(norm_url, mode, quality, proxy)
        play_url = resolved["play_url"] if resolved else norm_url
        audio_url = resolved["audio_url"] if resolved else ""
        title = resolved["title"] if resolved else ("YT-Lite (Áudio)" if mode == "audio" else "YT-Lite")

        ipc_opts: dict[str, str] = {"force-media-title": title}
        if audio_url:
            ipc_opts["audio-file"] = audio_url
        if not resolved:
            ipc_opts["ytdl-format"] = _format_selector(mode, quality)

        sub_lang = str(cfg.get("sub_lang") or "off").lower()
        gen = 0
        subs_map = dict(resolved.get("subs") or {}) if resolved else {}

        with self._lock:
            if mpv_action == "replace":
                self._play_gen += 1
                gen = self._play_gen
                self._current_subs = subs_map

            if self._is_alive():
                if self._send_loadfile(play_url, mode, mpv_action, ipc_opts):
                    if mpv_action == "replace" and sub_lang in {"pt", "en"} and subs_map:
                        threading.Thread(
                            target=self._apply_sub_async, args=(gen, sub_lang, subs_map), daemon=True
                        ).start()
                    if mpv_action == "append-play":
                        return True, "Adicionado à fila do mpv!"
                    return True, "Reproduzindo no mpv…"

            # Spawna nova instância única zero-rastro do mpv
            self._pip_active = False
            if os.name != "nt":
                try:
                    Path(self.pipe_path).unlink(missing_ok=True)
                except OSError:
                    pass

            vol = max(0, min(150, int(cfg.get("volume", 100))))
            spd = max(0.25, min(3.0, round(float(cfg.get("speed", 1.0)), 2)))
            cmd = [
                "mpv",
                "--no-config",
                "--save-position-on-quit=no",
                "--resume-playback=no",
                "--write-filename-in-watch-later-config=no",
                "--hwdec=auto-safe",
                "--force-window=immediate",
                "--window-maximized=yes",
                "--keepaspect-window=no",
                "--keep-open=yes",
                "--cache=yes",
                "--demuxer-max-bytes=24MiB",
                "--demuxer-max-back-bytes=12MiB",
                "--demuxer-readahead-secs=20",
                "--vd-lavc-threads=4",
                "--volume-max=150",
                f"--volume={vol}",
                f"--speed={spd}",
                "--audio-pitch-correction=yes",
                "--sub-font-size=42",
                "--sub-border-size=2.5",
                "--sub-shadow-offset=1",
                "--sub-back-color=#80000000",
                f"--input-ipc-server={self.pipe_path}",
                f"--user-agent={CLEAN_UA}",
                f"--vid={'no' if mode == 'audio' else 'auto'}",
                f"--ytdl-format={_format_selector(mode, quality)}",
            ]
            if cfg.get("audio_norm"):
                cmd.append(f"--af={NORM_AF}")
            if mode == "audio":
                cmd.append("--title=YT-Lite (Áudio)")
            if proxy and proxy.startswith(("http://", "https://")):
                cmd.append(f"--http-proxy={proxy}")
            if MPV_SCRIPT_FILE.exists():
                cmd.append(f"--script={MPV_SCRIPT_FILE}")
            ytdlp_bin = resolve_ytdlp_bin()
            if ytdlp_bin:
                cmd.append(f"--script-opts=ytdl_hook-ytdl_path={ytdlp_bin}")

            raw_opts = ["no-cache-dir=", "ignore-config=", "no-mark-watched="]
            if is_playlist:
                raw_opts.extend(["yes-playlist=", "playlist-end=25"])
            if not resolved and sub_lang in {"pt", "en"}:
                raw_opts.extend(["write-sub=", "write-auto-sub=", "sub-langs=pt.*,en.*"])
            if proxy:
                raw_opts.append(f"proxy={proxy}")
            cmd.append("--ytdl-raw-options=" + ",".join(raw_opts))

            if resolved:
                cmd.append(f"--force-media-title={title}")
                if audio_url:
                    cmd.append(f"--audio-file={audio_url}")

            cmd.append(play_url)

            try:
                popen_kwargs: dict[str, Any] = {
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                    "stdin": subprocess.DEVNULL,
                }
                if os.name == "nt":
                    popen_kwargs["creationflags"] = (
                        subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                    )
                else:
                    popen_kwargs["start_new_session"] = True

                proc = subprocess.Popen(cmd, **popen_kwargs)
                self._proc = proc

                def _reap(p: subprocess.Popen[Any]) -> None:
                    try:
                        p.wait()
                    finally:
                        with self._lock:
                            if self._proc is p:
                                self._proc = None
                                self._pip_active = False

                threading.Thread(target=_reap, args=(proc,), daemon=True).start()
                if mpv_action == "replace" and sub_lang in {"pt", "en"} and subs_map:
                    threading.Thread(
                        target=self._apply_sub_async, args=(gen, sub_lang, subs_map), daemon=True
                    ).start()
                return True, "Abrindo no mpv…"
            except Exception as exc:
                return False, f"Erro ao abrir o mpv: {exc}"

    def control(self, payload: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        vol: int | None = None
        spd: float | None = None
        norm_on: bool | None = None
        sub_lang: str | None = None
        ab_state: str | None = None
        msg: str = ""

        if "volume" in payload:
            try:
                vol = max(0, min(150, int(round(float(payload["volume"])))))
                updates["volume"] = vol
            except (TypeError, ValueError) as exc:
                raise ValueError("Volume inválido.") from exc

        if "speed" in payload:
            try:
                spd = max(0.25, min(3.0, round(float(payload["speed"]), 2)))
                updates["speed"] = spd
            except (TypeError, ValueError) as exc:
                raise ValueError("Velocidade inválida.") from exc

        if "audio_norm" in payload:
            norm_on = bool(payload["audio_norm"])
            updates["audio_norm"] = norm_on

        if "sub_lang" in payload:
            sl = str(payload["sub_lang"]).strip().lower()
            if sl not in ALLOWED_SUB_LANGS:
                raise ValueError("Idioma de legenda inválido (use off, pt ou en).")
            sub_lang = sl
            updates["sub_lang"] = sub_lang

        if "sleep_minutes" in payload:
            try:
                mins = int(payload["sleep_minutes"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Tempo de Sleep Timer inválido.") from exc
            rem = self.set_sleep_timer(mins)
            msg = f"🌙 Sleep Timer definido para {mins} min." if rem > 0 else "🌙 Sleep Timer cancelado."

        cfg = save_config(updates) if updates else load_config()
        cmd_name = str(payload.get("cmd") or "").strip().lower()

        with self._lock:
            alive = self._is_alive()
            if cmd_name == "pip":
                self._pip_active = not self._pip_active
                msg = "📌 Mini-Player (PiP) ativado." if self._pip_active else "🗖 Janela normal restaurada."

            if alive:
                batch: list[tuple[list[Any], int]] = []
                if vol is not None:
                    if vol > 0:
                        batch.append((["set_property", "mute", False], 30))
                    batch.append((["set_property", "volume", vol], 31))
                    batch.append((["show-text", f"Volume: {vol}%", 1200], 32))
                if spd is not None:
                    batch.append((["set_property", "speed", spd], 33))
                    batch.append((["show-text", f"Velocidade: {spd:.2f}x", 1200], 34))
                if norm_on is not None:
                    if norm_on:
                        batch.append((["af", "add", NORM_AF], 50))
                        batch.append((["show-text", "🎙️ Normalizador de Voz: ATIVADO", 1400], 51))
                    else:
                        batch.append((["af", "remove", "@norm"], 50))
                        batch.append((["show-text", "🎙️ Normalizador de Voz: DESATIVADO", 1400], 51))
                if sub_lang is not None:
                    if sub_lang == "off":
                        batch.append((["set_property", "sub-visibility", False], 52))
                        batch.append((["show-text", "💬 Legendas: OFF", 1300], 53))
                    else:
                        sub_url = self._current_subs.get(sub_lang)
                        if sub_url:
                            batch.append((["sub-remove"], 54))
                            batch.append((["sub-add", sub_url, "select", f"YouTube ({sub_lang.upper()})", sub_lang], 55))
                            batch.append((["set_property", "sub-visibility", True], 56))
                            batch.append((["show-text", f"💬 Legendas: {sub_lang.upper()}", 1300], 57))
                        else:
                            batch.append((["set_property", "sub-visibility", True], 56))
                            batch.append((["cycle", "sub"], 58))
                            batch.append((["show-text", f"💬 Legendas: {sub_lang.upper()} (se disponível)", 1400], 57))

                if cmd_name == "mute":
                    batch.append((["cycle", "mute"], 40))
                elif cmd_name == "pause":
                    batch.append((["cycle", "pause"], 41))
                elif cmd_name == "seek_back":
                    batch.append((["seek", -10, "relative"], 42))
                    batch.append((["show-text", "⏪ -10s", 900], 43))
                elif cmd_name == "seek_fwd":
                    batch.append((["seek", 10, "relative"], 44))
                    batch.append((["show-text", "⏩ +10s", 900], 45))
                elif cmd_name == "prev":
                    batch.append((["playlist-prev"], 46))
                elif cmd_name == "next":
                    batch.append((["playlist-next"], 47))
                elif cmd_name == "pip":
                    if self._pip_active:
                        batch.append((["set_property", "fullscreen", False], 70))
                        batch.append((["set_property", "window-maximized", False], 71))
                        batch.append((["set_property", "ontop", True], 72))
                        batch.append((["set_property", "geometry", "426x240-24-48"], 73))
                        batch.append((["show-text", "📌 Mini-Player (PiP): ATIVADO", 1400], 74))
                    else:
                        batch.append((["set_property", "ontop", False], 75))
                        batch.append((["set_property", "window-maximized", True], 76))
                        batch.append((["show-text", "🗖 Janela Normal", 1400], 77))
                elif cmd_name == "ab_loop":
                    batch.append((["ab-loop"], 80))
                    batch.append((["get_property", "ab-loop-a"], 81))
                    batch.append((["get_property", "ab-loop-b"], 82))
                elif cmd_name == "screenshot":
                    pics = Path.home() / "Pictures"
                    shot_dir = (pics if pics.is_dir() else _downloads_base_path().parent) / "YT-Lite"
                    shot_dir.mkdir(parents=True, exist_ok=True)
                    batch.append((["set_property", "screenshot-directory", str(shot_dir)], 85))
                    batch.append((["set_property", "screenshot-template", "ytlite-%tY%tm%td-%tH%tM%tS-%n"], 86))
                    batch.append((["screenshot", "video"], 87))
                    batch.append((["show-text", "📷 Screenshot salvo!", 1400], 88))

                res_map = self._ipc_batch(batch)
                if cmd_name == "ab_loop":
                    ra = res_map.get(81)
                    rb = res_map.get(82)
                    va = ra.get("data") if ra else "no"
                    vb = rb.get("data") if rb else "no"
                    if va not in (None, "no") and vb in (None, "no"):
                        ab_state = "a"
                        msg = "🔁 Ponto A marcado — clique de novo no ponto B."
                    elif va not in (None, "no") and vb not in (None, "no"):
                        ab_state = "ab"
                        msg = "🔁 Loop A–B ativo!"
                    else:
                        ab_state = "off"
                        msg = "🔁 Loop A–B desativado."
                    self._ipc_exchange(["show-text", msg, 1400], 83)
                elif cmd_name == "screenshot":
                    sr = res_map.get(87)
                    if sr and sr.get("error") == "success":
                        msg = f"📷 Print salvo em {shot_dir}"
                    else:
                        msg = "Não foi possível capturar frame (modo só áudio?)."
            else:
                if cmd_name == "ab_loop":
                    ab_state = "off"
                    msg = "Abra um vídeo no mpv primeiro."
                elif cmd_name == "screenshot":
                    msg = "Abra um vídeo no mpv primeiro."

        out: dict[str, Any] = {
            "ok": True,
            "active": alive,
            "volume": cfg.get("volume", 100),
            "speed": cfg.get("speed", 1.0),
            "sub_lang": cfg.get("sub_lang", "off"),
            "audio_norm": bool(cfg.get("audio_norm", False)),
            "pip": self._pip_active,
            "sleep_remaining_sec": self.get_sleep_remaining(),
        }
        if ab_state is not None:
            out["ab_state"] = ab_state
        if msg:
            out["message"] = msg
        return out

    def stop(self) -> None:
        with self._lock:
            self._cancel_sleep_locked()
            self._pip_active = False
            if self._is_alive():
                self._ipc_exchange(["quit"], 99)
                proc = self._proc
                if proc is not None and proc.poll() is None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                self._proc = None
            if os.name != "nt":
                try:
                    Path(self.pipe_path).unlink(missing_ok=True)
                except OSError:
                    pass


_mpv = MpvController()


def launch_mpv(url: str, mode: str, quality: str, action: str = "replace") -> tuple[bool, str]:
    return _mpv.play(url, mode, quality, action)


def clear_all_caches(include_ydl: bool = False) -> None:
    global _thumb_cache_bytes
    with _cache_lock:
        _cache.clear()
    with _stream_lock:
        _stream_cache.clear()
    with _thumb_lock:
        _thumb_cache.clear()
        _thumb_cache_bytes = 0
    if include_ydl:
        _clear_ydl_pools()
        _http_pool.clear()


def panic_wipe() -> None:
    global _runtime_favorites, _prefetch_pending
    _mpv.stop()
    with _prefetch_lock:
        _prefetch_pending = None
    clear_all_caches(include_ydl=True)
    with _dl_lock:
        _downloads.clear()
    cleanup_legacy_temp_log()
    cfg = load_config()
    if cfg.get("ephemeral"):
        with _fav_lock:
            _runtime_favorites = []
        if CONFIG_FILE.exists():
            try:
                CONFIG_FILE.unlink()
            except OSError:
                pass


def _is_valid_host_header(host_header: str) -> bool:
    if not host_header:
        return True
    h = host_header.strip().lower()
    if h.startswith("[::1]"):
        return True
    host_only = h.split(":", 1)[0]
    return host_only in {"127.0.0.1", "localhost"}


class QuickReuseHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _get_cached_index() -> tuple[bytes, bytes] | None:
    global _index_cache
    if not INDEX_FILE.exists():
        return None
    try:
        mtime = INDEX_FILE.stat().st_mtime_ns
    except OSError:
        return None
    with _index_cache_lock:
        if _index_cache is not None and _index_cache[0] == mtime:
            return _index_cache[1], _index_cache[2]
        html = INDEX_FILE.read_text(encoding="utf-8").replace("__YTLITE_CSRF_TOKEN__", SESSION_TOKEN)
        raw = html.encode("utf-8")
        gz = gzip.compress(raw, compresslevel=9)
        _index_cache = (mtime, raw, gz)
        return raw, gz


class YTLiteHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        try:
            self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        super().setup()

    def log_message(self, format: str, *args: Any) -> None:
        # Zero vazamento de termos pesquisados no histórico do terminal por padrão
        if os.environ.get("YTLITE_DEBUG") == "1":
            clean_path = self.path.split("?", 1)[0]
            print(f"[YT-Lite] {self.command} {clean_path}")

    def send_raw(
        self,
        body: bytes,
        content_type: str,
        status: int = 200,
        cache_control: str = "no-store",
        compressible: bool = False,
        close_conn: bool = False,
        extra_headers: dict[str, str] | None = None,
        precompressed: bool = False,
    ) -> None:
        out = body
        use_gzip = precompressed
        if (
            not precompressed
            and compressible
            and len(body) > 1024
            and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
        ):
            out = gzip.compress(body, compresslevel=5)
            use_gzip = True

        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(out)))
        self.send_header("Cache-Control", cache_control)
        if close_conn or status in {400, 403, 413}:
            self.close_connection = True
            self.send_header("Connection", "close")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        if extra_headers:
            for ek, ev in extra_headers.items():
                self.send_header(ek, ev)
        for hk, hv in SECURITY_HEADERS.items():
            self.send_header(hk, hv)
        self.end_headers()
        if self.command != "HEAD" and out:
            self.wfile.write(out)

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_raw(body, "application/json; charset=utf-8", status=status, compressible=True)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.send_json({"ok": False, "error": message or f"HTTP {code}"}, status=code)

    def read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > 64 * 1024:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _check_host(self) -> bool:
        if not _is_valid_host_header(self.headers.get("Host") or ""):
            self.send_json({"ok": False, "error": "Host não permitido."}, status=403)
            return False
        return True

    def _check_csrf(self) -> bool:
        tok = self.headers.get("X-YTLite-Token") or ""
        if not hmac.compare_digest(tok, SESSION_TOKEN):
            self.send_json({"ok": False, "error": "Token CSRF ausente ou inválido."}, status=403)
            return False
        return True

    def do_GET(self) -> None:
        if not self._check_host():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in {"/", "/index.html"}:
            cached_idx = _get_cached_index()
            if cached_idx is None:
                self.send_error(404, "index.html não encontrado")
                return
            raw_html, gz_html = cached_idx
            wants_gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            self.send_raw(
                gz_html if wants_gz else raw_html,
                "text/html; charset=utf-8",
                status=200,
                cache_control="no-store",
                precompressed=wants_gz,
            )
            return

        if path == "/api/thumb":
            cfg = load_config()
            thumb_id = (qs.get("id") or [""])[0].strip() or None
            thumb_u = (qs.get("u") or [""])[0].strip() or None
            is_ephemeral = bool(cfg.get("ephemeral"))
            etag = ""
            if not is_ephemeral and (thumb_id or thumb_u):
                etag_key = thumb_id or thumb_u or ""
                etag = f'W/"{hash(etag_key) & 0xFFFFFFFF:08x}"'
                if self.headers.get("If-None-Match") == etag:
                    self.send_raw(b"", "", status=304, cache_control="private, max-age=1800", extra_headers={"ETag": etag})
                    return
            status, ctype, raw = fetch_thumbnail(thumb_id, thumb_u, str(cfg.get("proxy") or ""))
            cc = "no-store" if is_ephemeral else "private, max-age=1800"
            extra = {"ETag": etag} if (status == 200 and etag) else None
            self.send_raw(raw, ctype, status=status, cache_control=cc if status == 200 else "no-store", extra_headers=extra)
            return

        if path == "/api/status":
            cfg = load_config()
            _, cookie_source = build_cookie_args(cfg)
            self.send_json(
                {
                    "mpv": get_tool_version("mpv"),
                    "yt_dlp": get_tool_version("yt-dlp"),
                    "inproc_ytdlp": HAS_INPROC_YTDLP,
                    "cookies_file_exists": COOKIES_FILE.exists(),
                    "cookies_file_path": str(COOKIES_FILE),
                    "cookie_source": cookie_source,
                    "sleep_remaining_sec": _mpv.get_sleep_remaining(),
                    "pip": _mpv._pip_active,
                    "favorites_count": len(load_favorites()),
                    "config": cfg,
                }
            )
            return

        if path == "/api/favorites":
            favs = load_favorites()
            self.send_json({"ok": True, "items": favs, "urls": [str(x.get("url") or "") for x in favs]})
            return

        if path == "/api/downloads":
            with _dl_lock:
                jobs = [dict(v) for v in reversed(list(_downloads.values()))]
            self.send_json({"ok": True, "jobs": jobs, "dir": str(_downloads_base_path())})
            return

        if path == "/api/config":
            self.send_json(load_config())
            return

        if path == "/api/feed":
            cfg = load_config()
            feed_type = (qs.get("type", ["home"])[0] or "home").lower()
            if feed_type not in FEED_URLS:
                self.send_json({"ok": False, "error": "Feed inválido.", "items": []}, status=400)
                return
            refresh = qs.get("refresh", ["0"])[0] == "1"
            limit = int(cfg.get("feed_limit", 24))
            ttl = int(cfg.get("cache_ttl_seconds", 600))
            key = (
                f"feed:{feed_type}:{cfg.get('cookie_mode')}:{cfg.get('cookie_browser')}:"
                f"{cfg.get('proxy','')}:{limit}"
            )
            payload = cached_fetch(
                key,
                refresh,
                ttl,
                lambda: run_ytdlp_list(FEED_URLS[feed_type], limit, True, cfg),
            )
            self.send_json(payload, status=200 if payload.get("ok") else 500)
            return

        if path == "/api/search":
            cfg = load_config()
            query = (qs.get("q", [""])[0] or "").strip()
            if not query:
                self.send_json({"ok": False, "error": "Digite algo para buscar.", "items": []}, status=400)
                return
            refresh = qs.get("refresh", ["0"])[0] == "1"
            limit = int(cfg.get("search_limit", 20))
            ttl = int(cfg.get("cache_ttl_seconds", 600))
            proxy = str(cfg.get("proxy") or "")

            # Suporte nativo a links diretos colados na barra de busca
            if is_allowed_youtube_url(query):
                norm_url, vid, is_playlist = normalize_youtube_url(query)
                key = f"direct:{norm_url}:{proxy}:{limit}"

                def _fetch_direct() -> dict[str, Any]:
                    res = run_ytdlp_list(norm_url, limit, False, cfg)
                    if res.get("ok") and res.get("items"):
                        return res
                    if vid and VIDEO_ID_RE.match(vid):
                        return {
                            "ok": True,
                            "items": [
                                {
                                    "id": vid,
                                    "title": f"Vídeo do YouTube ({vid})",
                                    "channel": "Link direto",
                                    "duration": "PLAYLIST" if is_playlist else "",
                                    "thumbnail": make_thumb_proxy_url(vid),
                                    "url": norm_url,
                                    "is_live": False,
                                    "is_playlist": is_playlist,
                                    "view_count": None,
                                }
                            ],
                            "cookie_source": "anônimo",
                            "engine": "Link direto",
                            "fetched_at": int(time.time()),
                        }
                    return res

                payload = cached_fetch(key, refresh, ttl, _fetch_direct)
                self.send_json(payload, status=200 if payload.get("ok") else 500)
                return

            key = f"search:{query.lower()}:{proxy}:{limit}"

            def _fetch_search() -> dict[str, Any]:
                try:
                    return innertube_search(query, limit, proxy)
                except Exception:
                    return run_ytdlp_list(f"ytsearch{limit}:{query}", limit, False, cfg)

            payload = cached_fetch(key, refresh, ttl, _fetch_search)
            self.send_json(payload, status=200 if payload.get("ok") else 500)
            return

        self.send_error(404, "Rota não encontrada")

    def do_POST(self) -> None:
        if not self._check_host() or not self._check_csrf():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        data = self.read_json_body()

        if path == "/api/play":
            cfg = load_config()
            url = str(data.get("url") or "").strip()
            mode = str(data.get("mode") or "video").lower()
            quality = str(data.get("quality") or cfg.get("quality", "720"))
            action = str(data.get("action") or "replace").lower()
            ok, message = launch_mpv(url, mode, quality, action)
            self.send_json({"ok": ok, "message": message}, status=200 if ok else 400)
            return

        if path == "/api/prefetch":
            cfg = load_config()
            url = str(data.get("url") or "").strip()
            mode = str(data.get("mode") or "video").lower()
            quality = str(data.get("quality") or cfg.get("quality", "720"))
            if is_allowed_youtube_url(url):
                schedule_prefetch(url, mode, quality)
            self.send_json({"ok": True}, status=202)
            return

        if path == "/api/config":
            prev_cfg = load_config()
            try:
                cfg = save_config(data)
            except ValueError as exc:
                self.send_json({"ok": False, "error": str(exc)}, status=400)
                return
            cache_affecting = ("cookie_mode", "cookie_browser", "proxy", "feed_limit", "search_limit")
            if any(prev_cfg.get(k) != cfg.get(k) for k in cache_affecting):
                clear_all_caches(include_ydl=(prev_cfg.get("proxy") != cfg.get("proxy")))
            self.send_json({"ok": True, "config": cfg})
            return

        if path == "/api/mpv/control":
            try:
                res = _mpv.control(data)
            except ValueError as exc:
                self.send_json({"ok": False, "error": str(exc)}, status=400)
                return
            self.send_json(res)
            return

        if path == "/api/favorites/toggle":
            try:
                saved, count = toggle_favorite(data.get("item") if isinstance(data.get("item"), dict) else data)
            except ValueError as exc:
                self.send_json({"ok": False, "error": str(exc)}, status=400)
                return
            self.send_json({"ok": True, "saved": saved, "count": count})
            return

        if path == "/api/download":
            cfg = load_config()
            url = str(data.get("url") or "").strip()
            kind = str(data.get("kind") or "mp4").lower()
            quality = str(data.get("quality") or cfg.get("quality", "720"))
            try:
                res = start_download(url, kind, quality)
            except ValueError as exc:
                self.send_json({"ok": False, "error": str(exc)}, status=400)
                return
            self.send_json(res, status=202)
            return

        if path == "/api/cache/clear":
            clear_all_caches()
            self.send_json({"ok": True, "message": "Cache limpo."})
            return

        if path == "/api/mpv/stop":
            _mpv.stop()
            self.send_json({"ok": True, "message": "Player encerrado."})
            return

        if path == "/api/panic":
            panic_wipe()
            self.send_json({"ok": True, "message": "Rastro em memória limpo e player encerrado."})
            return

        self.send_error(404, "Rota não encontrada")


def main() -> None:
    cleanup_legacy_temp_log()
    cfg = load_config()
    host = os.environ.get("YTLITE_HOST", str(cfg.get("host", "127.0.0.1")))
    port = int(os.environ.get("YTLITE_PORT", str(cfg.get("port", 8765))))
    server = QuickReuseHTTPServer((host, port), YTLiteHandler)

    # Pré-aquece mpv, HTML comprimido e 1 instância YoutubeDL de stream em segundo plano DEPOIS de abrir a porta
    def _warmup_bg() -> None:
        _get_cached_index()
        get_tool_version("mpv")
        if HAS_INPROC_YTDLP and _get_ytdlp() is not None:
            try:
                proxy = str(cfg.get("proxy") or "").strip()
                cli = ["--no-cache-dir", "--ignore-config", "--no-mark-watched", "--no-playlist"]
                if proxy:
                    cli.extend(["--proxy", proxy])
                ydl, _ = _checkout_ydl(("stream", proxy), cli, {"skip_download": True})
                _checkin_ydl(("stream", proxy), ydl)
            except Exception:
                pass

    threading.Thread(target=_warmup_bg, daemon=True).start()
    engine_lbl = "in-process RAM" if HAS_INPROC_YTDLP else "CLI fallback"
    print(f"YT-Lite rodando em http://{host}:{port}  [yt-dlp: {engine_lbl} | zero-rastro ativo]")
    print("Pressione Ctrl+C para encerrar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando YT-Lite...")
    finally:
        _mpv.stop()
        clear_all_caches()
        server.server_close()


if __name__ == "__main__":
    main()
