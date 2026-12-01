"""Standalone Omarchy-themed GTK3 desktop translator & preview app.

Syncs live with ~/.config/omarchy/current/theme/colors.toml (via file watch + SIGUSR1),
and supports single-instance OS hotkey toggling over a local Unix domain socket.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import sys
import threading
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, __version__
from .clipboard import read_clipboard, write_clipboard
from .config import BACKEND_SHORT_LABELS, VALID_BACKENDS, Config
from .css import build_gtk_css
from .kanji import KanjiDictionary
from .theme import PRESET_THEMES, OmarchyTheme, ThemeWatcher, load_theme
from .translators import TranslationError, TranslationResult, TranslationService


def _socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return Path(runtime) / f"omayaku-{os.getuid()}.sock"


def send_ipc_command(cmd: dict[str, Any]) -> bool:
    sock_path = _socket_path()
    if not sock_path.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.8)
            s.connect(str(sock_path))
            s.sendall(json.dumps(cmd).encode("utf-8"))
        return True
    except OSError:
        try:
            sock_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


class OmaYakuWindow(Gtk.Window):
    def __init__(
        self,
        *,
        config: Config,
        theme_override: str = "",
        initial_text: str = "",
        demo_mode: bool = False,
        screenshot_path: str = "",
    ) -> None:
        super().__init__(title="OmaYaku")
        self.config = config
        self.theme_override = theme_override or config.theme_override
        self.kanji_dict = KanjiDictionary()
        self.service = TranslationService(config=config, kanji_dict=self.kanji_dict)
        self.watcher = ThemeWatcher()

        self.source_lang = "auto"
        self.target_lang = "auto"
        self.detected_source = "en"
        self.detected_target = "ja"
        self.last_result: TranslationResult | None = None
        self.selected_kanji: dict[str, Any] | None = None
        self._debounce_id: int | None = None
        self._req_generation = 0
        self._kanji_char_tags: dict[str, Gtk.TextTag] = {}
        self._kanji_entry_map: dict[str, dict[str, Any]] = {}
        self._hovered_kanji: str = ""
        self._strip_kanji_buttons: dict[str, Gtk.Button] = {}
        self._css_provider = Gtk.CssProvider()
        self._demo_mode = demo_mode
        self._screenshot_path = screenshot_path

        # Window properties matching Omarchy floating overlay aesthetic
        self.set_wmclass(APP_ID, "OmaYaku")
        self.set_role("omayaku-overlay")
        self.set_default_size(config.window_width, config.window_height)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_decorated(False)
        self.set_resizable(True)
        self.get_style_context().add_class("omayaku-window")

        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                self._css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        self._build_ui()
        self.apply_theme(load_theme(self.theme_override))

        self.connect("key-press-event", self._on_key_press)
        self.connect("destroy", self._on_destroy)

        # Watch ~/.config/omarchy/current/theme for live theme switches
        GLib.timeout_add(450, self._poll_theme)
        self._setup_signal_handlers()

        if demo_mode:
            self._populate_demo_state()
        elif initial_text:
            self.set_input_and_translate(initial_text)

        if screenshot_path:
            GLib.timeout_add(450, self._capture_and_quit)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        frame.get_style_context().add_class("omayaku-frame")
        self.add(frame)

        # ---- Header bar (draggable) ----
        header_ev = Gtk.EventBox()
        header_ev.connect("button-press-event", self._on_header_drag)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_ev.add(header)
        frame.pack_start(header_ev, False, False, 0)

        badge = Gtk.Label(label="訳")
        badge.get_style_context().add_class("omayaku-badge")
        header.pack_start(badge, False, False, 0)

        title = Gtk.Label(label="OMAYAKU")
        title.get_style_context().add_class("omayaku-title")
        header.pack_start(title, False, False, 0)

        header.pack_start(Gtk.Box(), True, True, 0)

        # Direction switcher pills
        dir_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self._dir_buttons: dict[str, Gtk.Button] = {}
        for mode_id, label in (("auto", "AUTO"), ("en", "EN → JA"), ("ja", "JA → EN")):
            btn = Gtk.Button(label=label)
            btn.connect("clicked", self._on_direction_clicked, mode_id)
            dir_box.pack_start(btn, False, False, 0)
            self._dir_buttons[mode_id] = btn
        header.pack_start(dir_box, False, False, 0)

        swap_btn = Gtk.Button(label="⇄")
        swap_btn.set_tooltip_text("Swap languages (Ctrl+Shift+S)")
        swap_btn.get_style_context().add_class("omayaku-btn")
        swap_btn.connect("clicked", lambda *_: self.swap_languages())
        header.pack_start(swap_btn, False, False, 0)

        # Theme switcher popover button
        self._theme_btn = Gtk.Button(label="◆ Theme")
        self._theme_btn.set_tooltip_text("Switch Omarchy theme / sync with OS")
        self._theme_btn.get_style_context().add_class("omayaku-btn")
        self._theme_btn.connect("clicked", self._on_theme_button_clicked)
        header.pack_start(self._theme_btn, False, False, 0)
        self._build_theme_popover()

        # Backend settings toggle button
        self._settings_btn = Gtk.Button(label=f"⚙ {BACKEND_SHORT_LABELS.get(self.config.backend, self.config.backend)}")
        self._settings_btn.set_tooltip_text("Translation backend settings (Ctrl+,)")
        self._settings_btn.get_style_context().add_class("omayaku-btn")
        self._settings_btn.connect("clicked", lambda *_: self._toggle_settings())
        header.pack_start(self._settings_btn, False, False, 0)

        close_btn = Gtk.Button(label="×")
        close_btn.set_tooltip_text("Close (Esc)")
        close_btn.get_style_context().add_class("omayaku-icon-btn")
        close_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(close_btn, False, False, 0)

        self._update_direction_buttons()

        # ---- Collapsible Settings Drawer ----
        self._settings_revealer = Gtk.Revealer()
        self._settings_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self._settings_revealer.set_transition_duration(140)
        self._build_settings_drawer()
        frame.pack_start(self._settings_revealer, False, False, 0)

        # ---- Input Pane ----
        self._input_surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._input_surface.get_style_context().add_class("omayaku-surface")
        frame.pack_start(self._input_surface, False, False, 0)

        in_scroll = Gtk.ScrolledWindow()
        in_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        in_scroll.set_min_content_height(78)
        in_scroll.set_max_content_height(130)
        self._input_surface.pack_start(in_scroll, True, True, 0)

        self._input_view = Gtk.TextView()
        self._input_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._input_view.get_style_context().add_class("omayaku-input")
        self._input_buf = self._input_view.get_buffer()
        self._input_buf.connect("changed", self._on_input_changed)
        self._input_view.connect("focus-in-event", self._on_input_focus, True)
        self._input_view.connect("focus-out-event", self._on_input_focus, False)
        in_scroll.add(self._input_view)

        in_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._input_surface.pack_start(in_actions, False, False, 0)

        self._char_label = Gtk.Label(label="Type or paste English or Japanese…")
        self._char_label.set_xalign(0)
        self._char_label.get_style_context().add_class("omayaku-muted")
        in_actions.pack_start(self._char_label, True, True, 0)

        paste_btn = Gtk.Button(label="Paste")
        paste_btn.get_style_context().add_class("omayaku-btn")
        paste_btn.connect("clicked", lambda *_: self.translate_from_clipboard())
        in_actions.pack_start(paste_btn, False, False, 0)

        clear_btn = Gtk.Button(label="Clear")
        clear_btn.get_style_context().add_class("omayaku-btn")
        clear_btn.connect("clicked", lambda *_: self._clear_all())
        in_actions.pack_start(clear_btn, False, False, 0)

        self._translate_btn = Gtk.Button(label="Translate")
        self._translate_btn.get_style_context().add_class("omayaku-btn-primary")
        self._translate_btn.connect("clicked", lambda *_: self.trigger_translate())
        in_actions.pack_start(self._translate_btn, False, False, 0)

        # ---- Error Banner ----
        self._error_label = Gtk.Label(label="")
        self._error_label.set_xalign(0)
        self._error_label.set_line_wrap(True)
        self._error_label.get_style_context().add_class("omayaku-error")
        self._error_label.set_no_show_all(True)
        frame.pack_start(self._error_label, False, False, 0)

        # ---- Output Pane ----
        out_surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        out_surface.get_style_context().add_class("omayaku-surface")
        frame.pack_start(out_surface, True, True, 0)

        out_meta = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        out_surface.pack_start(out_meta, False, False, 0)

        self._out_dir_label = Gtk.Label(label="TRANSLATION")
        self._out_dir_label.get_style_context().add_class("omayaku-section-label")
        out_meta.pack_start(self._out_dir_label, False, False, 0)

        self._kanji_hint_label = Gtk.Label(label="")
        self._kanji_hint_label.get_style_context().add_class("omayaku-hint")
        out_meta.pack_start(self._kanji_hint_label, False, False, 0)

        out_meta.pack_start(Gtk.Box(), True, True, 0)

        self._copy_btn = Gtk.Button(label="Copy")
        self._copy_btn.get_style_context().add_class("omayaku-btn")
        self._copy_btn.connect("clicked", lambda *_: self.copy_translation())
        out_meta.pack_start(self._copy_btn, False, False, 0)

        out_scroll = Gtk.ScrolledWindow()
        out_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        out_scroll.set_min_content_height(88)
        out_surface.pack_start(out_scroll, True, True, 0)

        self._out_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        out_scroll.add(self._out_content)

        self._placeholder_label = Gtk.Label(
            label="Translation appears here. Click any kanji to inspect its meaning and readings."
        )
        self._placeholder_label.set_xalign(0)
        self._placeholder_label.set_line_wrap(True)
        self._placeholder_label.get_style_context().add_class("omayaku-muted")
        self._placeholder_label.set_no_show_all(True)
        self._placeholder_label.show()
        self._out_content.pack_start(self._placeholder_label, False, False, 0)

        self._en_output_label = Gtk.Label(label="")
        self._en_output_label.set_xalign(0)
        self._en_output_label.set_line_wrap(True)
        self._en_output_label.set_selectable(True)
        self._en_output_label.get_style_context().add_class("omayaku-output-en")
        self._en_output_label.set_no_show_all(True)
        self._out_content.pack_start(self._en_output_label, False, False, 0)

        # Interactive Japanese TextView with clickable per-kanji TextTags
        self._jp_output_view = Gtk.TextView()
        self._jp_output_view.set_editable(False)
        self._jp_output_view.set_cursor_visible(False)
        self._jp_output_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._jp_output_view.set_pixels_above_lines(4)
        self._jp_output_view.set_pixels_below_lines(6)
        self._jp_output_view.get_style_context().add_class("omayaku-output-jp")
        self._jp_output_view.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
        )
        self._jp_output_view.connect("button-release-event", self._on_jp_view_click)
        self._jp_output_view.connect("motion-notify-event", self._on_jp_view_motion)
        self._jp_output_view.connect("leave-notify-event", self._on_jp_view_leave)
        self._jp_output_view.set_no_show_all(True)
        self._jp_output_buf = self._jp_output_view.get_buffer()
        self._out_content.pack_start(self._jp_output_view, True, True, 0)

        # ---- Kanji Quick Strip ----
        self._kanji_strip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._kanji_strip_row.set_no_show_all(True)
        frame.pack_start(self._kanji_strip_row, False, False, 0)

        strip_lbl = Gtk.Label(label="KANJI")
        strip_lbl.get_style_context().add_class("omayaku-section-label")
        self._kanji_strip_row.pack_start(strip_lbl, False, False, 0)

        self._kanji_strip_flow = Gtk.FlowBox()
        self._kanji_strip_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._kanji_strip_flow.set_homogeneous(False)
        self._kanji_strip_flow.set_column_spacing(6)
        self._kanji_strip_flow.set_row_spacing(6)
        self._kanji_strip_flow.set_max_children_per_line(24)
        self._kanji_strip_row.pack_start(self._kanji_strip_flow, True, True, 0)

        # ---- Expandable Kanji Inspector Card ----
        self._kanji_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self._kanji_card.get_style_context().add_class("omayaku-card")
        self._kanji_card.set_no_show_all(True)
        frame.pack_start(self._kanji_card, False, False, 0)

        self._kanji_hero = Gtk.Label(label="")
        self._kanji_hero.set_valign(Gtk.Align.START)
        self._kanji_hero.get_style_context().add_class("omayaku-kanji-hero")
        self._kanji_card.pack_start(self._kanji_hero, False, False, 0)

        kanji_details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._kanji_card.pack_start(kanji_details, True, True, 0)

        top_detail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        kanji_details.pack_start(top_detail_row, False, False, 0)

        self._kanji_meaning_label = Gtk.Label(label="")
        self._kanji_meaning_label.set_xalign(0)
        self._kanji_meaning_label.set_line_wrap(True)
        self._kanji_meaning_label.get_style_context().add_class("omayaku-kanji-meaning")
        top_detail_row.pack_start(self._kanji_meaning_label, True, True, 0)

        card_close_btn = Gtk.Button(label="×")
        card_close_btn.get_style_context().add_class("omayaku-icon-btn")
        card_close_btn.connect("clicked", lambda *_: self.select_kanji(None))
        top_detail_row.pack_end(card_close_btn, False, False, 0)

        self._onyomi_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        kanji_details.pack_start(self._onyomi_row, False, False, 0)

        self._kunyomi_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        kanji_details.pack_start(self._kunyomi_row, False, False, 0)

        self._kanji_meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        kanji_details.pack_start(self._kanji_meta_row, False, False, 0)

        # ---- Footer Keybinding Hints ----
        footer = Gtk.Label(
            label="Ctrl+Enter Translate  ·  Ctrl+Shift+S Swap  ·  Ctrl+Shift+C Copy  ·  Ctrl+, Settings  ·  Esc Close"
        )
        footer.set_xalign(0)
        footer.set_ellipsize(Pango.EllipsizeMode.END)
        footer.get_style_context().add_class("omayaku-footer")
        frame.pack_end(footer, False, False, 0)

    def _build_theme_popover(self) -> None:
        pop = Gtk.Popover.new(self._theme_btn)
        pop.get_style_context().add_class("omayaku-popover")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pop.add(box)

        live_btn = Gtk.Button(label="⟳ Sync with Omarchy OS")
        live_btn.get_style_context().add_class("omayaku-btn")
        live_btn.connect("clicked", self._on_select_theme, "")
        box.pack_start(live_btn, False, False, 0)

        for key, info in PRESET_THEMES.items():
            b = Gtk.Button(label=info["name"])
            b.get_style_context().add_class("omayaku-btn")
            b.connect("clicked", self._on_select_theme, key)
            box.pack_start(b, False, False, 0)

        box.show_all()
        self._theme_popover = pop

    def _build_settings_drawer(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("omayaku-surface")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label="TRANSLATION BACKEND")
        lbl.get_style_context().add_class("omayaku-section-label")
        top.pack_start(lbl, False, False, 0)
        top.pack_start(Gtk.Box(), True, True, 0)

        self._auto_check = Gtk.CheckButton(label="Auto-translate")
        self._auto_check.set_active(self.config.auto_translate)
        top.pack_end(self._auto_check, False, False, 0)
        box.pack_start(top, False, False, 0)

        # Backend selector pills
        pill_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._backend_buttons: dict[str, Gtk.Button] = {}
        self._draft_backend = self.config.backend
        for b_id in VALID_BACKENDS:
            btn = Gtk.Button(label=BACKEND_SHORT_LABELS[b_id])
            btn.connect("clicked", self._on_pick_backend, b_id)
            pill_row.pack_start(btn, False, False, 0)
            self._backend_buttons[b_id] = btn
        box.pack_start(pill_row, False, False, 0)

        # DeepL field
        self._deepl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dl_lbl = Gtk.Label(label="DeepL API Key")
        dl_lbl.get_style_context().add_class("omayaku-muted")
        self._deepl_entry = Gtk.Entry()
        self._deepl_entry.set_visibility(False)
        self._deepl_entry.set_placeholder_text("xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx:fx")
        self._deepl_entry.set_text(self.config.deepl_api_key)
        self._deepl_entry.get_style_context().add_class("omayaku-entry")
        self._deepl_row.pack_start(dl_lbl, False, False, 0)
        self._deepl_row.pack_start(self._deepl_entry, True, True, 0)
        box.pack_start(self._deepl_row, False, False, 0)

        # Ollama fields
        self._ollama_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._ollama_url_entry = Gtk.Entry()
        self._ollama_url_entry.set_placeholder_text("http://localhost:11434")
        self._ollama_url_entry.set_text(self.config.ollama_url)
        self._ollama_url_entry.get_style_context().add_class("omayaku-entry")
        self._ollama_model_entry = Gtk.Entry()
        self._ollama_model_entry.set_placeholder_text("qwen2.5:7b")
        self._ollama_model_entry.set_text(self.config.ollama_model)
        self._ollama_model_entry.get_style_context().add_class("omayaku-entry")
        self._ollama_row.pack_start(self._ollama_url_entry, True, True, 0)
        self._ollama_row.pack_start(self._ollama_model_entry, False, False, 0)
        box.pack_start(self._ollama_row, False, False, 0)

        # LibreTranslate field
        self._libre_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lt_lbl = Gtk.Label(label="Server URL")
        lt_lbl.get_style_context().add_class("omayaku-muted")
        self._libre_entry = Gtk.Entry()
        self._libre_entry.set_placeholder_text("http://localhost:5000")
        self._libre_entry.set_text(self.config.libretranslate_url)
        self._libre_entry.get_style_context().add_class("omayaku-entry")
        self._libre_row.pack_start(lt_lbl, False, False, 0)
        self._libre_row.pack_start(self._libre_entry, True, True, 0)
        box.pack_start(self._libre_row, False, False, 0)

        # Save / Cancel
        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        action_row.pack_start(Gtk.Box(), True, True, 0)
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.get_style_context().add_class("omayaku-btn")
        cancel_btn.connect("clicked", lambda *_: self._settings_revealer.set_reveal_child(False))
        action_row.pack_start(cancel_btn, False, False, 0)
        save_btn = Gtk.Button(label="Save")
        save_btn.get_style_context().add_class("omayaku-btn-primary")
        save_btn.connect("clicked", self._on_save_settings)
        action_row.pack_start(save_btn, False, False, 0)
        box.pack_start(action_row, False, False, 0)

        self._settings_revealer.add(box)
        self._refresh_settings_visibility()

    # ------------------------------------------------------------------
    # Theme Application & Live Sync
    # ------------------------------------------------------------------
    def apply_theme(self, theme: OmarchyTheme) -> None:
        self._current_theme = theme
        css = build_gtk_css(theme)
        self._css_provider.load_from_data(css.encode("utf-8"))
        prefix = "● " if theme.source == "omarchy-live" else "◆ "
        self._theme_btn.set_label(f"{prefix}{theme.name}")
        self._refresh_kanji_tag_styles()

    def _poll_theme(self) -> bool:
        if not self.theme_override and self.watcher.has_changed():
            self.apply_theme(load_theme(""))
        return True

    def _setup_signal_handlers(self) -> None:
        def _on_sigusr1(*_args: Any) -> None:
            GLib.idle_add(lambda: self.apply_theme(load_theme(self.theme_override)) or False)

        try:
            signal.signal(signal.SIGUSR1, _on_sigusr1)
        except (ValueError, OSError):
            pass

    def _on_theme_button_clicked(self, *_args: Any) -> None:
        self._theme_popover.popup()

    def _on_select_theme(self, _btn: Gtk.Button, preset_key: str) -> None:
        self._theme_popover.popdown()
        self.theme_override = preset_key
        self.config.theme_override = preset_key
        self.config.save()
        self.apply_theme(load_theme(preset_key))

    # ------------------------------------------------------------------
    # Interaction & Translation Logic
    # ------------------------------------------------------------------
    def _on_header_drag(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
        return False

    def _on_input_focus(self, _widget: Gtk.Widget, _event: Gdk.EventFocus, focused: bool) -> bool:
        ctx = self._input_surface.get_style_context()
        if focused:
            ctx.remove_class("omayaku-surface")
            ctx.add_class("omayaku-surface-focused")
        else:
            ctx.remove_class("omayaku-surface-focused")
            ctx.add_class("omayaku-surface")
        return False

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        key = event.keyval

        if key == Gdk.KEY_Escape:
            if self._settings_revealer.get_reveal_child():
                self._settings_revealer.set_reveal_child(False)
            elif self.selected_kanji is not None:
                self.select_kanji(None)
            else:
                self.close()
            return True
        if ctrl and key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.trigger_translate()
            return True
        if ctrl and shift and key in (Gdk.KEY_S, Gdk.KEY_s):
            self.swap_languages()
            return True
        if ctrl and shift and key in (Gdk.KEY_C, Gdk.KEY_c):
            self.copy_translation()
            return True
        if ctrl and key == Gdk.KEY_comma:
            self._toggle_settings()
            return True
        if ctrl and key in (Gdk.KEY_l, Gdk.KEY_L):
            self._input_view.grab_focus()
            return True
        return False

    def _on_direction_clicked(self, _btn: Gtk.Button, mode_id: str) -> None:
        self.source_lang = mode_id
        self.target_lang = "ja" if mode_id == "en" else ("en" if mode_id == "ja" else "auto")
        self._update_direction_buttons()
        if self._get_input_text():
            self.trigger_translate()

    def _update_direction_buttons(self) -> None:
        for mode_id, btn in self._dir_buttons.items():
            ctx = btn.get_style_context()
            ctx.remove_class("omayaku-btn")
            ctx.remove_class("omayaku-btn-active")
            ctx.add_class("omayaku-btn-active" if mode_id == self.source_lang else "omayaku-btn")

    def _toggle_settings(self) -> None:
        showing = not self._settings_revealer.get_reveal_child()
        if showing:
            self._draft_backend = self.config.backend
            self._deepl_entry.set_text(self.config.deepl_api_key)
            self._ollama_url_entry.set_text(self.config.ollama_url)
            self._ollama_model_entry.set_text(self.config.ollama_model)
            self._libre_entry.set_text(self.config.libretranslate_url)
            self._auto_check.set_active(self.config.auto_translate)
            self._refresh_settings_visibility()
        self._settings_revealer.set_reveal_child(showing)

    def _on_pick_backend(self, _btn: Gtk.Button, b_id: str) -> None:
        self._draft_backend = b_id
        self._refresh_settings_visibility()

    def _refresh_settings_visibility(self) -> None:
        for b_id, btn in self._backend_buttons.items():
            ctx = btn.get_style_context()
            ctx.remove_class("omayaku-btn")
            ctx.remove_class("omayaku-btn-active")
            ctx.add_class("omayaku-btn-active" if b_id == self._draft_backend else "omayaku-btn")
        self._deepl_row.set_visible(self._draft_backend == "deepl")
        self._ollama_row.set_visible(self._draft_backend == "ollama")
        self._libre_row.set_visible(self._draft_backend == "libretranslate")

    def _on_save_settings(self, *_args: Any) -> None:
        self.config.backend = self._draft_backend
        self.config.deepl_api_key = self._deepl_entry.get_text().strip()
        self.config.ollama_url = self._ollama_url_entry.get_text().strip() or "http://localhost:11434"
        self.config.ollama_model = self._ollama_model_entry.get_text().strip() or "qwen2.5:7b"
        self.config.libretranslate_url = self._libre_entry.get_text().strip() or "http://localhost:5000"
        self.config.auto_translate = self._auto_check.get_active()
        self.config.save()
        self.service.config = self.config
        self._settings_btn.set_label(f"⚙ {BACKEND_SHORT_LABELS.get(self.config.backend, self.config.backend)}")
        self._settings_revealer.set_reveal_child(False)
        if self._get_input_text():
            self.trigger_translate()

    def _get_input_text(self) -> str:
        start, end = self._input_buf.get_bounds()
        return self._input_buf.get_text(start, end, False).strip()

    def set_input_and_translate(self, text: str) -> None:
        self._input_buf.set_text(text)
        self.trigger_translate()

    def translate_from_clipboard(self) -> None:
        text = read_clipboard(prefer_primary=True)
        if text:
            self.set_input_and_translate(text)

    def swap_languages(self) -> None:
        if self.source_lang == "auto":
            self.source_lang = "ja" if self.detected_source == "en" else "en"
            self.target_lang = "en" if self.source_lang == "ja" else "ja"
        elif self.source_lang == "en":
            self.source_lang, self.target_lang = "ja", "en"
        else:
            self.source_lang, self.target_lang = "en", "ja"
        self._update_direction_buttons()
        if self.last_result and self.last_result.translated_text:
            self.set_input_and_translate(self.last_result.translated_text)

    def copy_translation(self) -> None:
        if not self.last_result or not self.last_result.translated_text:
            return
        text = self.last_result.translated_text
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        cb.store()
        write_clipboard(text)
        self._copy_btn.set_label("Copied ✓")
        GLib.timeout_add(1400, lambda: self._copy_btn.set_label("Copy") or False)

    def _clear_all(self) -> None:
        self._input_buf.set_text("")
        self.last_result = None
        self._render_empty()
        self._input_view.grab_focus()

    def _on_input_changed(self, *_args: Any) -> None:
        text = self._get_input_text()
        self._char_label.set_text(
            f"{len(text)} chars" if text else "Type or paste English or Japanese…"
        )
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
            self._debounce_id = None
        if not text:
            self._render_empty()
            return
        if self.config.auto_translate and not self._demo_mode:
            self._debounce_id = GLib.timeout_add(
                self.config.debounce_ms, self._on_debounce_fired
            )

    def _on_debounce_fired(self) -> bool:
        self._debounce_id = None
        self.trigger_translate()
        return False

    def trigger_translate(self) -> None:
        text = self._get_input_text()
        if not text:
            self._render_empty()
            return
        self._req_generation += 1
        gen = self._req_generation
        self._translate_btn.set_label("Translating…")
        self._error_label.hide()

        def worker() -> None:
            try:
                res = self.service.translate(
                    text,
                    source=self.source_lang,
                    target=self.target_lang,
                    backend=self.config.backend,
                )
                GLib.idle_add(self._on_translate_done, gen, res, None)
            except TranslationError as exc:
                GLib.idle_add(self._on_translate_done, gen, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_translate_done(
        self, gen: int, result: TranslationResult | None, err: str | None
    ) -> bool:
        if gen != self._req_generation:
            return False
        self._translate_btn.set_label("Translate")
        if err:
            self._error_label.set_text(err)
            self._error_label.show()
            return False
        if result is not None:
            self.render_result(result)
        return False

    # ------------------------------------------------------------------
    # Rendering Output & Interactive Clickable Kanji
    # ------------------------------------------------------------------
    def _clear_flow(self, flow: Gtk.FlowBox) -> None:
        for child in list(flow.get_children()):
            flow.remove(child)

    def _render_empty(self) -> None:
        self._error_label.hide()
        self._out_dir_label.set_text("TRANSLATION")
        self._kanji_hint_label.set_text("")
        self._placeholder_label.show()
        self._en_output_label.hide()
        self._jp_output_buf.set_text("")
        self._jp_output_view.hide()
        self._kanji_char_tags.clear()
        self._kanji_entry_map.clear()
        self._clear_flow(self._kanji_strip_flow)
        self._kanji_strip_row.hide()
        self.select_kanji(None)

    def _kanji_at_coords(self, x: float, y: float) -> str:
        bx, by = self._jp_output_view.window_to_buffer_coords(
            Gtk.TextWindowType.WIDGET, int(x), int(y)
        )
        ok, it = self._jp_output_view.get_iter_at_location(bx, by)
        if not ok:
            return ""
        ch = it.get_char()
        return ch if ch in self._kanji_entry_map else ""

    def _on_jp_view_click(self, _view: Gtk.TextView, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False
        # Do not hijack drag text selections
        if self._jp_output_buf.get_has_selection():
            return False
        ch = self._kanji_at_coords(event.x, event.y)
        if ch and ch in self._kanji_entry_map:
            self.select_kanji(self._kanji_entry_map[ch])
            return True
        return False

    def _on_jp_view_motion(self, _view: Gtk.TextView, event: Gdk.EventMotion) -> bool:
        ch = self._kanji_at_coords(event.x, event.y)
        if ch != self._hovered_kanji:
            self._hovered_kanji = ch
            self._refresh_kanji_tag_styles()
            win = self._jp_output_view.get_window(Gtk.TextWindowType.TEXT)
            if win is not None:
                cursor_type = Gdk.CursorType.HAND2 if ch else Gdk.CursorType.XTERM
                win.set_cursor(Gdk.Cursor.new_for_display(self._jp_output_view.get_display(), cursor_type))
        return False

    def _on_jp_view_leave(self, *_args: Any) -> bool:
        if self._hovered_kanji:
            self._hovered_kanji = ""
            self._refresh_kanji_tag_styles()
        return False

    def _refresh_kanji_tag_styles(self) -> None:
        theme = getattr(self, "_current_theme", None)
        if theme is None or not self._kanji_char_tags:
            return
        sel_char = self.selected_kanji["kanji"] if self.selected_kanji else ""
        accent_rgba = Gdk.RGBA()
        accent_rgba.parse(theme.accent)
        hover_rgba = Gdk.RGBA()
        hover_rgba.parse(theme.bg_hover)

        for ch, tag in self._kanji_char_tags.items():
            if ch == sel_char:
                tag.set_property("background", theme.accent)
                tag.set_property("background-set", True)
                tag.set_property("foreground", theme.accent_fg)
                tag.set_property("foreground-set", True)
                tag.set_property("underline", Pango.Underline.NONE)
            elif ch == self._hovered_kanji:
                tag.set_property("background-rgba", hover_rgba)
                tag.set_property("background-set", True)
                tag.set_property("foreground", theme.accent)
                tag.set_property("foreground-set", True)
                tag.set_property("underline", Pango.Underline.SINGLE)
                tag.set_property("underline-rgba", accent_rgba)
            else:
                tag.set_property("background-set", False)
                tag.set_property("foreground-set", False)
                tag.set_property("underline", Pango.Underline.SINGLE)
                tag.set_property("underline-rgba", accent_rgba)

    def render_result(self, result: TranslationResult) -> None:
        self.last_result = result
        self.detected_source = result.source_lang
        self.detected_target = result.target_lang
        self._error_label.hide()
        self._placeholder_label.hide()

        meta = f"{result.source_lang.upper()} → {result.target_lang.upper()}"
        if result.elapsed_ms:
            meta += f" · {result.elapsed_ms}ms"
        if result.fallback_used:
            meta += f" (via {result.fallback_used})"
        self._out_dir_label.set_text(meta)
        self._kanji_hint_label.set_text("· click any kanji to inspect" if result.kanji else "")

        if result.target_lang == "en":
            self._en_output_label.set_text(result.translated_text)
            self._en_output_label.show()
        else:
            self._en_output_label.hide()

        # Render naturally flowing Japanese sentence with clickable per-kanji TextTags
        self._jp_output_buf.set_text("")
        tag_table = self._jp_output_buf.get_tag_table()
        for old_tag in list(self._kanji_char_tags.values()):
            tag_table.remove(old_tag)
        self._kanji_char_tags.clear()
        self._kanji_entry_map.clear()
        self._hovered_kanji = ""

        jp_ctx = self._jp_output_view.get_style_context()
        jp_ctx.remove_class("omayaku-output-jp")
        jp_ctx.remove_class("omayaku-output-jp-secondary")
        jp_ctx.add_class(
            "omayaku-output-jp-secondary" if result.target_lang == "en" else "omayaku-output-jp"
        )

        if result.tokens:
            end_iter = self._jp_output_buf.get_end_iter()
            for tok in result.tokens:
                txt = tok["text"]
                if tok.get("is_kanji"):
                    entry = tok["entry"]
                    self._kanji_entry_map[txt] = entry
                    tag = self._kanji_char_tags.get(txt)
                    if tag is None:
                        tag = self._jp_output_buf.create_tag(f"kanji-{ord(txt)}")
                        self._kanji_char_tags[txt] = tag
                    self._jp_output_buf.insert_with_tags(end_iter, txt, tag)
                else:
                    self._jp_output_buf.insert(end_iter, txt)
                end_iter = self._jp_output_buf.get_end_iter()
            self._refresh_kanji_tag_styles()
            self._jp_output_view.show()
        else:
            self._jp_output_view.hide()

        # Render Kanji quick strip
        self._clear_flow(self._kanji_strip_flow)
        self._strip_kanji_buttons.clear()
        if result.kanji:
            for entry in result.kanji:
                ch = entry["kanji"]
                chip = Gtk.Button(label=ch)
                chip.get_style_context().add_class("omayaku-kanji-chip")
                chip.set_tooltip_text(entry.get("primary_meaning", ""))
                chip.connect("clicked", lambda _b, e=entry: self.select_kanji(e))
                chip.connect("realize", self._set_hand_cursor)
                self._kanji_strip_flow.add(chip)
                self._strip_kanji_buttons[ch] = chip
            for child in self._kanji_strip_row.get_children():
                child.show_all()
            self._kanji_strip_row.show()
        else:
            self._kanji_strip_row.hide()

        self.select_kanji(None)

    @staticmethod
    def _set_hand_cursor(widget: Gtk.Widget) -> None:
        win = widget.get_window()
        if win is not None:
            cursor = Gdk.Cursor.new_for_display(widget.get_display(), Gdk.CursorType.HAND2)
            win.set_cursor(cursor)

    def select_kanji(self, entry: dict[str, Any] | None) -> None:
        if entry is not None and self.selected_kanji and self.selected_kanji["kanji"] == entry["kanji"]:
            entry = None
        self.selected_kanji = entry

        # Update highlight styles on inline TextTags and strip chips
        self._refresh_kanji_tag_styles()
        sel_char = entry["kanji"] if entry else ""
        for ch, chip in self._strip_kanji_buttons.items():
            ctx = chip.get_style_context()
            if ch == sel_char:
                ctx.add_class("omayaku-kanji-chip-selected")
            else:
                ctx.remove_class("omayaku-kanji-chip-selected")

        if entry is None:
            self._kanji_card.hide()
            return

        self._kanji_hero.set_text(entry["kanji"])
        self._kanji_meaning_label.set_text(", ".join(entry.get("meanings", [])) or "No English meaning listed")

        # Rebuild On'yomi row
        for child in list(self._onyomi_row.get_children()):
            self._onyomi_row.remove(child)
        onyomi = entry.get("onyomi") or []
        if onyomi:
            tag = Gtk.Label(label="ON ")
            tag.get_style_context().add_class("omayaku-section-label")
            self._onyomi_row.pack_start(tag, False, False, 0)
            for reading in onyomi[:8]:
                pill = Gtk.Label(label=reading)
                pill.get_style_context().add_class("omayaku-pill-on")
                self._onyomi_row.pack_start(pill, False, False, 0)
            self._onyomi_row.show_all()
        else:
            self._onyomi_row.hide()

        # Rebuild Kun'yomi row
        for child in list(self._kunyomi_row.get_children()):
            self._kunyomi_row.remove(child)
        kunyomi = entry.get("kunyomi") or []
        if kunyomi:
            tag = Gtk.Label(label="KUN")
            tag.get_style_context().add_class("omayaku-section-label")
            self._kunyomi_row.pack_start(tag, False, False, 0)
            for reading in kunyomi[:8]:
                pill = Gtk.Label(label=reading)
                pill.get_style_context().add_class("omayaku-pill-kun")
                self._kunyomi_row.pack_start(pill, False, False, 0)
            self._kunyomi_row.show_all()
        else:
            self._kunyomi_row.hide()

        # Rebuild metadata row
        for child in list(self._kanji_meta_row.get_children()):
            self._kanji_meta_row.remove(child)
        if entry.get("jlpt_label"):
            jlpt = Gtk.Label(label=f"JLPT {entry['jlpt_label']}")
            jlpt.get_style_context().add_class("omayaku-pill-jlpt")
            self._kanji_meta_row.pack_start(jlpt, False, False, 0)
        if entry.get("grade_label"):
            g = Gtk.Label(label=entry["grade_label"])
            g.get_style_context().add_class("omayaku-muted")
            self._kanji_meta_row.pack_start(g, False, False, 0)
        if entry.get("strokes"):
            s = Gtk.Label(label=f"{entry['strokes']} strokes")
            s.get_style_context().add_class("omayaku-muted")
            self._kanji_meta_row.pack_start(s, False, False, 0)
        if entry.get("freq"):
            f = Gtk.Label(label=f"Freq #{entry['freq']}")
            f.get_style_context().add_class("omayaku-muted")
            self._kanji_meta_row.pack_start(f, False, False, 0)

        for child in self._kanji_card.get_children():
            child.show_all()
        if not onyomi:
            self._onyomi_row.hide()
        if not kunyomi:
            self._kunyomi_row.hide()
        self._kanji_card.show()

    # ------------------------------------------------------------------
    # Demo & Headless Screenshot Support
    # ------------------------------------------------------------------
    def _populate_demo_state(self) -> None:
        jp = "今日は東京で新しい日本語の翻訳アプリを開発しています。"
        self._input_buf.set_text("Today I am developing a new Japanese translation app in Tokyo.")
        entries = [e.to_dict() for e in self.kanji_dict.extract_kanji(jp)]
        tokens = self.kanji_dict.tokenize_text(jp)
        demo_res = TranslationResult(
            source_text="Today I am developing a new Japanese translation app in Tokyo.",
            translated_text=jp,
            source_lang="en",
            target_lang="ja",
            backend=self.config.backend,
            elapsed_ms=142,
            japanese_text=jp,
            kanji=entries,
            tokens=tokens,
        )
        self.render_result(demo_res)
        # Pre-select 訳 so the Kanji Inspector Card is expanded in preview!
        target_entry = next((e for e in entries if e["kanji"] == "訳"), entries[0] if entries else None)
        if target_entry:
            self.select_kanji(target_entry)

    def _capture_and_quit(self) -> bool:
        gdk_win = self.get_window()
        if gdk_win is not None:
            w = gdk_win.get_width()
            h = gdk_win.get_height()
            pb = Gdk.pixbuf_get_from_window(gdk_win, 0, 0, w, h)
            if pb is not None:
                Path(self._screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                pb.savev(self._screenshot_path, "png", [], [])
        Gtk.main_quit()
        return False

    def _on_destroy(self, *_args: Any) -> None:
        self.kanji_dict.close()
        Gtk.main_quit()


def _start_ipc_server(win: OmaYakuWindow) -> None:
    sock_path = _socket_path()
    try:
        sock_path.unlink(missing_ok=True)
    except OSError:
        pass

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(sock_path))
    os.chmod(sock_path, 0o600)
    server.listen(5)

    def loop() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                break
            with conn:
                raw = conn.recv(65536).decode("utf-8", errors="replace")
                try:
                    cmd = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                def handle(payload: dict[str, Any] = cmd) -> bool:
                    action = payload.get("action")
                    if action == "toggle":
                        if win.is_visible():
                            win.hide()
                        else:
                            win.show()
                            win.present()
                    elif action == "selection":
                        win.show()
                        win.present()
                        win.translate_from_clipboard()
                    elif action == "text":
                        win.show()
                        win.present()
                        win.set_input_and_translate(payload.get("text", ""))
                    elif action == "reload-theme":
                        win.apply_theme(load_theme(win.theme_override))
                    return False

                GLib.idle_add(handle)

    threading.Thread(target=loop, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="omayaku",
        description="OmaYaku standalone Omarchy-themed EN <-> JA translator",
    )
    parser.add_argument("--version", action="version", version=f"omayaku {__version__}")
    parser.add_argument("--toggle", action="store_true", help="Toggle running OmaYaku window via IPC")
    parser.add_argument("--selection", action="store_true", help="Open and translate selection/clipboard")
    parser.add_argument("--text", default="", help="Open and immediately translate TEXT")
    parser.add_argument("--theme", default="", help="Preview a specific Omarchy preset theme")
    parser.add_argument("--demo", action="store_true", help="Launch with offline sample translation & kanji card")
    parser.add_argument("--screenshot", default="", help="Capture PNG screenshot and exit (for verification)")
    args = parser.parse_args(argv)

    # Try IPC to an existing instance first when toggling/summoning
    if not args.screenshot and not args.demo:
        if args.toggle and send_ipc_command({"action": "toggle"}):
            return 0
        if args.selection and send_ipc_command({"action": "selection"}):
            return 0
        if args.text and send_ipc_command({"action": "text", "text": args.text}):
            return 0

    cfg = Config.load()
    initial = args.text
    if args.selection and not initial:
        initial = read_clipboard(prefer_primary=True)

    win = OmaYakuWindow(
        config=cfg,
        theme_override=args.theme,
        initial_text=initial,
        demo_mode=args.demo,
        screenshot_path=args.screenshot,
    )
    if not args.screenshot:
        _start_ipc_server(win)

    win.show_all()
    Gtk.main()
    if not args.screenshot:
        try:
            _socket_path().unlink(missing_ok=True)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
