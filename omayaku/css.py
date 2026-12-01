"""Dynamic GTK3 CSS generator faithful to the Omarchy design language."""

from __future__ import annotations

from .theme import OmarchyTheme


def build_gtk_css(t: OmarchyTheme) -> str:
    """Render complete Omarchy-styled GTK3 stylesheet for the given theme."""
    return f"""
window.omayaku-window {{
    background-color: {t.bg};
    color: {t.fg};
    font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", "Noto Sans CJK JP", monospace;
    font-size: 13px;
}}

.omayaku-frame {{
    background-color: {t.bg};
    border: 2px solid {t.border};
    padding: 16px;
}}

.omayaku-badge {{
    background-color: {t.accent};
    color: {t.accent_fg};
    font-family: "Noto Sans CJK JP", sans-serif;
    font-weight: 700;
    font-size: 15px;
    padding: 2px 7px;
    border-radius: 2px;
}}

.omayaku-title {{
    color: {t.fg};
    font-weight: 700;
    font-size: 14px;
    letter-spacing: 1.5px;
}}

.omayaku-muted {{
    color: {t.fg_muted};
    font-size: 11px;
}}

.omayaku-section-label {{
    color: {t.fg_muted};
    font-weight: 700;
    font-size: 10px;
    letter-spacing: 0.8px;
}}

.omayaku-hint {{
    color: {t.accent};
    font-size: 11px;
}}

.omayaku-surface {{
    background-color: {t.bg_surface};
    border: 1px solid {t.border_subtle};
    padding: 10px;
}}

.omayaku-surface-focused {{
    background-color: {t.bg_surface};
    border: 1px solid {t.accent};
    padding: 10px;
}}

.omayaku-card {{
    background-color: {t.bg_card};
    border: 1px solid {t.border};
    padding: 12px;
}}

.omayaku-error {{
    background-color: {t.bg_card};
    border: 1px solid {t.error};
    color: {t.error};
    padding: 8px 10px;
    font-size: 12px;
}}

textview.omayaku-input,
textview.omayaku-input text {{
    background-color: {t.bg_surface};
    color: {t.fg};
    font-family: "Noto Sans CJK JP", "JetBrainsMono Nerd Font", sans-serif;
    font-size: 16px;
    caret-color: {t.accent};
}}

textview.omayaku-input selection {{
    background-color: {t.accent};
    color: {t.accent_fg};
}}

entry.omayaku-entry {{
    background-color: {t.bg};
    color: {t.fg};
    border: 1px solid {t.border_subtle};
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 24px;
    font-size: 12px;
}}

entry.omayaku-entry:focus {{
    border-color: {t.accent};
}}

button.omayaku-btn {{
    background-color: {t.bg_surface};
    background-image: none;
    color: {t.fg_muted};
    border: 1px solid {t.border_subtle};
    border-radius: 2px;
    padding: 3px 10px;
    min-height: 22px;
    min-width: 18px;
    font-size: 11px;
    box-shadow: none;
    text-shadow: none;
}}

button.omayaku-btn:hover {{
    background-color: {t.bg_hover};
    color: {t.fg};
}}

button.omayaku-btn-active {{
    background-color: {t.accent_soft};
    background-image: none;
    color: {t.accent};
    border: 1px solid {t.accent};
    border-radius: 2px;
    padding: 3px 10px;
    min-height: 22px;
    min-width: 18px;
    font-size: 11px;
    font-weight: 700;
    box-shadow: none;
    text-shadow: none;
}}

button.omayaku-btn-primary {{
    background-color: {t.accent};
    background-image: none;
    color: {t.accent_fg};
    border: 1px solid {t.accent};
    border-radius: 2px;
    padding: 3px 12px;
    min-height: 22px;
    font-size: 11px;
    font-weight: 700;
    box-shadow: none;
    text-shadow: none;
}}

button.omayaku-btn-primary:hover {{
    opacity: 0.92;
}}

button.omayaku-icon-btn {{
    background-color: transparent;
    background-image: none;
    color: {t.fg_muted};
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 2px 6px;
    min-height: 22px;
    min-width: 22px;
    font-size: 14px;
    box-shadow: none;
    text-shadow: none;
}}

button.omayaku-icon-btn:hover {{
    background-color: {t.bg_hover};
    color: {t.fg};
}}

.omayaku-output-en {{
    color: {t.fg};
    font-family: "JetBrainsMono Nerd Font", "Noto Sans", sans-serif;
    font-size: 16px;
}}

textview.omayaku-output-jp,
textview.omayaku-output-jp text {{
    background-color: {t.bg_surface};
    color: {t.fg};
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 20px;
}}

textview.omayaku-output-jp-secondary,
textview.omayaku-output-jp-secondary text {{
    background-color: {t.bg_surface};
    color: {t.fg_muted};
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 15px;
}}

textview.omayaku-output-jp selection,
textview.omayaku-output-jp-secondary selection {{
    background-color: {t.accent};
    color: {t.accent_fg};
}}

button.omayaku-kanji-chip {{
    background-color: {t.bg_card};
    background-image: none;
    color: {t.fg};
    border: 1px solid {t.border_subtle};
    border-radius: 2px;
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 15px;
    padding: 2px 7px;
    min-width: 28px;
    min-height: 26px;
    box-shadow: none;
    text-shadow: none;
}}

button.omayaku-kanji-chip:hover {{
    background-color: {t.bg_hover};
    border-color: {t.accent};
}}

button.omayaku-kanji-chip-selected {{
    background-color: {t.accent};
    background-image: none;
    color: {t.accent_fg};
    border: 1px solid {t.accent};
}}

.omayaku-kanji-hero {{
    background-color: {t.bg_surface};
    border: 1px solid {t.accent};
    border-radius: 2px;
    color: {t.fg};
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 42px;
    padding: 6px 14px;
}}

.omayaku-kanji-meaning {{
    color: {t.fg};
    font-weight: 700;
    font-size: 14px;
}}

.omayaku-pill-on {{
    background-color: {t.onyomi_bg};
    color: {t.onyomi};
    border: 1px solid {t.onyomi};
    border-radius: 2px;
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 12px;
    padding: 1px 7px;
}}

.omayaku-pill-kun {{
    background-color: {t.kunyomi_bg};
    color: {t.kunyomi};
    border: 1px solid {t.kunyomi};
    border-radius: 2px;
    font-family: "Noto Sans CJK JP", sans-serif;
    font-size: 12px;
    padding: 1px 7px;
}}

.omayaku-pill-jlpt {{
    background-color: {t.jlpt_bg};
    color: {t.jlpt};
    border-radius: 2px;
    font-size: 10px;
    font-weight: 700;
    padding: 2px 7px;
}}

popover.omayaku-popover {{
    background-color: {t.bg_card};
    color: {t.fg};
    border: 1px solid {t.border};
    border-radius: 2px;
    padding: 6px;
}}

scrollbar slider {{
    background-color: {t.border_subtle};
    min-width: 6px;
    min-height: 6px;
    border-radius: 2px;
}}

scrollbar slider:hover {{
    background-color: {t.accent};
}}

.omayaku-footer {{
    color: {t.fg_muted};
    font-size: 10px;
}}
"""
