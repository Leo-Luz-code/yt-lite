#!/usr/bin/env python3
"""YT-Lite Desktop: app nativo GTK3 com paridade total de recursos com a versão web."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import app as backend  # noqa: E402

THUMB_W = 272
THUMB_H = 153
ICON_FILE = BASE_DIR / "yt-lite.svg"
SPEED_PRESETS = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0)
VIEW_CACHE_TTL = 30.0
VIEW_CACHE_MAX = 8
THUMB_CACHE_MAX = 160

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
.player-bar {
    background-color: #141820;
    border-bottom: 1px solid #262b38;
    padding: 6px 12px;
}
.ctrl-btn {
    background: #222631;
    color: #eef1f7;
    border: 1px solid #2c313f;
    border-radius: 6px;
    padding: 3px 7px;
    min-height: 24px;
    min-width: 24px;
    font-size: 12px;
}
.ctrl-btn:hover {
    background: #2b303e;
}
.ctrl-active {
    background: #ef4444;
    border-color: #ef4444;
    color: #ffffff;
    font-weight: 600;
}
.ctrl-active:hover {
    background: #dc2626;
}
.ctrl-label {
    color: #9aa3b2;
    font-size: 11px;
}
.ctrl-readout {
    color: #eef1f7;
    font-weight: 600;
    font-size: 11px;
}
.ctrl-sep {
    background-color: #2c313f;
    min-width: 1px;
}
.badge {
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid #2c313f;
    background: #181b22;
    color: #9aa3b2;
}
.badge-ok {
    color: #86efac;
    border-color: rgba(34, 197, 94, 0.35);
}
.badge-missing {
    color: #fca5a5;
    border-color: rgba(239, 68, 68, 0.45);
}
.badge-dl {
    color: #93c5fd;
    border-color: rgba(59, 130, 246, 0.45);
    background: rgba(59, 130, 246, 0.12);
}
.danger-ghost {
    color: #fca5a5;
    border: 1px solid rgba(239, 68, 68, 0.35);
    background: rgba(239, 68, 68, 0.08);
    border-radius: 6px;
    padding: 4px 10px;
}
.danger-ghost:hover {
    background: rgba(239, 68, 68, 0.22);
    border-color: rgba(239, 68, 68, 0.6);
}
.card {
    background-color: #181b22;
    border: 1px solid #2a2f3d;
    border-radius: 10px;
}
.card:hover {
    border-color: #465069;
}
.thumb-placeholder {
    background-color: #12151c;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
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
    border: 1px solid #ef4444;
    border-radius: 6px;
    font-weight: 600;
    padding: 4px 8px;
    font-size: 12px;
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
    font-size: 12px;
}
.btn-audio:hover {
    background: #2d3342;
}
.btn-sub {
    background: #14171f;
    color: #9aa3b2;
    border: 1px solid #262b38;
    border-radius: 6px;
    padding: 3px 6px;
    min-height: 22px;
    font-size: 11px;
}
.btn-sub:hover {
    color: #eef1f7;
    background: #232836;
}
.btn-fav-saved {
    color: #fbbf24;
    border-color: rgba(251, 191, 36, 0.45);
    background: rgba(251, 191, 36, 0.12);
}
.tab-btn {
    border-radius: 6px;
    padding: 4px 9px;
    font-size: 12px;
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
.install-banner {
    background: #241f14;
    border: 1px solid #856404;
    color: #fde68a;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}
.error-banner {
    background: #2a1719;
    border: 1px solid #7f2930;
    color: #fecaca;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}
.empty-box {
    color: #9aa3b2;
    font-size: 14px;
}
.toast {
    background-color: #1f2937;
    color: #ffffff;
    border: 1px solid #374151;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12px;
}
scale trough {
    background-color: #2c313f;
    min-height: 4px;
    border-radius: 4px;
}
scale highlight {
    background-color: #ef4444;
    border-radius: 4px;
}
scale slider {
    background-color: #eef1f7;
    min-width: 12px;
    min-height: 12px;
    border-radius: 999px;
}
"""


def _format_speed_label(speed: float) -> str:
    return f"{speed:.2f}x"


class YTLiteWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="YT-Lite")
        self.set_default_size(1160, 720)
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
        self._view_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._thumb_cache: OrderedDict[str, GdkPixbuf.Pixbuf] = OrderedDict()
        self._prefetched: set[str] = set()
        self._saved_urls: set[str] = set()

        self._current_vol = max(0, min(150, int(self.cfg.get("volume", 100))))
        self._current_speed = max(0.25, min(3.0, round(float(self.cfg.get("speed", 1.0)), 2)))
        self._sub_lang = str(self.cfg.get("sub_lang", "off")).lower()
        if self._sub_lang not in backend.ALLOWED_SUB_LANGS:
            self._sub_lang = "off"
        self._audio_norm = bool(self.cfg.get("audio_norm", False))
        self._pip_active = bool(backend._mpv._pip_active)
        self._sleep_remaining_sec = int(backend._mpv.get_sleep_remaining())
        self._updating_vol_ui = False

        self._vol_debounce_id: int | None = None
        self._sleep_source_id: int | None = None
        self._dl_poll_source_id: int | None = None
        self._toast_source_id: int | None = None
        self._hover_prefetch_id: int | None = None
        self._known_dl_states: dict[str, str] = {}
        self._tool_status: dict[str, str | None] = {"mpv": None, "yt_dlp": None}

        self._apply_theme()
        self._build_ui()
        self._sync_favorites_local()
        self._sync_volume_ui(self._current_vol)
        self._sync_speed_ui(self._current_speed)
        self._sync_extra_ui(
            sub_lang=self._sub_lang,
            audio_norm=self._audio_norm,
            pip=self._pip_active,
            sleep_remaining_sec=self._sleep_remaining_sec,
        )

        if bool(self.cfg.get("window_maximized", False)):
            self.maximize()

        self.connect("key-press-event", self._on_key_press)
        self.connect("delete-event", self._on_delete_event)
        self.connect("destroy", self._on_destroy)

        # Carrega versões/warmup em background sem travar a abertura da janela
        threading.Thread(target=self._refresh_status_worker, daemon=True).start()

        # Modo anônimo abre direto na busca (igual à versão web)
        if self.cfg.get("cookie_mode") == "none":
            self._show_empty_search()
            GLib.idle_add(self.search_entry.grab_focus)
        else:
            self.load_feed("home", refresh=False)

    # ------------------------------------------------------------------
    # Ciclo de vida & tema
    # ------------------------------------------------------------------
    def _on_delete_event(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        gdk_win = self.get_window()
        is_max = bool(
            gdk_win is not None and (gdk_win.get_state() & Gdk.WindowState.MAXIMIZED)
        )
        self.cfg = backend.save_config({"window_maximized": is_max})
        return False

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._clear_timer("_vol_debounce_id")
        self._clear_timer("_sleep_source_id")
        self._clear_timer("_dl_poll_source_id")
        self._clear_timer("_toast_source_id")
        self._clear_timer("_hover_prefetch_id")

    def _clear_timer(self, attr: str) -> None:
        src_id = getattr(self, attr, None)
        if src_id is not None:
            GLib.source_remove(src_id)
            setattr(self, attr, None)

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

    # ------------------------------------------------------------------
    # Construção da UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("YT-Lite")
        self.set_titlebar(header)

        # Abas na HeaderBar
        self.tab_buttons: dict[str, Gtk.Button] = {}
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        for key, label in [
            ("home", "Recomendações"),
            ("subs", "Inscrições"),
            ("watchlater", "Assistir depois"),
            ("saved", "⭐ Salvos"),
            ("search", "Busca"),
        ]:
            btn = Gtk.Button(label=label)
            btn.get_style_context().add_class("tab-btn")
            btn.connect("clicked", self._on_tab_clicked, key)
            tab_box.pack_start(btn, False, False, 0)
            self.tab_buttons[key] = btn
        header.pack_start(tab_box)

        # Controles à direita da HeaderBar
        self.panic_btn = Gtk.Button(label="Limpar rastro")
        self.panic_btn.get_style_context().add_class("danger-ghost")
        self.panic_btn.set_tooltip_text("Limpar caches em RAM e encerrar o mpv (Shift+Delete)")
        self.panic_btn.connect("clicked", lambda _b: self.trigger_panic())
        header.pack_end(self.panic_btn)

        cfg_btn = Gtk.Button(label="Config")
        cfg_btn.connect("clicked", self._on_open_config)
        header.pack_end(cfg_btn)

        self.refresh_btn = Gtk.Button(label="Atualizar")
        self.refresh_btn.set_tooltip_text("Recarregar sem cache")
        self.refresh_btn.connect("clicked", self._on_refresh_clicked)
        header.pack_end(self.refresh_btn)

        self.quality_combo = Gtk.ComboBoxText()
        for q in ("1080", "720", "480", "360"):
            self.quality_combo.append(q, f"{q}p")
        self.quality_combo.set_active_id(str(self.cfg.get("quality", "720")))
        self.quality_combo.set_tooltip_text("Qualidade máxima no mpv")
        self.quality_combo.connect("changed", self._on_quality_changed)
        header.pack_end(self.quality_combo)

        # Overlay raiz para o toast flutuante
        self.root_overlay = Gtk.Overlay()
        self.add(self.root_overlay)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("main-bg")
        self.root_overlay.add(root)

        # Barra de busca + badges de status
        search_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_bar.get_style_context().add_class("search-bar")

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Buscar ou colar link do YouTube… (atalho / ou Ctrl+L)")
        self.search_entry.connect("activate", self._on_search_submit)
        search_bar.pack_start(self.search_entry, True, True, 0)

        search_btn = Gtk.Button(label="Buscar")
        search_btn.get_style_context().add_class("btn-watch")
        search_btn.connect("clicked", self._on_search_submit)
        search_bar.pack_start(search_btn, False, False, 0)

        self.mpv_badge = Gtk.Label(label="mpv: …")
        self.mpv_badge.get_style_context().add_class("badge")
        search_bar.pack_start(self.mpv_badge, False, False, 0)

        self.ytdlp_badge = Gtk.Label(label="yt-dlp: …")
        self.ytdlp_badge.get_style_context().add_class("badge")
        search_bar.pack_start(self.ytdlp_badge, False, False, 0)

        self.dl_badge = Gtk.Label(label="⬇ …")
        self.dl_badge.get_style_context().add_class("badge")
        self.dl_badge.get_style_context().add_class("badge-dl")
        self.dl_badge.set_no_show_all(True)
        search_bar.pack_start(self.dl_badge, False, False, 0)

        root.pack_start(search_bar, False, False, 0)

        # Barra de controle ao vivo do mpv (2 linhas compactas se preciso — aqui em 1 barra fluida com quebra limpa)
        self._build_player_bar(root)

        # Banner de dependências faltando
        self.install_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.install_box.set_margin_start(12)
        self.install_box.set_margin_end(12)
        self.install_box.set_margin_top(10)
        self.install_box.get_style_context().add_class("install-banner")
        self.install_label = Gtk.Label()
        self.install_label.set_line_wrap(True)
        self.install_label.set_selectable(True)
        self.install_label.set_xalign(0)
        self.install_box.pack_start(self.install_label, True, True, 0)
        self.install_box.set_no_show_all(True)
        root.pack_start(self.install_box, False, False, 0)

        # Banner de erro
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

        # Área principal rolável (grid + estado vazio)
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        content_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.empty_box.set_halign(Gtk.Align.CENTER)
        self.empty_box.set_margin_top(48)
        self.empty_box.set_margin_bottom(24)
        self.empty_box.set_margin_start(16)
        self.empty_box.set_margin_end(16)
        self.empty_label = Gtk.Label()
        self.empty_label.get_style_context().add_class("empty-box")
        self.empty_label.set_line_wrap(True)
        self.empty_label.set_justify(Gtk.Justification.CENTER)
        self.empty_box.pack_start(self.empty_label, False, False, 0)

        self.empty_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.empty_actions.set_halign(Gtk.Align.CENTER)
        go_search_btn = Gtk.Button(label="Ir para Busca (/)")
        go_search_btn.get_style_context().add_class("btn-watch")
        go_search_btn.connect("clicked", self._on_empty_go_search)
        anon_btn = Gtk.Button(label="Usar Modo Anônimo (Sem Cookies)")
        anon_btn.connect("clicked", self._on_empty_enable_anon)
        self.empty_actions.pack_start(go_search_btn, False, False, 0)
        self.empty_actions.pack_start(anon_btn, False, False, 0)
        self.empty_actions.set_no_show_all(True)
        self.empty_box.pack_start(self.empty_actions, False, False, 0)
        self.empty_box.set_no_show_all(True)
        content_vbox.pack_start(self.empty_box, False, False, 0)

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
        content_vbox.pack_start(self.flowbox, True, True, 0)

        self.scrolled.add(content_vbox)
        root.pack_start(self.scrolled, True, True, 0)

        # Barra de status inferior
        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status_bar.get_style_context().add_class("status-bar")
        self.spinner = Gtk.Spinner()
        status_bar.pack_start(self.spinner, False, False, 0)
        self.status_label = Gtk.Label(label="Pronto.")
        self.status_label.set_xalign(0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        status_bar.pack_start(self.status_label, True, True, 0)
        root.pack_start(status_bar, False, False, 0)

        # Toast flutuante no canto inferior direito
        self.toast_label = Gtk.Label()
        self.toast_label.get_style_context().add_class("toast")
        self.toast_label.set_halign(Gtk.Align.END)
        self.toast_label.set_valign(Gtk.Align.END)
        self.toast_label.set_margin_end(16)
        self.toast_label.set_margin_bottom(38)
        self.toast_label.set_line_wrap(True)
        self.toast_label.set_max_width_chars(56)
        self.toast_label.set_no_show_all(True)
        self.root_overlay.add_overlay(self.toast_label)
        self.root_overlay.set_overlay_pass_through(self.toast_label, True)

        self._update_active_tab("home")

    def _make_ctrl_btn(self, label: str, tooltip: str, callback) -> Gtk.Button:
        btn = Gtk.Button(label=label)
        btn.get_style_context().add_class("ctrl-btn")
        btn.set_tooltip_text(tooltip)
        btn.connect("clicked", callback)
        return btn

    def _build_player_bar(self, parent: Gtk.Box) -> None:
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        bar.get_style_context().add_class("player-bar")

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        # Transporte
        for label, tip, cmd in [
            ("⏮", "Faixa anterior na fila", "prev"),
            ("-10s", "Voltar 10 segundos", "seek_back"),
            ("⏯", "Pausar / Continuar no mpv", "pause"),
            ("+10s", "Avançar 10 segundos", "seek_fwd"),
            ("⏭", "Próxima faixa na fila", "next"),
        ]:
            row1.pack_start(
                self._make_ctrl_btn(label, tip, lambda _b, c=cmd: self._send_mpv_control({"cmd": c})),
                False,
                False,
                0,
            )

        sep1 = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep1.get_style_context().add_class("ctrl-sep")
        row1.pack_start(sep1, False, False, 4)

        # Volume (0% - 150%, roda do mouse + slider)
        vol_event = Gtk.EventBox()
        vol_event.add_events(Gdk.EventMask.SCROLL_MASK)
        vol_event.connect("scroll-event", self._on_volume_scroll)
        vol_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        vol_box.set_tooltip_text("Ajustar volume (arraste ou use a roda do mouse: 0% a 150%)")

        self.mute_btn = self._make_ctrl_btn(
            "🔊", "Mutar / Desmutar (M no mpv)", lambda _b: self._send_mpv_control({"cmd": "mute"})
        )
        vol_box.pack_start(self.mute_btn, False, False, 0)

        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 5)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_size_request(110, -1)
        self.vol_scale.set_value(self._current_vol)
        self.vol_scale.connect("value-changed", self._on_volume_changed)
        self.vol_scale.connect("scroll-event", self._on_volume_scroll)
        vol_box.pack_start(self.vol_scale, False, False, 0)

        self.vol_label = Gtk.Label(label="100%")
        self.vol_label.get_style_context().add_class("ctrl-readout")
        self.vol_label.set_width_chars(5)
        vol_box.pack_start(self.vol_label, False, False, 0)

        vol_event.add(vol_box)
        row1.pack_start(vol_event, False, False, 0)

        sep2 = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep2.get_style_context().add_class("ctrl-sep")
        row1.pack_start(sep2, False, False, 4)

        # Velocidade (0.25x - 3.00x)
        spd_lbl_title = Gtk.Label(label="Vel:")
        spd_lbl_title.get_style_context().add_class("ctrl-label")
        row1.pack_start(spd_lbl_title, False, False, 0)

        row1.pack_start(
            self._make_ctrl_btn(
                "-",
                "Reduzir 0.25x ([ no mpv)",
                lambda _b: self._push_speed(round((self._current_speed - 0.25) * 4) / 4),
            ),
            False,
            False,
            0,
        )
        self.speed_label = Gtk.Label(label="1.00x")
        self.speed_label.get_style_context().add_class("ctrl-readout")
        self.speed_label.set_width_chars(6)
        row1.pack_start(self.speed_label, False, False, 0)

        row1.pack_start(
            self._make_ctrl_btn(
                "+",
                "Aumentar 0.25x (] no mpv)",
                lambda _b: self._push_speed(round((self._current_speed + 0.25) * 4) / 4),
            ),
            False,
            False,
            0,
        )

        self.speed_pills: dict[float, Gtk.Button] = {}
        for p in SPEED_PRESETS:
            txt = f"{int(p)}x" if p.is_integer() else f"{p:g}x"
            btn = self._make_ctrl_btn(
                txt, f"Velocidade {txt}", lambda _b, val=p: self._push_speed(val)
            )
            row1.pack_start(btn, False, False, 0)
            self.speed_pills[p] = btn

        bar.pack_start(row1, False, False, 0)

        # Extras (sempre visíveis sem estourar em telas menores)
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self.pip_btn = self._make_ctrl_btn(
            "📌 PiP",
            "Alternar Mini-Player sempre no topo (T no mpv)",
            lambda _b: self._send_mpv_control({"cmd": "pip"}),
        )
        self.cc_btn = self._make_ctrl_btn(
            "💬 CC: OFF",
            "Alternar legendas do YouTube: OFF → PT → EN",
            self._on_cc_clicked,
        )
        self.norm_btn = self._make_ctrl_btn(
            "🎙️ Voz",
            "Normalizador de voz dynaudnorm para áudio baixo/podcasts (N no mpv)",
            lambda _b: self._send_mpv_control({"audio_norm": not self._audio_norm}),
        )
        self.ab_btn = self._make_ctrl_btn(
            "🔁 A-B",
            "Marcar ponto A, ponto B e repetir trecho (B no mpv)",
            lambda _b: self._send_mpv_control({"cmd": "ab_loop"}),
        )
        self.shot_btn = self._make_ctrl_btn(
            "📷 Print",
            "Salvar captura de frame limpa em Imagens/YT-Lite",
            lambda _b: self._send_mpv_control({"cmd": "screenshot"}),
        )
        self.sleep_btn = self._make_ctrl_btn(
            "🌙 Timer",
            "Sleep Timer: alterna OFF → 15m → 30m → 60m → OFF",
            self._on_sleep_clicked,
        )

        for b in (self.pip_btn, self.cc_btn, self.norm_btn, self.ab_btn, self.shot_btn, self.sleep_btn):
            row2.pack_start(b, False, False, 0)

        bar.pack_start(row2, False, False, 0)
        parent.pack_start(bar, False, False, 0)

    # ------------------------------------------------------------------
    # Toast, banners, status e abas
    # ------------------------------------------------------------------
    def show_toast(self, message: str) -> None:
        self.toast_label.set_text(message)
        self.toast_label.show()
        self._clear_timer("_toast_source_id")
        self._toast_source_id = GLib.timeout_add(2800, self._hide_toast)

    def _hide_toast(self) -> bool:
        self.toast_label.hide()
        self._toast_source_id = None
        return False

    def _update_active_tab(self, tab: str) -> None:
        self.current_tab = tab
        for key, btn in self.tab_buttons.items():
            ctx = btn.get_style_context()
            if key == tab:
                ctx.add_class("tab-active")
            else:
                ctx.remove_class("tab-active")

    def _update_saved_tab_label(self) -> None:
        count = len(self._saved_urls)
        self.tab_buttons["saved"].set_label(f"⭐ Salvos ({count})" if count > 0 else "⭐ Salvos")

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

    def _show_empty(self, message: str, with_quick_actions: bool = False) -> None:
        self.empty_label.set_text(message)
        self.empty_label.show()
        if with_quick_actions:
            self.empty_actions.show_all()
        else:
            self.empty_actions.hide()
        self.empty_box.show()

    def _hide_empty(self) -> None:
        self.empty_box.hide()

    def _clear_grid(self) -> None:
        for child in self.flowbox.get_children():
            self.flowbox.remove(child)

    def _refresh_status_worker(self) -> None:
        mpv_ver = backend.get_tool_version("mpv")
        ytdlp_ver = backend.get_tool_version("yt-dlp")
        # Pré-aquece yt_dlp em segundo plano igual ao app.py
        if backend.HAS_INPROC_YTDLP:
            try:
                backend._get_ytdlp()
                ytdlp_ver = backend.get_tool_version("yt-dlp")
            except Exception:
                pass
        GLib.idle_add(self._apply_tool_status, mpv_ver, ytdlp_ver)

    def _apply_tool_status(self, mpv_ver: str | None, ytdlp_ver: str | None) -> bool:
        self._tool_status["mpv"] = mpv_ver
        self._tool_status["yt_dlp"] = ytdlp_ver

        mpv_ok = bool(mpv_ver)
        ytdlp_ok = bool(ytdlp_ver)

        self.mpv_badge.set_text("mpv: ok" if mpv_ok else "mpv: faltando")
        ctx = self.mpv_badge.get_style_context()
        ctx.remove_class("badge-ok")
        ctx.remove_class("badge-missing")
        ctx.add_class("badge-ok" if mpv_ok else "badge-missing")

        in_mem = " (RAM)" if backend.HAS_INPROC_YTDLP else ""
        self.ytdlp_badge.set_text(f"yt-dlp: ok{in_mem}" if ytdlp_ok else "yt-dlp: faltando")
        yctx = self.ytdlp_badge.get_style_context()
        yctx.remove_class("badge-ok")
        yctx.remove_class("badge-missing")
        yctx.add_class("badge-ok" if ytdlp_ok else "badge-missing")

        if not mpv_ok or not ytdlp_ok:
            cmd = (
                "winget install yt-dlp.yt-dlp mpv-player.mpv-CI.MSVC"
                if os.name == "nt"
                else "sudo apt update && sudo apt install -y mpv yt-dlp"
            )
            self.install_label.set_text(
                f"Faltam dependências para rodar vídeos e carregar feeds. Execute: {cmd}"
            )
            self.install_label.show()
            self.install_box.show()
        else:
            self.install_box.hide()
        return False

    # ------------------------------------------------------------------
    # Atalhos & eventos principais
    # ------------------------------------------------------------------
    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        focus = self.get_focus()
        in_entry = isinstance(focus, Gtk.Entry)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        if shift and event.keyval == Gdk.KEY_Delete:
            self.trigger_panic()
            return True
        if (ctrl and event.keyval == Gdk.KEY_l) or (not in_entry and event.keyval == Gdk.KEY_slash):
            self.search_entry.grab_focus()
            return True
        return False

    def _on_empty_go_search(self, _btn: Gtk.Button) -> None:
        q = self.last_query or self.search_entry.get_text().strip()
        if q:
            self.run_search(q, refresh=False)
        else:
            self._show_empty_search()
        self.search_entry.grab_focus()

    def _on_empty_enable_anon(self, _btn: Gtk.Button) -> None:
        self.cfg = backend.save_config({"cookie_mode": "none"})
        self._view_cache.clear()
        self.show_toast("Modo anônimo ativado (sem cookies).")
        self._show_empty_search()
        self.search_entry.grab_focus()

    def _show_empty_search(self) -> None:
        self._update_active_tab("search")
        self._show_error(None)
        self._clear_grid()
        self._set_loading(False, "Pronto.")
        self._show_empty("Digite um termo ou cole um link do YouTube na barra acima.", False)

    def _on_tab_clicked(self, _btn: Gtk.Button, key: str) -> None:
        if key == "search":
            q = self.search_entry.get_text().strip() or self.last_query
            if q:
                self.run_search(q, refresh=False)
            else:
                self._show_empty_search()
                self.search_entry.grab_focus()
        elif key == "saved":
            self.load_saved_tab()
        else:
            self.load_feed(key, refresh=False)

    def _on_refresh_clicked(self, _btn: Gtk.Button) -> None:
        if self.current_tab == "search":
            q = self.search_entry.get_text().strip() or self.last_query
            if q:
                self.run_search(q, refresh=True)
        elif self.current_tab == "saved":
            self.load_saved_tab()
        else:
            self.load_feed(self.current_tab, refresh=True)

    def _on_search_submit(self, _widget: Gtk.Widget) -> None:
        q = self.search_entry.get_text().strip()
        if q:
            self.run_search(q, refresh=False)
        else:
            self._show_empty_search()

    def _on_quality_changed(self, combo: Gtk.ComboBoxText) -> None:
        q = combo.get_active_id()
        if q and q != str(self.cfg.get("quality", "720")):
            self.cfg = backend.save_config({"quality": q})
            self._prefetched.clear()
            self.show_toast(f"Qualidade padrão ajustada para {q}p.")

    # ------------------------------------------------------------------
    # Controles ao vivo do mpv (IPC em thread separada)
    # ------------------------------------------------------------------
    def _sync_volume_ui(self, val: int) -> None:
        v = max(0, min(150, int(round(val))))
        self._current_vol = v
        self._updating_vol_ui = True
        self.vol_scale.set_value(v)
        self._updating_vol_ui = False
        self.vol_label.set_text(f"{v}%")
        self.mute_btn.set_label("🔇" if v == 0 else "🔊")

    def _sync_speed_ui(self, val: float) -> None:
        s = max(0.25, min(3.0, round(float(val), 2)))
        self._current_speed = s
        self.speed_label.set_text(_format_speed_label(s))
        for p, btn in self.speed_pills.items():
            ctx = btn.get_style_context()
            if abs(p - s) < 0.01:
                ctx.add_class("ctrl-active")
            else:
                ctx.remove_class("ctrl-active")

    def _sync_extra_ui(
        self,
        sub_lang: str | None = None,
        audio_norm: bool | None = None,
        pip: bool | None = None,
        ab_state: str | None = None,
        sleep_remaining_sec: int | None = None,
    ) -> None:
        if sub_lang is not None:
            self._sub_lang = sub_lang
            self.cc_btn.set_label(f"💬 CC: {sub_lang.upper()}")
            ctx = self.cc_btn.get_style_context()
            if sub_lang != "off":
                ctx.add_class("ctrl-active")
            else:
                ctx.remove_class("ctrl-active")

        if audio_norm is not None:
            self._audio_norm = bool(audio_norm)
            ctx = self.norm_btn.get_style_context()
            if self._audio_norm:
                ctx.add_class("ctrl-active")
            else:
                ctx.remove_class("ctrl-active")

        if pip is not None:
            self._pip_active = bool(pip)
            ctx = self.pip_btn.get_style_context()
            if self._pip_active:
                ctx.add_class("ctrl-active")
            else:
                ctx.remove_class("ctrl-active")

        if ab_state is not None:
            ctx = self.ab_btn.get_style_context()
            if ab_state == "a":
                self.ab_btn.set_label("🔁 A…")
                ctx.add_class("ctrl-active")
            elif ab_state == "ab":
                self.ab_btn.set_label("🔁 A↔B")
                ctx.add_class("ctrl-active")
            else:
                self.ab_btn.set_label("🔁 A-B")
                ctx.remove_class("ctrl-active")

        if sleep_remaining_sec is not None:
            self._set_sleep_countdown(sleep_remaining_sec)

    def _set_sleep_countdown(self, secs: int) -> None:
        self._clear_timer("_sleep_source_id")
        self._sleep_remaining_sec = max(0, int(secs))
        self._render_sleep_button()
        if self._sleep_remaining_sec > 0:
            self._sleep_source_id = GLib.timeout_add(1000, self._on_sleep_tick)

    def _render_sleep_button(self) -> None:
        ctx = self.sleep_btn.get_style_context()
        if self._sleep_remaining_sec > 0:
            mins, secs = divmod(self._sleep_remaining_sec, 60)
            self.sleep_btn.set_label(f"🌙 {mins}:{secs:02d}")
            ctx.add_class("ctrl-active")
        else:
            self.sleep_btn.set_label("🌙 Timer")
            ctx.remove_class("ctrl-active")

    def _on_sleep_tick(self) -> bool:
        self._sleep_remaining_sec = max(0, self._sleep_remaining_sec - 1)
        self._render_sleep_button()
        if self._sleep_remaining_sec <= 0:
            self._sleep_source_id = None
            self.show_toast("🌙 Sleep Timer finalizado — mpv encerrado.")
            return False
        return True

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_vol_ui:
            return
        v = max(0, min(150, int(round(scale.get_value() / 5.0) * 5)))
        self._current_vol = v
        self.vol_label.set_text(f"{v}%")
        self.mute_btn.set_label("🔇" if v == 0 else "🔊")
        self._clear_timer("_vol_debounce_id")
        self._vol_debounce_id = GLib.timeout_add(45, self._flush_volume)

    def _flush_volume(self) -> bool:
        self._vol_debounce_id = None
        self._send_mpv_control({"volume": self._current_vol})
        return False

    def _on_volume_scroll(self, _widget: Gtk.Widget, event: Gdk.EventScroll) -> bool:
        step = 0
        if event.direction == Gdk.ScrollDirection.UP:
            step = 5
        elif event.direction == Gdk.ScrollDirection.DOWN:
            step = -5
        elif event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, _dx, dy = event.get_scroll_deltas()
            if ok and dy != 0:
                step = 5 if dy < 0 else -5
        if step != 0:
            new_vol = max(0, min(150, self._current_vol + step))
            self._sync_volume_ui(new_vol)
            self._clear_timer("_vol_debounce_id")
            self._vol_debounce_id = GLib.timeout_add(45, self._flush_volume)
        return True

    def _push_speed(self, val: float) -> None:
        self._sync_speed_ui(val)
        self._send_mpv_control({"speed": self._current_speed})

    def _on_cc_clicked(self, _btn: Gtk.Button) -> None:
        order = ("off", "pt", "en")
        idx = order.index(self._sub_lang) if self._sub_lang in order else 0
        nxt = order[(idx + 1) % len(order)]
        self._send_mpv_control({"sub_lang": nxt})

    def _on_sleep_clicked(self, _btn: Gtk.Button) -> None:
        rem_min = self._sleep_remaining_sec / 60.0
        if rem_min <= 0:
            next_min = 15
        elif rem_min <= 15:
            next_min = 30
        elif rem_min <= 30:
            next_min = 60
        else:
            next_min = 0
        self._send_mpv_control({"sleep_minutes": next_min})

    def _send_mpv_control(self, payload: dict[str, Any]) -> None:
        def worker() -> None:
            try:
                res = backend._mpv.control(payload)
            except ValueError as exc:
                GLib.idle_add(self.show_toast, str(exc))
                return
            except Exception:
                return
            GLib.idle_add(self._on_mpv_control_done, res)

        threading.Thread(target=worker, daemon=True).start()

    def _on_mpv_control_done(self, res: dict[str, Any]) -> bool:
        self.cfg = backend.load_config()
        self._sync_extra_ui(
            sub_lang=res.get("sub_lang"),
            audio_norm=res.get("audio_norm"),
            pip=res.get("pip"),
            ab_state=res.get("ab_state"),
            sleep_remaining_sec=res.get("sleep_remaining_sec"),
        )
        msg = res.get("message")
        if msg:
            self.show_toast(str(msg))
            self.status_label.set_text(str(msg))
        return False

    # ------------------------------------------------------------------
    # Configurações & Privacidade
    # ------------------------------------------------------------------
    def _on_open_config(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.Dialog(
            title="Configurações & Privacidade — YT-Lite",
            transient_for=self,
            flags=0,
        )
        dialog.add_button("Limpar cache", 1)
        dialog.add_button("Parar player", 2)
        dialog.add_button("Cancelar", Gtk.ResponseType.CANCEL)
        dialog.add_button("Salvar", Gtk.ResponseType.OK)
        dialog.set_default_size(500, 340)

        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(12)
        area.set_margin_bottom(10)

        def add_label(text: str) -> None:
            lbl = Gtk.Label(label=text)
            lbl.set_xalign(0)
            lbl.set_line_wrap(True)
            area.pack_start(lbl, False, False, 0)

        add_label("Fonte de login (para puxar Recomendações e Inscrições):")
        mode_combo = Gtk.ComboBoxText()
        for k, v in [
            ("auto", "Automático (usa cookies.txt se existir; senão navegador)"),
            ("file", "Somente arquivo cookies.txt"),
            ("browser", "Ler direto do navegador"),
            ("none", "Sem login / Modo Anônimo (zero cookies)"),
        ]:
            mode_combo.append(k, v)
        mode_combo.set_active_id(str(self.cfg.get("cookie_mode", "auto")))
        area.pack_start(mode_combo, False, False, 0)

        add_label("Navegador (quando usar cookies do navegador):")
        browser_combo = Gtk.ComboBoxText()
        for b in ("firefox", "chrome", "edge", "brave", "chromium", "opera", "vivaldi"):
            browser_combo.append(b, b.capitalize())
        browser_combo.set_active_id(str(self.cfg.get("cookie_browser", "firefox")))
        area.pack_start(browser_combo, False, False, 0)

        add_label("Qualidade padrão no mpv:")
        q_combo = Gtk.ComboBoxText()
        for q, desc in [
            ("1080", "1080p (alta definição)"),
            ("720", "720p (equilibrado)"),
            ("480", "480p (mais leve)"),
            ("360", "360p (ultra leve)"),
        ]:
            q_combo.append(q, desc)
        q_combo.set_active_id(str(self.cfg.get("quality", "720")))
        area.pack_start(q_combo, False, False, 0)

        add_label("Proxy (opcional — ex.: socks5h://127.0.0.1:9050 ou http://127.0.0.1:8080):")
        proxy_entry = Gtk.Entry()
        proxy_entry.set_placeholder_text("Deixe vazio para conexão direta")
        proxy_entry.set_text(str(self.cfg.get("proxy", "")))
        area.pack_start(proxy_entry, False, False, 0)

        eph_check = Gtk.CheckButton.new_with_label(
            "Modo Efêmero (100% RAM — não salvar config.json nem favorites.json em disco)"
        )
        eph_check.set_active(bool(self.cfg.get("ephemeral", False)))
        area.pack_start(eph_check, False, False, 0)

        engine = (
            f"in-process RAM ({self._tool_status.get('yt_dlp') or 'aquecendo…'})"
            if backend.HAS_INPROC_YTDLP
            else (backend.resolve_ytdlp_bin() or "não encontrado")
        )
        info_label = Gtk.Label(
            label=(
                f"Proteção zero-rastro ativa • Thumbnails via cache local em RAM (anti-SSRF)\n"
                f"yt-dlp: {engine}\n"
                f"cookies.txt: {backend.COOKIES_FILE}"
            )
        )
        info_label.set_xalign(0)
        info_label.set_line_wrap(True)
        area.pack_start(info_label, False, False, 4)

        dialog.show_all()
        while True:
            resp = dialog.run()
            if resp == 1:
                self._clear_local_caches()
                backend.clear_all_caches()
                self.show_toast("Cache limpo.")
                self.status_label.set_text("Cache limpo.")
                continue
            if resp == 2:
                backend._mpv.stop()
                self._sync_extra_ui(pip=False, sleep_remaining_sec=0, ab_state="off")
                self.show_toast("Player mpv encerrado.")
                self.status_label.set_text("Player mpv encerrado.")
                continue
            if resp == Gtk.ResponseType.OK:
                prev_cfg = dict(self.cfg)
                try:
                    new_cfg = backend.save_config(
                        {
                            "cookie_mode": mode_combo.get_active_id() or "auto",
                            "cookie_browser": browser_combo.get_active_id() or "firefox",
                            "quality": q_combo.get_active_id() or "720",
                            "proxy": proxy_entry.get_text().strip(),
                            "ephemeral": eph_check.get_active(),
                        }
                    )
                except ValueError as exc:
                    self._show_error(str(exc))
                    self.show_toast(str(exc))
                    continue

                self.cfg = new_cfg
                self.quality_combo.set_active_id(str(new_cfg.get("quality", "720")))
                cache_affecting = ("cookie_mode", "cookie_browser", "proxy", "feed_limit", "search_limit")
                if any(prev_cfg.get(k) != new_cfg.get(k) for k in cache_affecting):
                    self._clear_local_caches()
                    backend.clear_all_caches(include_ydl=(prev_cfg.get("proxy") != new_cfg.get("proxy")))
                self._prefetched.clear()
                self._show_error(None)
                msg = (
                    "Salvo apenas em RAM (Modo Efêmero)."
                    if new_cfg.get("ephemeral")
                    else "Configurações salvas e cache limpo."
                )
                self.show_toast(msg)
                self.status_label.set_text(msg)
            break
        dialog.destroy()

    def _clear_local_caches(self) -> None:
        self._view_cache.clear()
        self._thumb_cache.clear()
        self._prefetched.clear()

    def trigger_panic(self) -> None:
        self.request_seq += 1
        self.last_query = ""
        self._clear_local_caches()
        self._clear_timer("_dl_poll_source_id")
        self._clear_timer("_sleep_source_id")
        self._clear_timer("_hover_prefetch_id")
        self.dl_badge.hide()
        self._sync_extra_ui(pip=False, sleep_remaining_sec=0, ab_state="off")
        self.search_entry.set_text("")
        self._clear_grid()
        self._show_error(None)
        backend.panic_wipe()
        self.cfg = backend.load_config()
        self._sync_favorites_local()
        self._show_empty("Rastro em memória limpo e player encerrado.", False)
        self.status_label.set_text("Rastro em memória limpo e player encerrado.")
        self.show_toast("Rastro em memória limpo e player encerrado.")

    # ------------------------------------------------------------------
    # Salvos locais, Downloads & Copiar link
    # ------------------------------------------------------------------
    def _sync_favorites_local(self) -> list[dict[str, Any]]:
        items = backend.load_favorites()
        self._saved_urls = {str(x.get("url") or "") for x in items if x.get("url")}
        self._update_saved_tab_label()
        return items

    def load_saved_tab(self) -> None:
        self._update_active_tab("saved")
        self._show_error(None)
        self._set_loading(False)
        self.request_seq += 1
        items = self._sync_favorites_local()
        self._clear_grid()
        self.status_label.set_text(f"{len(items)} salvos localmente")
        if not items:
            self._show_empty(
                "Nenhum vídeo salvo ainda. Clique em ☆ em qualquer card para montar sua lista local (sem conta Google).",
                False,
            )
            return
        self._hide_empty()
        self._render_items(items)

    def _on_toggle_fav(self, item: dict[str, Any], btn: Gtk.Button, card: Gtk.Widget) -> None:
        try:
            saved, count = backend.toggle_favorite(item)
        except ValueError as exc:
            self.show_toast(str(exc))
            return

        url = str(item.get("url") or "")
        ctx = btn.get_style_context()
        if saved:
            self._saved_urls.add(url)
            btn.set_label("⭐")
            ctx.add_class("btn-fav-saved")
            btn.set_tooltip_text("Remover dos Salvos locais")
            self.show_toast("⭐ Adicionado aos Salvos locais.")
        else:
            self._saved_urls.discard(url)
            btn.set_label("☆")
            ctx.remove_class("btn-fav-saved")
            btn.set_tooltip_text("Salvar localmente (sem conta Google)")
            self.show_toast("Removido dos Salvos.")
            if self.current_tab == "saved":
                parent = card.get_parent()
                if parent is not None:
                    self.flowbox.remove(parent)
                self.status_label.set_text(f"{count} salvos localmente")
                if count == 0:
                    self._show_empty(
                        "Nenhum vídeo salvo ainda. Clique em ☆ em qualquer card para montar sua lista local (sem conta Google).",
                        False,
                    )
        self._update_saved_tab_label()

    def _copy_clean_link(self, url: str) -> None:
        clean_url, _, _ = backend.normalize_youtube_url(url)
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(clean_url, -1)
        clipboard.store()
        self.show_toast("📋 Link limpo copiado (sem rastreadores)!")

    def _start_download(self, url: str, kind: str) -> None:
        quality = self.quality_combo.get_active_id() or str(self.cfg.get("quality", "720"))
        self.show_toast(f"⬇ Iniciando download {kind.upper()}…")
        try:
            res = backend.start_download(url, kind, quality)
        except ValueError as exc:
            self.show_toast(str(exc))
            return
        job = res.get("job") or {}
        if job.get("id"):
            self._known_dl_states[str(job["id"])] = "running"
        self.dl_badge.set_text(f"⬇ Baixando {kind.upper()} (0%)…")
        self.dl_badge.show()
        if self._dl_poll_source_id is None:
            self._dl_poll_source_id = GLib.timeout_add(1200, self._poll_downloads)

    def _poll_downloads(self) -> bool:
        with backend._dl_lock:
            jobs = [dict(v) for v in reversed(list(backend._downloads.values()))]
        running = 0
        top_pct = 0
        for j in jobs:
            jid = str(j.get("id") or "")
            status = str(j.get("status") or "")
            prev = self._known_dl_states.get(jid)
            if status == "running":
                running += 1
                if running == 1:
                    top_pct = int(j.get("percent") or 0)
            elif prev == "running" and status == "done":
                self.show_toast(f"✅ Download salvo em Downloads/YT-Lite: {j.get('file') or j.get('title')}")
            elif prev == "running" and status == "error":
                self.show_toast(f"❌ Erro no download: {j.get('error') or 'falha'}")
            self._known_dl_states[jid] = status

        if running > 0:
            txt = f"⬇ Baixando ({top_pct}%)…" if running == 1 else f"⬇ {running} downloads ({top_pct}%)…"
            self.dl_badge.set_text(txt)
            self.dl_badge.show()
            return True

        self.dl_badge.hide()
        self._dl_poll_source_id = None
        return False

    # ------------------------------------------------------------------
    # Reprodução & Prefetch
    # ------------------------------------------------------------------
    def _play(self, url: str, mode: str, action: str = "replace") -> None:
        quality = self.quality_combo.get_active_id() or str(self.cfg.get("quality", "720"))
        if action == "append":
            self.show_toast("Adicionando à fila do mpv…")
        else:
            label = "áudio" if mode == "audio" else f"vídeo ({quality}p)"
            self.show_toast(f"Abrindo {label} no mpv…")

        def worker() -> None:
            ok, msg = backend.launch_mpv(url, mode, quality, action)
            GLib.idle_add(self._on_play_done, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_play_done(self, ok: bool, msg: str) -> bool:
        if ok:
            self.status_label.set_text(msg)
            self.show_toast(msg)
        else:
            self._show_error(msg)
            self.show_toast(msg)
        return False

    def _schedule_prefetch(self, url: str, is_playlist: bool) -> None:
        if is_playlist or not backend.HAS_INPROC_YTDLP:
            return
        quality = self.quality_combo.get_active_id() or str(self.cfg.get("quality", "720"))
        key = f"{url}|video|{quality}"
        if key in self._prefetched:
            return
        self._clear_timer("_hover_prefetch_id")

        def _fire() -> bool:
            self._hover_prefetch_id = None
            self._prefetched.add(key)
            if len(self._prefetched) > 80:
                self._prefetched.pop()
            backend.schedule_prefetch(url, "video", quality)
            return False

        self._hover_prefetch_id = GLib.timeout_add(120, _fire)

    # ------------------------------------------------------------------
    # Cache local, Feeds & Busca (InnerTube + links diretos + SWR)
    # ------------------------------------------------------------------
    def _get_view_cache(self, key: str) -> dict[str, Any] | None:
        hit = self._view_cache.get(key)
        if not hit:
            return None
        ts, data = hit
        if (time.time() - ts) > VIEW_CACHE_TTL:
            self._view_cache.pop(key, None)
            return None
        self._view_cache.move_to_end(key)
        return data

    def _put_view_cache(self, key: str, data: dict[str, Any]) -> None:
        if len(self._view_cache) >= VIEW_CACHE_MAX and key not in self._view_cache:
            self._view_cache.popitem(last=False)
        self._view_cache[key] = (time.time(), data)

    def load_feed(self, feed_type: str, refresh: bool = False) -> None:
        if feed_type not in backend.FEED_URLS:
            return
        self._update_active_tab(feed_type)
        self._show_error(None)
        self._hide_empty()
        self.request_seq += 1
        seq = self.request_seq
        cfg = dict(self.cfg)
        limit = int(cfg.get("feed_limit", 24))
        ttl = int(cfg.get("cache_ttl_seconds", 600))
        view_key = f"feed:{feed_type}"

        if not refresh:
            fast = self._get_view_cache(view_key)
            if fast is not None:
                self._render_result(fast, elapsed_ms=0, is_search=False, instant=True)
                return

        self._clear_grid()
        self._set_loading(True, "Carregando feed…")
        cache_key = (
            f"feed:{feed_type}:{cfg.get('cookie_mode')}:{cfg.get('cookie_browser')}:"
            f"{cfg.get('proxy', '')}:{limit}"
        )
        t0 = time.perf_counter()

        def worker() -> None:
            payload = backend.cached_fetch(
                cache_key,
                refresh,
                ttl,
                lambda: backend.run_ytdlp_list(backend.FEED_URLS[feed_type], limit, True, cfg),
            )
            if payload.get("ok"):
                self._put_view_cache(view_key, payload)
            elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
            GLib.idle_add(self._on_fetch_done, seq, payload, elapsed_ms, False)

        threading.Thread(target=worker, daemon=True).start()

    def run_search(self, query: str, refresh: bool = False) -> None:
        query = query.strip()
        if not query:
            self._show_empty_search()
            return

        self._update_active_tab("search")
        self._show_error(None)
        self._hide_empty()
        self.last_query = query
        self.request_seq += 1
        seq = self.request_seq
        cfg = dict(self.cfg)
        limit = int(cfg.get("search_limit", 20))
        ttl = int(cfg.get("cache_ttl_seconds", 600))
        proxy = str(cfg.get("proxy") or "")
        view_key = f"search:{query.lower()}"

        if not refresh:
            fast = self._get_view_cache(view_key)
            if fast is not None:
                self._render_result(fast, elapsed_ms=0, is_search=True, instant=True)
                return

        self._clear_grid()
        self._set_loading(True, f'Buscando "{query}"…')
        t0 = time.perf_counter()

        def worker() -> None:
            if backend.is_allowed_youtube_url(query):
                norm_url, vid, is_playlist = backend.normalize_youtube_url(query)
                cache_key = f"direct:{norm_url}:{proxy}:{limit}"

                def _fetch_direct() -> dict[str, Any]:
                    res = backend.run_ytdlp_list(norm_url, limit, False, cfg)
                    if res.get("ok") and res.get("items"):
                        return res
                    if vid and backend.VIDEO_ID_RE.match(vid):
                        return {
                            "ok": True,
                            "items": [
                                {
                                    "id": vid,
                                    "title": f"Vídeo do YouTube ({vid})",
                                    "channel": "Link direto",
                                    "duration": "PLAYLIST" if is_playlist else "",
                                    "thumbnail": backend.make_thumb_proxy_url(vid),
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

                payload = backend.cached_fetch(cache_key, refresh, ttl, _fetch_direct)
            else:
                cache_key = f"search:{query.lower()}:{proxy}:{limit}"

                def _fetch_search() -> dict[str, Any]:
                    try:
                        return backend.innertube_search(query, limit, proxy)
                    except Exception:
                        return backend.run_ytdlp_list(f"ytsearch{limit}:{query}", limit, False, cfg)

                payload = backend.cached_fetch(cache_key, refresh, ttl, _fetch_search)

            if payload.get("ok"):
                self._put_view_cache(view_key, payload)
            elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
            GLib.idle_add(self._on_fetch_done, seq, payload, elapsed_ms, True)

        threading.Thread(target=worker, daemon=True).start()

    def _on_fetch_done(
        self, seq: int, payload: dict[str, Any], elapsed_ms: int, is_search: bool
    ) -> bool:
        if seq != self.request_seq:
            return False
        self._render_result(payload, elapsed_ms=elapsed_ms, is_search=is_search, instant=False)
        return False

    def _render_result(
        self, payload: dict[str, Any], elapsed_ms: int, is_search: bool, instant: bool
    ) -> None:
        self._set_loading(False)
        self._clear_grid()
        if not payload.get("ok"):
            self._show_error(payload.get("error") or "Erro ao carregar vídeos.")
            self.status_label.set_text("Falha ao carregar lista.")
            return

        items = payload.get("items") or []
        if not items:
            if is_search:
                self._show_empty("Nenhum vídeo encontrado nessa busca.", False)
            else:
                self._show_empty(
                    "Nenhum vídeo retornado. Para Recomendações/Inscrições, faça login no YouTube no navegador configurado (ou use cookies.txt).",
                    True,
                )
            self.status_label.set_text("0 vídeos.")
            return

        self._hide_empty()
        unit = "resultados" if is_search else "vídeos"
        if instant:
            src_txt = f" • {payload.get('cookie_source')}" if (not is_search and payload.get("cookie_source")) else ""
            self.status_label.set_text(f"{len(items)} {unit}{src_txt} • instantâneo")
        else:
            if payload.get("cached"):
                cache_lbl = "cache (atualizando)" if payload.get("stale") else "cache"
            else:
                cache_lbl = str(payload.get("engine") or "ao vivo")
            src_txt = f" • {payload.get('cookie_source')}" if (not is_search and payload.get("cookie_source")) else ""
            self.status_label.set_text(f"{len(items)} {unit}{src_txt} • {cache_lbl} • {elapsed_ms} ms")

        self._render_items(items)

    def _render_items(self, items: list[dict[str, Any]]) -> None:
        thumb_jobs: list[tuple[str | None, str | None, str, Gtk.Image]] = []
        for item in items:
            card, img_widget = self._make_card(item)
            self.flowbox.add(card)
            thumb_id, thumb_u, cache_key = self._parse_thumb_target(item)
            if thumb_id or thumb_u:
                cached_pb = self._thumb_cache.get(cache_key)
                if cached_pb is not None:
                    self._thumb_cache.move_to_end(cache_key)
                    img_widget.set_from_pixbuf(cached_pb)
                else:
                    thumb_jobs.append((thumb_id, thumb_u, cache_key, img_widget))

        self.flowbox.show_all()

        if thumb_jobs:
            seq = self.request_seq
            proxy = str(self.cfg.get("proxy") or "")
            threading.Thread(
                target=self._load_thumbs_worker,
                args=(seq, thumb_jobs, proxy),
                daemon=True,
            ).start()

    # ------------------------------------------------------------------
    # Thumbnails via backend.fetch_thumbnail (anti-SSRF + LRU + SOCKS5h)
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_thumb_target(item: dict[str, Any]) -> tuple[str | None, str | None, str]:
        raw_thumb = str(item.get("thumbnail") or "").strip()
        if raw_thumb.startswith("/api/thumb?"):
            qs = parse_qs(urlparse(raw_thumb).query)
            tid = (qs.get("id") or [""])[0].strip() or None
            tu = (qs.get("u") or [""])[0].strip() or None
            if tid and backend.VIDEO_ID_RE.match(tid):
                return tid, None, f"id:{tid}"
            if tu:
                return None, tu, f"u:{tu}"

        vid = str(item.get("id") or "").strip()
        if vid and backend.VIDEO_ID_RE.match(vid):
            return vid, None, f"id:{vid}"
        return None, None, ""

    def _load_thumbs_worker(
        self,
        seq: int,
        jobs: list[tuple[str | None, str | None, str, Gtk.Image]],
        proxy: str,
    ) -> None:
        for thumb_id, thumb_u, cache_key, img_widget in jobs:
            if seq != self.request_seq:
                return
            try:
                status, _ctype, raw = backend.fetch_thumbnail(thumb_id, thumb_u, proxy)
                if status != 200 or not raw:
                    continue
                loader = GdkPixbuf.PixbufLoader()
                loader.set_size(THUMB_W, THUMB_H)
                loader.write(raw)
                loader.close()
                pb = loader.get_pixbuf()
                if pb is not None:
                    GLib.idle_add(self._set_thumb, seq, cache_key, img_widget, pb)
            except Exception:
                continue

    def _set_thumb(
        self, seq: int, cache_key: str, img_widget: Gtk.Image, pb: GdkPixbuf.Pixbuf
    ) -> bool:
        if len(self._thumb_cache) >= THUMB_CACHE_MAX and cache_key not in self._thumb_cache:
            self._thumb_cache.popitem(last=False)
        self._thumb_cache[cache_key] = pb
        if seq == self.request_seq:
            img_widget.set_from_pixbuf(pb)
        return False

    # ------------------------------------------------------------------
    # Card de vídeo (2 linhas de ações, igual à versão web)
    # ------------------------------------------------------------------
    def _make_card(self, item: dict[str, Any]) -> tuple[Gtk.Widget, Gtk.Image]:
        url = str(item["url"])
        is_playlist = bool(item.get("is_playlist"))

        card_event = Gtk.EventBox()
        card_event.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        card_event.connect(
            "enter-notify-event", lambda _w, _e: self._schedule_prefetch(url, is_playlist)
        )
        card_event.connect(
            "leave-notify-event", lambda _w, _e: self._clear_timer("_hover_prefetch_id")
        )

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.set_size_request(THUMB_W, -1)
        card.get_style_context().add_class("card")

        # Thumbnail clicável com badge de duração
        thumb_event = Gtk.EventBox()
        thumb_event.connect(
            "button-press-event",
            lambda _w, e: self._play(url, "video", "replace") if e.button == 1 else None,
        )
        overlay = Gtk.Overlay()
        overlay.get_style_context().add_class("thumb-placeholder")
        img = Gtk.Image()
        img.set_size_request(THUMB_W, THUMB_H)
        overlay.add(img)

        duration = str(item.get("duration") or "")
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

        thumb_event.add(overlay)
        card.pack_start(thumb_event, False, False, 0)

        # Corpo do card
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        body.set_margin_start(8)
        body.set_margin_end(8)
        body.set_margin_top(7)
        body.set_margin_bottom(8)

        title_event = Gtk.EventBox()
        title_event.connect(
            "button-press-event",
            lambda _w, e: self._play(url, "video", "replace") if e.button == 1 else None,
        )
        title_lbl = Gtk.Label(label=str(item.get("title") or "Sem título"))
        title_lbl.get_style_context().add_class("card-title")
        title_lbl.set_xalign(0)
        title_lbl.set_line_wrap(True)
        title_lbl.set_lines(2)
        title_lbl.set_max_width_chars(30)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.set_tooltip_text(str(item.get("title") or ""))
        title_event.add(title_lbl)
        body.pack_start(title_event, False, False, 0)

        channel_lbl = Gtk.Label(label=str(item.get("channel") or "YouTube"))
        channel_lbl.get_style_context().add_class("card-channel")
        channel_lbl.set_xalign(0)
        channel_lbl.set_max_width_chars(32)
        channel_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        body.pack_start(channel_lbl, False, False, 0)

        # Linha 1: Reprodução
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        actions.set_margin_top(3)

        watch_btn = Gtk.Button(label="Assistir")
        watch_btn.get_style_context().add_class("btn-watch")
        watch_btn.connect("clicked", lambda _b: self._play(url, "video", "replace"))

        audio_btn = Gtk.Button(label="Só áudio")
        audio_btn.get_style_context().add_class("btn-audio")
        audio_btn.connect("clicked", lambda _b: self._play(url, "audio", "replace"))

        queue_btn = Gtk.Button(label="+ Fila")
        queue_btn.get_style_context().add_class("btn-audio")
        queue_btn.set_tooltip_text("Adicionar à fila do mpv sem interromper o vídeo atual")
        queue_btn.connect("clicked", lambda _b: self._play(url, "video", "append"))

        actions.pack_start(watch_btn, True, True, 0)
        actions.pack_start(audio_btn, True, True, 0)
        actions.pack_start(queue_btn, False, False, 0)
        body.pack_start(actions, False, False, 0)

        # Linha 2: Ferramentas
        sub_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)

        mp3_btn = Gtk.Button(label="⬇ MP3")
        mp3_btn.get_style_context().add_class("btn-sub")
        mp3_btn.set_tooltip_text("Baixar áudio em MP3 para Downloads/YT-Lite")
        mp3_btn.connect("clicked", lambda _b: self._start_download(url, "mp3"))

        mp4_btn = Gtk.Button(label="⬇ MP4")
        mp4_btn.get_style_context().add_class("btn-sub")
        mp4_btn.set_tooltip_text("Baixar vídeo em MP4 (na qualidade selecionada) para Downloads/YT-Lite")
        mp4_btn.connect("clicked", lambda _b: self._start_download(url, "mp4"))

        is_saved = url in self._saved_urls
        fav_btn = Gtk.Button(label="⭐" if is_saved else "☆")
        fav_btn.get_style_context().add_class("btn-sub")
        if is_saved:
            fav_btn.get_style_context().add_class("btn-fav-saved")
        fav_btn.set_tooltip_text(
            "Remover dos Salvos locais" if is_saved else "Salvar localmente (sem conta Google)"
        )
        fav_btn.connect("clicked", lambda b: self._on_toggle_fav(item, b, card_event))

        copy_btn = Gtk.Button(label="📋")
        copy_btn.get_style_context().add_class("btn-sub")
        copy_btn.set_tooltip_text("Copiar link limpo (sem parâmetros de rastreio)")
        copy_btn.connect("clicked", lambda _b: self._copy_clean_link(url))

        sub_actions.pack_start(mp3_btn, True, True, 0)
        sub_actions.pack_start(mp4_btn, True, True, 0)
        sub_actions.pack_start(fav_btn, False, False, 0)
        sub_actions.pack_start(copy_btn, False, False, 0)
        body.pack_start(sub_actions, False, False, 0)

        card.pack_start(body, True, True, 0)
        card_event.add(card)
        return card_event, img


def main() -> None:
    os.environ.setdefault("GDK_BACKEND", "x11,wayland")
    win = YTLiteWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
