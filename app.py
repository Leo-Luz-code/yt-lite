#!/usr/bin/env python3
"""YT-Lite: interface web ultraleve para YouTube usando yt-dlp e mpv."""

from __future__ import annotations

import configparser
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
CONFIG_FILE = BASE_DIR / "config.json"
COOKIES_FILE = BASE_DIR / "cookies.txt"
MPV_SCRIPT_FILE = BASE_DIR / "ytlite-mpv.lua"
MIX_LIST_RE = re.compile(r"^RD([A-Za-z0-9_-]{11})$")

ALLOWED_BROWSERS = {"firefox", "chromium", "chrome", "brave", "edge", "opera", "vivaldi"}
ALLOWED_QUALITIES = {"360", "480", "720", "1080"}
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
}

_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except (OSError, json.JSONDecodeError):
            pass
    return cfg


def save_config(new_values: dict[str, Any]) -> dict[str, Any]:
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
    # Prefere o perfil marcado na seção [Install*] (perfil ativo do Firefox)
    for section in parser.sections():
        if section.startswith("Install") and parser.has_option(section, "Default"):
            rel = parser.get(section, "Default").strip()
            if rel and (profiles_ini.parent / rel).is_dir():
                return rel
    return None


def get_tool_version(cmd: str) -> str | None:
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
        return first_line[0] if first_line else "instalado"
    except Exception:
        return "instalado"


def normalize_youtube_url(url: str) -> tuple[str, str, bool]:
    """Corrige URLs de Mix do YouTube (playlist?list=RD<id>) e identifica playlists."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return url, "", False
    qs = parse_qs(parsed.query)
    list_id = (qs.get("list") or [""])[0].strip()
    video_id = (qs.get("v") or [""])[0].strip()

    # Mixes do YouTube retornam "This playlist type is unviewable" se abertos
    # como /playlist?list=RD<id>; usar /watch?v=<id>&list=RD<id> resolve a playlist.
    if list_id:
        mix_match = MIX_LIST_RE.match(list_id)
        if mix_match and not video_id:
            seed_vid = mix_match.group(1)
            return (
                f"https://www.youtube.com/watch?v={seed_vid}&list={list_id}",
                seed_vid,
                True,
            )
        return url, video_id, True

    return url, video_id, False


def is_allowed_youtube_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return (
        host == "youtu.be"
        or host == "youtube.com"
        or host.endswith(".youtube.com")
    )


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

    # auto: prefere cookies.txt se existir, senão navegador configurado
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
    thumbs = entry.get("thumbnails")
    if isinstance(thumbs, list) and thumbs:
        # Prefere thumbnail leve (~320-480px) para economizar RAM e banda
        best = None
        for t in thumbs:
            if not isinstance(t, dict) or not t.get("url"):
                continue
            width = t.get("width") or 0
            if 280 <= width <= 500:
                best = t["url"]
                break
        if best:
            return best
        last_url = thumbs[-1].get("url")
        if last_url:
            return str(last_url)
    if entry.get("thumbnail"):
        return str(entry["thumbnail"])
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return ""


def normalize_entries(raw: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    entries = raw.get("entries") or []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get("id") or "")
        url = str(entry.get("url") or entry.get("webpage_url") or "")
        if not url and vid:
            url = f"https://www.youtube.com/watch?v={vid}"
        elif url and not url.startswith("http"):
            if vid:
                url = f"https://www.youtube.com/watch?v={vid}"
            else:
                continue

        # Ignora itens sem vídeo real (ex.: seções ou shelves vazias)
        if not entry.get("title") or not is_allowed_youtube_url(url):
            continue

        url, seed_vid, is_playlist = normalize_youtube_url(url)
        if not vid and seed_vid:
            vid = seed_vid

        # Para Mixes (id=RD<vid>), usa o id do vídeo semente para thumbnail JPEG válida
        thumb_vid = seed_vid if (is_playlist and seed_vid) else vid
        if vid and vid in seen:
            continue
        if vid:
            seen.add(vid)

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


def run_ytdlp_list(
    target_url: str,
    limit: int,
    use_cookies: bool,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    ytdlp_bin = resolve_ytdlp_bin()
    if not ytdlp_bin:
        return {
            "ok": False,
            "error": "yt-dlp não está instalado (Linux: sudo apt install -y mpv yt-dlp | Windows: winget install yt-dlp.yt-dlp).",
            "items": [],
        }

    cmd = [
        ytdlp_bin,
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--playlist-end",
        str(limit),
    ]
    cookie_source = "não usado"
    if use_cookies:
        c_args, cookie_source = build_cookie_args(cfg)
        cmd.extend(c_args)

    cmd.append(target_url)

    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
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
        # Encurta saída longa mantendo as linhas mais úteis
        err_lines = err.splitlines()
        short_err = "\n".join(err_lines[-4:])
        return {
            "ok": False,
            "error": short_err,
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

    items = normalize_entries(data, limit)
    return {
        "ok": True,
        "items": items,
        "cookie_source": cookie_source,
        "fetched_at": int(time.time()),
    }


def cached_fetch(cache_key: str, force_refresh: bool, ttl: int, fetcher) -> dict[str, Any]:
    now = time.time()
    if not force_refresh:
        with _cache_lock:
            hit = _cache.get(cache_key)
            if hit and (now - hit[0]) < ttl:
                payload = dict(hit[1])
                payload["cached"] = True
                return payload

    result = fetcher()
    if result.get("ok"):
        with _cache_lock:
            if len(_cache) >= 30 and cache_key not in _cache:
                oldest_key = min(_cache, key=lambda k: _cache[k][0])
                _cache.pop(oldest_key, None)
            _cache[cache_key] = (now, result)
    result["cached"] = False
    return result


def launch_mpv(url: str, mode: str, quality: str) -> tuple[bool, str]:
    if not shutil.which("mpv"):
        return (
            False,
            "mpv não está instalado (Linux: sudo apt install -y mpv yt-dlp | Windows: winget install shinchiro.mpv).",
        )
    if not is_allowed_youtube_url(url):
        return False, "URL inválida (apenas links do YouTube são permitidos)."
    if quality not in ALLOWED_QUALITIES:
        quality = "720"

    url, _, is_playlist = normalize_youtube_url(url)

    log_path = Path(tempfile.gettempdir()) / "ytlite-mpv.log"
    cmd = [
        "mpv",
        "--hwdec=auto-safe",
        "--force-window=immediate",
        "--window-maximized=yes",
        "--keepaspect-window=no",
        "--keep-open=yes",
    ]
    if MPV_SCRIPT_FILE.exists():
        cmd.append(f"--script={MPV_SCRIPT_FILE}")
    ytdlp_bin = resolve_ytdlp_bin()
    if ytdlp_bin:
        cmd.append(f"--script-opts=ytdl_hook-ytdl_path={ytdlp_bin}")
    if is_playlist:
        # Garante reprodução de playlists e evita Mixes infinitos travando a carga
        cmd.append("--ytdl-raw-options=yes-playlist=,playlist-end=25")

    if mode == "audio":
        # Prefere HLS (m3u8) para evitar HTTP 403 do YouTube em videoclipes/músicas
        cmd.extend(
            [
                "--no-video",
                "--ytdl-format=bestaudio[protocol^=m3u8]/234/233/bestaudio/best",
                "--title=YT-Lite (Áudio)",
            ]
        )
    else:
        fmt = (
            f"bestvideo[height<={quality}][protocol^=m3u8]+bestaudio[protocol^=m3u8]"
            f"/best[height<={quality}][protocol^=m3u8]"
            f"/bestvideo[height<={quality}]+bestaudio"
            f"/best[height<={quality}]/best"
        )
        cmd.append(f"--ytdl-format={fmt}")
    cmd.append(url)

    log_file = None
    try:
        log_file = log_path.open("w", encoding="utf-8")
        popen_kwargs: dict[str, Any] = {
            "stdout": log_file,
            "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **popen_kwargs)

        # Limpa processo ao terminar para não deixar <defunct>
        def _reap() -> None:
            try:
                proc.wait()
            finally:
                log_file.close()

        threading.Thread(target=_reap, daemon=True).start()
        return True, "Abrindo no mpv… (pode levar alguns segundos na primeira vez)"
    except Exception as exc:
        if log_file is not None:
            log_file.close()
        return False, f"Erro ao abrir o mpv: {exc}"


class YTLiteHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Log mais enxuto no terminal
        print(f"[YT-Lite] {self.address_string()} - {format % args}")

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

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

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in {"/", "/index.html"}:
            if not INDEX_FILE.exists():
                self.send_error(404, "index.html não encontrado")
                return
            content = INDEX_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)
            return

        if path == "/api/status":
            cfg = load_config()
            _, cookie_source = build_cookie_args(cfg)
            self.send_json(
                {
                    "mpv": get_tool_version("mpv"),
                    "yt_dlp": get_tool_version("yt-dlp"),
                    "cookies_file_exists": COOKIES_FILE.exists(),
                    "cookies_file_path": str(COOKIES_FILE),
                    "cookie_source": cookie_source,
                    "config": cfg,
                }
            )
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
            limit = cfg.get("feed_limit", 24)
            ttl = cfg.get("cache_ttl_seconds", 600)
            key = f"feed:{feed_type}:{cfg.get('cookie_mode')}:{cfg.get('cookie_browser')}:{limit}"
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
            limit = cfg.get("search_limit", 20)
            ttl = cfg.get("cache_ttl_seconds", 600)
            key = f"search:{query.lower()}:{limit}"
            payload = cached_fetch(
                key,
                refresh,
                ttl,
                lambda: run_ytdlp_list(f"ytsearch{limit}:{query}", limit, False, cfg),
            )
            self.send_json(payload, status=200 if payload.get("ok") else 500)
            return

        self.send_error(404, "Rota não encontrada")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/play":
            data = self.read_json_body()
            cfg = load_config()
            url = str(data.get("url") or "").strip()
            mode = str(data.get("mode") or "video").lower()
            quality = str(data.get("quality") or cfg.get("quality", "720"))
            ok, message = launch_mpv(url, mode, quality)
            self.send_json({"ok": ok, "message": message}, status=200 if ok else 400)
            return

        if path == "/api/config":
            data = self.read_json_body()
            cfg = save_config(data)
            with _cache_lock:
                _cache.clear()
            self.send_json({"ok": True, "config": cfg})
            return

        if path == "/api/cache/clear":
            with _cache_lock:
                _cache.clear()
            self.send_json({"ok": True, "message": "Cache limpo."})
            return

        self.send_error(404, "Rota não encontrada")


def main() -> None:
    cfg = load_config()
    host = os.environ.get("YTLITE_HOST", str(cfg.get("host", "127.0.0.1")))
    port = int(os.environ.get("YTLITE_PORT", str(cfg.get("port", 8765))))
    server = ThreadingHTTPServer((host, port), YTLiteHandler)
    print(f"YT-Lite rodando em http://{host}:{port}")
    print("Pressione Ctrl+C para encerrar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando YT-Lite...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
