#!/usr/bin/env python3
"""YT-Lite Desktop: app nativo GTK3 ultraleve para YouTube (yt-dlp + mpv)."""

from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

# Reaproveita toda a lógica já testada do backend app.py
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import app as backend  # noqa: E402

THUMB_W = 240
THUMB_H = 135
ICON_FILE = BASE_DIR / "yt-lite.svg"

CSS = b"""
window, .main-bg {
    background-color: #0f1115;
    color: #eef1f7;
}
headerbar {
    background: #14171d;
    border-bottom: 1px solid #2a2f3d;
}
.search-bar {
    background-color: #14171d;
    border-bottom: 1px solid #262b38;
    padding: 8px 12px;
}
.card {
    background-color: #181b22;
    border: 1px solid #2a2f3d;
    border-radius: 10px;
}
.card:hover {
    border-color: #465069;
}
.card-title {
    color: #f3f5fa;
    font-weight: 600;
    font-size: 13px;
}
.card-channel {
    color: #9aa3b2;
    font-size: 11px;
}
.duration-badge {
    background-color: rgba(0, 0, 0, 0.82);
    color: #ffffff;
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 10px;
    font-weight: 700;
}
.live-badge {
    background-color: #ef4444;
}
.btn-watch {
    background: #ef4444;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    font-weight: 600;
    padding: 4px 8px;
}
.btn-watch:hover {
    background: #dc2626;
}
.btn-audio {
    background: #222631;
    color: #e5e9f0;
    border: 1px solid #323848;
    border-radius: 6px;
    padding: 4px 8px;
}
.btn-audio:hover {
    background: #2d3342;
}
.tab-btn {
    border-radius: 6px;
    padding: 4px 10px;
}
.tab-active {
    background: #282e3d;
    color: #ffffff;
    font-weight: 600;
}
.status-bar {
    background: #14171d;
    border-top: 1px solid #262b38;
    padding: 5px 12px;
    color: #9aa3b2;
    font-size: 12px;
}
.error-banner {
    background: #2a1719;
    border: 1px solid #7f2930;
    color: #fecaca;
    border-radius: 8px;
    padding: 8px 12px;
}
"""


class YTLiteWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="YT-Lite")
        self.set_default_size(1060, 680)
        self.set_position(Gtk.WindowPosition.CENTER)
        if ICON_FILE.exists():
            try:
                self.set_icon_from_file(str(ICON_FILE))
            except Exception:
                pass

        self.cfg = backend.load_config()
        self.current_tab = "home"
        self.last_query = ""
        self.request_seq = 0
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._thumb_cache: dict[str, GdkPixbuf.Pixbuf] = {}

        self._apply_theme()
        self._build_ui()
        if bool(self.cfg.get("window_maximized", False)):
            self.maximize()
        self.connect("key-press-event", self._on_key_press)
        self.connect("delete-event", self._on_delete_event)

        # Carrega recomendações ao abrir
        self.load_feed("home", refresh=False)

    def _on_delete_event(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        gdk_win = self.get_window()
        is_max = bool(
            gdk_win is not None and (gdk_win.get_state() & Gdk.WindowState.MAXIMIZED)
        )
        self.cfg = backend.save_config({"window_maximized": is_max})
        return False

    def _apply_theme(self) -> None:
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _build_ui(self) -> None:
        # HeaderBar nativa
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("YT-Lite")
        self.set_titlebar(header)

        # Abas na HeaderBar
        self.tab_buttons: dict[str, Gtk.Button] = {}
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for key, label in [
            ("home", "Recomendações"),
            ("subs", "Inscrições"),
            ("watchlater", "Assistir depois"),
            ("search", "Busca"),
        ]:
            btn = Gtk.Button(label=label)
            btn.get_style_context().add_class("tab-btn")
            btn.connect("clicked", self._on_tab_clicked, key)
            tab_box.pack_start(btn, False, False, 0)
            self.tab_buttons[key] = btn
        header.pack_start(tab_box)

        # Controles à direita
        self.quality_combo = Gtk.ComboBoxText()
        for q in ("1080", "720", "480", "360"):
            self.quality_combo.append(q, f"{q}p")
        self.quality_combo.set_active_id(str(self.cfg.get("quality", "720")))
        self.quality_combo.set_tooltip_text("Qualidade máxima no mpv")
        self.quality_combo.connect("changed", self._on_quality_changed)
        header.pack_end(self.quality_combo)

        cfg_btn = Gtk.Button(label="Config")
        cfg_btn.connect("clicked", self._on_open_config)
        header.pack_end(cfg_btn)

        self.refresh_btn = Gtk.Button(label="Atualizar")
        self.refresh_btn.connect("clicked", self._on_refresh_clicked)
        header.pack_end(self.refresh_btn)

        # Layout principal
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("main-bg")
        self.add(root)

        # Barra de busca
        search_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_bar.get_style_context().add_class("search-bar")
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Buscar no YouTube… (atalho / ou Ctrl+L)")
        self.search_entry.connect("activate", self._on_search_submit)
        search_bar.pack_start(self.search_entry, True, True, 0)

        search_btn = Gtk.Button(label="Buscar")
        search_btn.get_style_context().add_class("btn-watch")
        search_btn.connect("clicked", self._on_search_submit)
        search_bar.pack_start(search_btn, False, False, 0)
        root.pack_start(search_bar, False, False, 0)

        # Banner de erro (escondido por padrão)
        self.error_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.error_box.set_margin_start(12)
        self.error_box.set_margin_end(12)
        self.error_box.set_margin_top(10)
        self.error_box.get_style_context().add_class("error-banner")
        self.error_label = Gtk.Label()
        self.error_label.set_line_wrap(True)
        self.error_label.set_xalign(0)
        self.error_box.pack_start(self.error_label, True, True, 0)
        self.error_box.set_no_show_all(True)
        root.pack_start(self.error_box, False, False, 0)

        # Spinner / área rolável de vídeos
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(8)
        self.flowbox.set_min_children_per_line(1)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flowbox.set_column_spacing(12)
        self.flowbox.set_row_spacing(12)
        self.flowbox.set_margin_start(12)
        self.flowbox.set_margin_end(12)
        self.flowbox.set_margin_top(12)
        self.flowbox.set_margin_bottom(12)
        self.scrolled.add(self.flowbox)
        root.pack_start(self.scrolled, True, True, 0)

        # Barra de status
        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status_bar.get_style_context().add_class("status-bar")
        self.spinner = Gtk.Spinner()
        status_bar.pack_start(self.spinner, False, False, 0)
        self.status_label = Gtk.Label(label="Pronto.")
        self.status_label.set_xalign(0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        status_bar.pack_start(self.status_label, True, True, 0)
        root.pack_start(status_bar, False, False, 0)

        self._update_active_tab("home")

    def _update_active_tab(self, tab: str) -> None:
        self.current_tab = tab
        for key, btn in self.tab_buttons.items():
            ctx = btn.get_style_context()
            if key == tab:
                ctx.add_class("tab-active")
            else:
                ctx.remove_class("tab-active")

    def _set_loading(self, loading: bool, text: str = "") -> None:
        if loading:
            self.spinner.start()
            self.refresh_btn.set_sensitive(False)
        else:
            self.spinner.stop()
            self.refresh_btn.set_sensitive(True)
        if text:
            self.status_label.set_text(text)

    def _show_error(self, msg: str | None) -> None:
        if msg:
            self.error_label.set_text(msg)
            self.error_label.show()
            self.error_box.show()
        else:
            self.error_box.hide()

    def _clear_grid(self) -> None:
        for child in self.flowbox.get_children():
            self.flowbox.remove(child)

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        focus = self.get_focus()
        in_entry = isinstance(focus, Gtk.Entry)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if (ctrl and event.keyval == Gdk.KEY_l) or (not in_entry and event.keyval == Gdk.KEY_slash):
            self.search_entry.grab_focus()
            return True
        return False

    def _on_tab_clicked(self, _btn: Gtk.Button, key: str) -> None:
        if key == "search":
            q = self.search_entry.get_text().strip() or self.last_query
            if q:
                self.run_search(q, refresh=False)
            else:
                self._update_active_tab("search")
                self._clear_grid()
                self._show_error(None)
                self.status_label.set_text("Digite um termo na barra acima para buscar.")
                self.search_entry.grab_focus()
        else:
            self.load_feed(key, refresh=False)

    def _on_refresh_clicked(self, _btn: Gtk.Button) -> None:
        if self.current_tab == "search":
            q = self.search_entry.get_text().strip() or self.last_query
            if q:
                self.run_search(q, refresh=True)
        else:
            self.load_feed(self.current_tab, refresh=True)

    def _on_search_submit(self, _widget: Gtk.Widget) -> None:
        q = self.search_entry.get_text().strip()
        if q:
            self.run_search(q, refresh=False)

    def _on_quality_changed(self, combo: Gtk.ComboBoxText) -> None:
        q = combo.get_active_id()
        if q:
            self.cfg = backend.save_config({"quality": q})
            self.status_label.set_text(f"Qualidade padrão ajustada para {q}p.")

    def _on_open_config(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.Dialog(
            title="Configurações - YT-Lite",
            transient_for=self,
            flags=0,
        )
        dialog.add_button("Limpar cache", 1)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Salvar", Gtk.ResponseType.OK)
        dialog.set_default_size(420, 220)

        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(12)
        area.set_margin_bottom(10)

        mode_label = Gtk.Label(label="Fonte de cookies (para Recomendações / Inscrições):")
        mode_label.set_xalign(0)
        mode_combo = Gtk.ComboBoxText()
        for k, v in [
            ("auto", "Automático (cookies.txt ou navegador)"),
            ("browser", "Ler direto do navegador"),
            ("file", "Somente cookies.txt"),
            ("none", "Sem cookies (apenas busca)"),
        ]:
            mode_combo.append(k, v)
        mode_combo.set_active_id(str(self.cfg.get("cookie_mode", "auto")))
        area.pack_start(mode_label, False, False, 0)
        area.pack_start(mode_combo, False, False, 0)

        browser_label = Gtk.Label(label="Navegador:")
        browser_label.set_xalign(0)
        browser_combo = Gtk.ComboBoxText()
        for b in sorted(backend.ALLOWED_BROWSERS):
            browser_combo.append(b, b.capitalize())
        browser_combo.set_active_id(str(self.cfg.get("cookie_browser", "firefox")))
        area.pack_start(browser_label, False, False, 0)
        area.pack_start(browser_combo, False, False, 0)

        info_label = Gtk.Label(
            label=f"yt-dlp: {backend.resolve_ytdlp_bin() or 'não encontrado'}\n"
            f"cookies.txt: {backend.COOKIES_FILE}"
        )
        info_label.set_xalign(0)
        info_label.set_line_wrap(True)
        area.pack_start(info_label, False, False, 4)

        dialog.show_all()
        resp = dialog.run()
        if resp == 1:
            self._cache.clear()
            self._thumb_cache.clear()
            self.status_label.set_text("Cache limpo.")
        elif resp == Gtk.ResponseType.OK:
            self.cfg = backend.save_config(
                {
                    "cookie_mode": mode_combo.get_active_id() or "auto",
                    "cookie_browser": browser_combo.get_active_id() or "firefox",
                }
            )
            self._cache.clear()
            self.status_label.set_text("Configurações salvas e cache limpo.")
        dialog.destroy()

    def _play(self, url: str, mode: str) -> None:
        quality = self.quality_combo.get_active_id() or str(self.cfg.get("quality", "720"))
        ok, msg = backend.launch_mpv(url, mode, quality)
        if ok:
            label = "áudio" if mode == "audio" else f"vídeo ({quality}p)"
            self.status_label.set_text(f"Abrindo {label} no mpv…")
        else:
            self._show_error(msg)

    def load_feed(self, feed_type: str, refresh: bool = False) -> None:
        if feed_type not in backend.FEED_URLS:
            return
        self._update_active_tab(feed_type)
        self._show_error(None)
        self.request_seq += 1
        seq = self.request_seq
        cfg = dict(self.cfg)
        limit = int(cfg.get("feed_limit", 24))
        ttl = int(cfg.get("cache_ttl_seconds", 600))
        cache_key = f"feed:{feed_type}:{cfg.get('cookie_mode')}:{cfg.get('cookie_browser')}:{limit}"

        if not refresh and cache_key in self._cache:
            ts, payload = self._cache[cache_key]
            if (time.time() - ts) < ttl:
                self._render_result(payload, from_cache=True)
                return

        self._clear_grid()
        self._set_loading(True, "Carregando lista via yt-dlp…")

        def worker() -> None:
            payload = backend.run_ytdlp_list(backend.FEED_URLS[feed_type], limit, True, cfg)
            if payload.get("ok"):
                self._put_cache(cache_key, payload)
            GLib.idle_add(self._on_fetch_done, seq, payload)

        threading.Thread(target=worker, daemon=True).start()

    def run_search(self, query: str, refresh: bool = False) -> None:
        self._update_active_tab("search")
        self._show_error(None)
        self.last_query = query
        self.request_seq += 1
        seq = self.request_seq
        cfg = dict(self.cfg)
        limit = int(cfg.get("search_limit", 20))
        ttl = int(cfg.get("cache_ttl_seconds", 600))
        cache_key = f"search:{query.lower()}:{limit}"

        if not refresh and cache_key in self._cache:
            ts, payload = self._cache[cache_key]
            if (time.time() - ts) < ttl:
                self._render_result(payload, from_cache=True)
                return

        self._clear_grid()
        self._set_loading(True, f"Buscando \"{query}\"…")

        def worker() -> None:
            payload = backend.run_ytdlp_list(f"ytsearch{limit}:{query}", limit, False, cfg)
            if payload.get("ok"):
                self._put_cache(cache_key, payload)
            GLib.idle_add(self._on_fetch_done, seq, payload)

        threading.Thread(target=worker, daemon=True).start()

    def _put_cache(self, key: str, payload: dict[str, Any]) -> None:
        if len(self._cache) >= 30 and key not in self._cache:
            oldest = min(self._cache, key=lambda k: self._cache[k][0])
            self._cache.pop(oldest, None)
        self._cache[key] = (time.time(), payload)

    def _on_fetch_done(self, seq: int, payload: dict[str, Any]) -> bool:
        if seq != self.request_seq:
            return False
        self._render_result(payload, from_cache=False)
        return False

    def _render_result(self, payload: dict[str, Any], from_cache: bool) -> None:
        self._set_loading(False)
        self._clear_grid()
        if not payload.get("ok"):
            self._show_error(payload.get("error") or "Erro ao carregar vídeos.")
            self.status_label.set_text("Falha ao carregar lista.")
            return

        items = payload.get("items") or []
        if not items:
            self.status_label.set_text("Nenhum vídeo encontrado nessa aba.")
            return

        src = payload.get("cookie_source") or ""
        mode_str = "cache" if from_cache else "ao vivo"
        self.status_label.set_text(
            f"{len(items)} vídeos" + (f" • {src}" if src else "") + f" ({mode_str})"
        )

        thumb_jobs: list[tuple[list[str], str, Gtk.Image]] = []
        for item in items:
            card, img_widget = self._make_card(item)
            self.flowbox.add(card)
            candidates = self._thumb_candidates(item)
            cache_key = item.get("id") or (candidates[0] if candidates else "")
            if candidates:
                cached_pb = self._thumb_cache.get(cache_key)
                if cached_pb is not None:
                    img_widget.set_from_pixbuf(cached_pb)
                else:
                    thumb_jobs.append((candidates, cache_key, img_widget))

        self.flowbox.show_all()

        if thumb_jobs:
            seq = self.request_seq
            threading.Thread(
                target=self._load_thumbs_worker,
                args=(seq, thumb_jobs),
                daemon=True,
            ).start()

    @staticmethod
    def _thumb_candidates(item: dict[str, Any]) -> list[str]:
        urls: list[str] = []
        vid = (item.get("id") or "").strip()
        if vid:
            # JPEG puro (320x180 e fallback 480x360), evita WebP do YouTube
            urls.append(f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg")
            urls.append(f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
        raw_thumb = (item.get("thumbnail") or "").strip()
        if raw_thumb and raw_thumb.startswith(("https://", "http://")) and raw_thumb not in urls:
            urls.append(raw_thumb)
        return urls

    def _load_thumbs_worker(
        self, seq: int, jobs: list[tuple[list[str], str, Gtk.Image]]
    ) -> None:
        proxy = str(self.cfg.get("proxy") or "").strip()
        opener = (
            urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
            if proxy
            else urllib.request.build_opener()
        )
        for urls, cache_key, img_widget in jobs:
            if seq != self.request_seq:
                return
            for url in urls:
                try:
                    req = urllib.request.Request(
                        url,
                        headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
                            "Accept": "image/jpeg,image/*;q=0.8",
                        },
                    )
                    with opener.open(req, timeout=8) as resp:
                        raw = resp.read()
                    loader = GdkPixbuf.PixbufLoader()
                    loader.set_size(THUMB_W, THUMB_H)
                    loader.write(raw)
                    loader.close()
                    pb = loader.get_pixbuf()
                    if pb is not None:
                        if len(self._thumb_cache) >= 120 and cache_key not in self._thumb_cache:
                            self._thumb_cache.pop(next(iter(self._thumb_cache)), None)
                        self._thumb_cache[cache_key] = pb
                        GLib.idle_add(self._set_thumb, seq, img_widget, pb)
                        break
                except Exception:
                    continue

    def _set_thumb(self, seq: int, img_widget: Gtk.Image, pb: GdkPixbuf.Pixbuf) -> bool:
        if seq == self.request_seq:
            img_widget.set_from_pixbuf(pb)
        return False

    def _make_card(self, item: dict[str, Any]) -> tuple[Gtk.Widget, Gtk.Image]:
        url = item["url"]
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.set_size_request(THUMB_W, -1)
        card.get_style_context().add_class("card")

        # Thumbnail clicável com badge de duração
        event_box = Gtk.EventBox()
        event_box.connect(
            "button-press-event",
            lambda _w, e: self._play(url, "video") if e.button == 1 else None,
        )

        overlay = Gtk.Overlay()
        img = Gtk.Image()
        img.set_size_request(THUMB_W, THUMB_H)
        overlay.add(img)

        duration = item.get("duration") or ""
        if duration:
            dur_lbl = Gtk.Label(label=duration)
            dur_lbl.get_style_context().add_class("duration-badge")
            if item.get("is_live"):
                dur_lbl.get_style_context().add_class("live-badge")
            dur_lbl.set_halign(Gtk.Align.END)
            dur_lbl.set_valign(Gtk.Align.END)
            dur_lbl.set_margin_end(6)
            dur_lbl.set_margin_bottom(6)
            overlay.add_overlay(dur_lbl)

        event_box.add(overlay)
        card.pack_start(event_box, False, False, 0)

        # Texto + botões
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        body.set_margin_start(8)
        body.set_margin_end(8)
        body.set_margin_top(6)
        body.set_margin_bottom(8)

        title_lbl = Gtk.Label(label=item.get("title") or "Sem título")
        title_lbl.get_style_context().add_class("card-title")
        title_lbl.set_xalign(0)
        title_lbl.set_line_wrap(True)
        title_lbl.set_lines(2)
        title_lbl.set_max_width_chars(28)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.set_tooltip_text(item.get("title") or "")
        body.pack_start(title_lbl, False, False, 0)

        channel_lbl = Gtk.Label(label=item.get("channel") or "YouTube")
        channel_lbl.get_style_context().add_class("card-channel")
        channel_lbl.set_xalign(0)
        channel_lbl.set_max_width_chars(30)
        channel_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        body.pack_start(channel_lbl, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        actions.set_margin_top(4)

        watch_btn = Gtk.Button(label="Assistir")
        watch_btn.get_style_context().add_class("btn-watch")
        watch_btn.connect("clicked", lambda _b: self._play(url, "video"))

        audio_btn = Gtk.Button(label="Só áudio")
        audio_btn.get_style_context().add_class("btn-audio")
        audio_btn.connect("clicked", lambda _b: self._play(url, "audio"))

        actions.pack_start(watch_btn, True, True, 0)
        actions.pack_start(audio_btn, True, True, 0)
        body.pack_start(actions, False, False, 0)

        card.pack_start(body, True, True, 0)
        return card, img


def main() -> None:
    os.environ.setdefault("GDK_BACKEND", "x11,wayland")
    win = YTLiteWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
