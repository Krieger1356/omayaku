"""Omarchy dynamic theme loader, palette derivation, and live change watcher.

Reads ~/.config/omarchy/current/theme/colors.toml (Omarchy's canonical theme file)
with authentic built-in Omarchy theme presets for standalone preview/fallback.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


OMARCHY_CURRENT_DIR = Path.home() / ".config" / "omarchy" / "current"
OMARCHY_THEME_DIR = OMARCHY_CURRENT_DIR / "theme"
OMARCHY_COLORS_TOML = OMARCHY_THEME_DIR / "colors.toml"
OMARCHY_THEME_NAME_FILE = OMARCHY_CURRENT_DIR / "theme.name"


# Authentic Omarchy theme presets (matching Omarchy's official colors.toml palettes)
PRESET_THEMES: dict[str, dict[str, str]] = {
    "tokyo-night": {
        "name": "Tokyo Night",
        "mode": "dark",
        "background": "#1a1b26",
        "foreground": "#c0caf5",
        "accent": "#7aa2f7",
        "color0": "#15161e",
        "color1": "#f7768e",
        "color2": "#9ece6a",
        "color3": "#e0af68",
        "color4": "#7aa2f7",
        "color5": "#bb9af7",
        "color6": "#7dcfff",
        "color7": "#a9b1d6",
        "color8": "#565f89",
    },
    "catppuccin-mocha": {
        "name": "Catppuccin Mocha",
        "mode": "dark",
        "background": "#1e1e2e",
        "foreground": "#cdd6f4",
        "accent": "#89b4fa",
        "color0": "#181825",
        "color1": "#f38ba8",
        "color2": "#a6e3a1",
        "color3": "#f9e2af",
        "color4": "#89b4fa",
        "color5": "#cba6f7",
        "color6": "#94e2d5",
        "color7": "#bac2de",
        "color8": "#6c7086",
    },
    "gruvbox": {
        "name": "Gruvbox Dark",
        "mode": "dark",
        "background": "#282828",
        "foreground": "#ebdbb2",
        "accent": "#d79921",
        "color0": "#1d2021",
        "color1": "#fb4934",
        "color2": "#b8bb26",
        "color3": "#fabd2f",
        "color4": "#83a598",
        "color5": "#d3869b",
        "color6": "#8ec07c",
        "color7": "#d5c4a1",
        "color8": "#928374",
    },
    "nord": {
        "name": "Nord",
        "mode": "dark",
        "background": "#2e3440",
        "foreground": "#eceff4",
        "accent": "#88c0d0",
        "color0": "#242933",
        "color1": "#bf616a",
        "color2": "#a3be8c",
        "color3": "#ebcb8b",
        "color4": "#81a1c1",
        "color5": "#b48ead",
        "color6": "#88c0d0",
        "color7": "#d8dee9",
        "color8": "#616e88",
    },
    "kanagawa": {
        "name": "Kanagawa",
        "mode": "dark",
        "background": "#1f1f28",
        "foreground": "#dcd7ba",
        "accent": "#7e9cd8",
        "color0": "#16161d",
        "color1": "#e82424",
        "color2": "#98bb6c",
        "color3": "#e6c384",
        "color4": "#7e9cd8",
        "color5": "#957fb8",
        "color6": "#7aa89f",
        "color7": "#c8c093",
        "color8": "#727169",
    },
    "everforest": {
        "name": "Everforest",
        "mode": "dark",
        "background": "#2d353b",
        "foreground": "#d3c6aa",
        "accent": "#a7c080",
        "color0": "#232a2e",
        "color1": "#e67e80",
        "color2": "#a7c080",
        "color3": "#dbbc7f",
        "color4": "#7fbbb3",
        "color5": "#d699b6",
        "color6": "#83c092",
        "color7": "#d3c6aa",
        "color8": "#859289",
    },
    "rose-pine": {
        "name": "Rosé Pine",
        "mode": "dark",
        "background": "#191724",
        "foreground": "#e0def4",
        "accent": "#c4a7e7",
        "color0": "#1f1d2e",
        "color1": "#eb6f92",
        "color2": "#9ccfd8",
        "color3": "#f6c177",
        "color4": "#31748f",
        "color5": "#c4a7e7",
        "color6": "#ebbcba",
        "color7": "#e0def4",
        "color8": "#6e6a86",
    },
    "matte-black": {
        "name": "Matte Black",
        "mode": "dark",
        "background": "#121212",
        "foreground": "#bebebe",
        "accent": "#e68e0d",
        "color0": "#0c0c0c",
        "color1": "#d35f5f",
        "color2": "#8abeb7",
        "color3": "#e68e0d",
        "color4": "#81a2be",
        "color5": "#b294bb",
        "color6": "#8abeb7",
        "color7": "#bebebe",
        "color8": "#666666",
    },
    "catppuccin-latte": {
        "name": "Catppuccin Latte",
        "mode": "light",
        "background": "#eff1f5",
        "foreground": "#4c4f69",
        "accent": "#1e66f5",
        "color0": "#dce0e8",
        "color1": "#d20f39",
        "color2": "#40a02b",
        "color3": "#df8e1d",
        "color4": "#1e66f5",
        "color5": "#8839ef",
        "color6": "#179299",
        "color7": "#5c5f77",
        "color8": "#8c8fa1",
    },
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (26, 27, 38)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def blend_hex(c1: str, c2: str, ratio: float) -> str:
    """Blend c1 towards c2 by ratio (0.0 = c1, 1.0 = c2)."""
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex(
        (
            r1 + (r2 - r1) * ratio,
            g1 + (g2 - g1) * ratio,
            b1 + (b2 - b1) * ratio,
        )
    )


def hex_to_rgba(hex_color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def relative_luminance(hex_color: str) -> float:
    r, g, b = (c / 255.0 for c in _hex_to_rgb(hex_color))

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_fg_for(bg_hex: str) -> str:
    return "#111116" if relative_luminance(bg_hex) > 0.36 else "#f8f9fc"


def _normalize_hex(val: Any, fallback: str) -> str:
    if not isinstance(val, str):
        return fallback
    val = val.strip()
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", val):
        return val if val.startswith("#") else f"#{val}"
    if re.fullmatch(r"0x[0-9a-fA-F]{6}", val):
        return f"#{val[2:]}"
    return fallback


@dataclass(frozen=True)
class OmarchyTheme:
    name: str
    source: str  # "omarchy-live" or "preset:<key>"
    mode: str    # "dark" or "light"
    bg: str
    bg_surface: str
    bg_card: str
    bg_hover: str
    fg: str
    fg_muted: str
    accent: str
    accent_fg: str
    accent_soft: str
    border: str
    border_subtle: str
    onyomi: str
    onyomi_bg: str
    kunyomi: str
    kunyomi_bg: str
    jlpt: str
    jlpt_bg: str
    success: str
    warning: str
    error: str
    info: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def derive_theme(raw: dict[str, Any], *, name: str, source: str) -> OmarchyTheme:
    bg = _normalize_hex(raw.get("background"), "#1a1b26")
    fg = _normalize_hex(raw.get("foreground"), "#c0caf5")
    accent = _normalize_hex(raw.get("accent") or raw.get("color4"), "#7aa2f7")
    color1 = _normalize_hex(raw.get("color1"), "#f7768e")
    color2 = _normalize_hex(raw.get("color2"), "#9ece6a")
    color3 = _normalize_hex(raw.get("color3"), "#e0af68")
    color4 = _normalize_hex(raw.get("color4"), accent)
    color5 = _normalize_hex(raw.get("color5"), "#bb9af7")
    color6 = _normalize_hex(raw.get("color6"), "#7dcfff")
    color8 = _normalize_hex(raw.get("color8"), blend_hex(bg, fg, 0.45))

    explicit_mode = str(raw.get("mode", "")).strip().lower()
    if explicit_mode in ("light", "dark"):
        mode = explicit_mode
    else:
        mode = "light" if relative_luminance(bg) > 0.42 else "dark"

    is_light = mode == "light"
    bg_surface = blend_hex(bg, fg, 0.055 if not is_light else 0.045)
    bg_card = blend_hex(bg, fg, 0.09 if not is_light else 0.075)
    bg_hover = blend_hex(bg, fg, 0.14 if not is_light else 0.11)
    fg_muted = color8 if abs(relative_luminance(color8) - relative_luminance(bg)) > 0.12 else blend_hex(bg, fg, 0.58)
    border = blend_hex(bg, accent, 0.55)
    border_subtle = blend_hex(bg, fg, 0.18 if not is_light else 0.16)

    return OmarchyTheme(
        name=name,
        source=source,
        mode=mode,
        bg=bg,
        bg_surface=bg_surface,
        bg_card=bg_card,
        bg_hover=bg_hover,
        fg=fg,
        fg_muted=fg_muted,
        accent=accent,
        accent_fg=contrast_fg_for(accent),
        accent_soft=hex_to_rgba(accent, 0.16 if not is_light else 0.14),
        border=border,
        border_subtle=border_subtle,
        onyomi=color4,
        onyomi_bg=hex_to_rgba(color4, 0.17 if not is_light else 0.13),
        kunyomi=color2,
        kunyomi_bg=hex_to_rgba(color2, 0.17 if not is_light else 0.13),
        jlpt=color5,
        jlpt_bg=hex_to_rgba(color5, 0.18 if not is_light else 0.14),
        success=color2,
        warning=color3,
        error=color1,
        info=color6,
    )


def _load_omarchy_live_colors(theme_dir: Path | None = None) -> tuple[dict[str, Any], str] | None:
    tdir = theme_dir or OMARCHY_THEME_DIR
    colors_toml = tdir / "colors.toml"
    if not colors_toml.exists():
        return None
    try:
        raw = tomllib.loads(colors_toml.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None

    # Resolve human-friendly theme name
    name = "Omarchy"
    if theme_dir is None and OMARCHY_THEME_NAME_FILE.exists():
        try:
            name = OMARCHY_THEME_NAME_FILE.read_text(encoding="utf-8").strip() or name
        except OSError:
            pass
    elif tdir.is_symlink():
        try:
            name = tdir.resolve().name.replace("-", " ").title()
        except OSError:
            pass
    return raw, name


def load_theme(
    theme_override: str = "",
    *,
    omarchy_theme_dir: Path | None = None,
) -> OmarchyTheme:
    """Load active Omarchy theme from colors.toml, or a named preset."""
    override = theme_override.strip().lower()
    if override and override in PRESET_THEMES:
        preset = PRESET_THEMES[override]
        return derive_theme(preset, name=preset["name"], source=f"preset:{override}")

    live = _load_omarchy_live_colors(omarchy_theme_dir)
    if live is not None:
        raw, name = live
        return derive_theme(raw, name=name, source="omarchy-live")

    preset = PRESET_THEMES["tokyo-night"]
    return derive_theme(preset, name=preset["name"], source="preset:tokyo-night")


class ThemeWatcher:
    """Lightweight poll-based watcher for Omarchy's active theme symlink & colors.toml."""

    def __init__(self, theme_dir: Path | None = None) -> None:
        self.theme_dir = theme_dir or OMARCHY_THEME_DIR
        self._last_sig = self._snapshot()

    def _snapshot(self) -> tuple[str, float, float]:
        target = ""
        try:
            if self.theme_dir.exists() or self.theme_dir.is_symlink():
                target = str(self.theme_dir.resolve())
        except OSError:
            pass
        colors_mtime = 0.0
        colors_path = self.theme_dir / "colors.toml"
        try:
            if colors_path.exists():
                colors_mtime = colors_path.stat().st_mtime
        except OSError:
            pass
        name_mtime = 0.0
        try:
            if OMARCHY_THEME_NAME_FILE.exists():
                name_mtime = OMARCHY_THEME_NAME_FILE.stat().st_mtime
        except OSError:
            pass
        return (target, colors_mtime, name_mtime)

    def has_changed(self) -> bool:
        sig = self._snapshot()
        if sig != self._last_sig:
            self._last_sig = sig
            return True
        return False
