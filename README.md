# OmaYaku (訳) — Omarchy-Native English ↔ Japanese Translator

**Disclaimer: 100% Vibe-coded using Gemini Neon.** Do with that information what you will. 

**OmaYaku** is a lightweight, keyboard-first English ↔ Japanese text translator designed around the **Omarchy** design language, dynamic theme system, and Hyprland workflow — with **instant offline KANJIDIC2 kanji lookup** built right into every translation.

<p align="center">
  <img src="assets/tokyo-night.png" alt="OmaYaku in Omarchy Tokyo Night theme" width="760">
</p>

### Dynamic Omarchy Theme Sync

Automatically adapts live to your active Omarchy theme (`Super + Ctrl + T`):

| Gruvbox Dark | Catppuccin Latte (Light) |
| :---: | :---: |
| ![OmaYaku in Gruvbox Dark theme](assets/gruvbox.png) | ![OmaYaku in Catppuccin Latte light theme](assets/catppuccin-latte.png) |

---

## Features

- **Omarchy 4 (Quattro) Native Shell Plugin** (`plugin/`):
  - Fullscreen Wayland layer-shell **Overlay** (`Overlay.qml`) + top-bar **Bar Widget** (`BarWidget.qml`)
  - Uses `qs.Commons as Commons` (`Commons.Color`, Qt 6.12-safe) and `qs.Ui` (`BorderSurface`) so colors, surfaces, borders, fonts, and corner radii update live whenever you switch Omarchy themes (`Super + Ctrl + T`).
- **Standalone Omarchy-Themed Desktop App** (`omayaku`):
  - Borderless floating GTK3 app that reads `~/.config/omarchy/current/theme/colors.toml` directly, live-watches theme changes, responds to `SIGUSR1`, and includes 9 authentic Omarchy preset themes for previewing on non-Omarchy systems.
- **Interactive Inline Kanji Lookup (100% Offline)**:
  - Bundled SQLite index of all **13,108** official EDRDG **KANJIDIC2** characters (`data/kanjidic.db`, 1.1 MB).
  - Click any kanji character directly inside a translation (or in the quick kanji strip) to expand its **English meanings**, **On'yomi** (katakana), **Kun'yomi** (hiragana), **JLPT level**, **school grade**, **stroke count**, and **newspaper frequency**.
- **Pluggable Multi-Backend Translation**:
  - **Google Translate** (default, instant, zero-config, with automatic Lingva fallback)
  - **Lingva** (privacy-friendly proxy)
  - **DeepL API** (Free `:fx` and Pro keys auto-detected)
  - **Ollama** (100% offline local LLM, e.g. `qwen2.5:7b`)
  - **LibreTranslate** (100% offline local or self-hosted)
- **Collision-Free OS Hotkeys**:
  - Audited against Omarchy's default `bindings.lua` layout (`Super + J` is window split toggle; `Super + Shift + Arrows` swaps windows; **`Super + Shift + J` is unbound in stock Omarchy**).
  - `SUPER + SHIFT + J` — Toggle translator overlay (`omayaku-toggle`)
  - `SUPER + SHIFT + ALT + J` — Summon overlay and immediately translate current selection / clipboard (`omayaku-toggle --selection`)

---

## Quick Start

### 1. Install on Omarchy 4 (via `omarchy plugin add` or `./install.sh`)

```bash
# Option A: Full install (Omarchy 4 plugin + standalone GTK fallback + Hyprland hotkeys)
git clone https://github.com/Krieger1356/omayaku.git
cd omayaku && ./install.sh

# Option B: Direct Omarchy 4 plugin install (once public / via SSH)
omarchy plugin add https://github.com/Krieger1356/omayaku.git --enable
```

Useful installer flags:
- `./install.sh --dry-run` — inspect all planned changes without modifying files
- `./install.sh --plugin-only` — install only the CLI backend + Omarchy 4 Quickshell plugin
- `./install.sh --standalone-only` — install only the CLI backend + standalone GTK app
- `./install.sh --no-keybinds` — skip modifying `~/.config/hypr/bindings.lua`
- `./install.sh --hotkey "SUPER + CTRL + J"` — bind a custom shortcut

### 2. Validate on Omarchy 4

```bash
omarchy plugin validate ~/.config/omarchy/plugins/io.github.krieger1356.omayaku
omarchy plugin enable io.github.krieger1356.omayaku
omarchy-shell shell toggle io.github.krieger1356.omayaku
```

### 3. Run Standalone / Preview Locally

```bash
# Launch with live Omarchy colors.toml (or Tokyo Night fallback)
./bin/omayaku

# Preview with a specific Omarchy theme & sample Japanese translation
./bin/omayaku --demo --theme catppuccin-mocha
./bin/omayaku --demo --theme gruvbox
./bin/omayaku --demo --theme catppuccin-latte
```

---

## Keyboard Shortcuts (Inside Overlay / App)

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Enter` | Translate immediately |
| `Ctrl + Shift + S` | Swap `EN ⇄ JA` (and move translation to input) |
| `Ctrl + Shift + C` | Copy translation to clipboard |
| `Ctrl + ,` | Toggle backend settings drawer |
| `Ctrl + L` | Focus input box |
| `Esc` | Close settings / kanji card / overlay |

---

## CLI Usage (`omayaku-cli`)

```bash
# Translate text (auto-detects EN <-> JA, outputs JSON with clickable kanji tokens)
./bin/omayaku-cli translate --text "Hello, Tokyo!"
./bin/omayaku-cli translate --text "日本語を勉強しています。"

# Offline KANJIDIC2 lookup (<1ms)
./bin/omayaku-cli kanji 訳
./bin/omayaku-cli kanji "翻訳"

# Configure backends via CLI or ~/.config/omayaku/config.json
./bin/omayaku-cli config set --key backend --value deepl
./bin/omayaku-cli config set --key deepl_api_key --value "YOUR_KEY:fx"
```

---

## Project Layout

```text
omayaku/
├── manifest.json            # Omarchy 4 plugin manifest (schemaVersion: 1)
├── preview.png              # Root preview image for Omarchy Plugin Marketplace
├── bin/
│   ├── omayaku              # Standalone GTK3 desktop app entry point
│   ├── omayaku-cli          # JSON CLI backend (used by QML plugin & scripts)
│   └── omayaku-toggle       # Smart OS hotkey dispatcher (omarchy-shell -> GTK fallback)
├── data/
│   └── kanjidic.db          # Indexed offline EDRDG KANJIDIC2 SQLite DB (13,108 kanji)
├── integrations/
│   ├── hypr/bindings.lua    # Omarchy 4 Lua hotkey snippet
│   ├── hypr/bindings.conf   # Classic Hyprland keybinds + floating window rules
│   ├── omarchy/theme-set-hook.sh
│   └── omayaku.desktop
├── omayaku/                 # Shared zero-dependency Python core
│   ├── app_gtk.py           # Standalone Omarchy-themed GTK3 app + IPC toggle server
│   ├── cli.py               # JSON CLI
│   ├── clipboard.py         # Wayland (wl-paste/wl-copy) + X11 (xclip/xsel) helpers
│   ├── config.py            # Persistent config (~/.config/omayaku/config.json)
│   ├── css.py               # Dynamic GTK3 CSS generator from Omarchy palette
│   ├── kanji.py             # Offline KANJIDIC2 lookup & clickable-token splitter
│   ├── language.py          # EN <-> JA auto-detection & CJK kanji classification
│   ├── theme.py             # colors.toml parser, presets & live theme watcher
│   └── translators.py       # Multi-backend translator (Google/Lingva/DeepL/Ollama/LibreTranslate)
├── plugin/                  # Native Omarchy 4 (Quattro) Quickshell QML components
│   ├── Overlay.qml
│   ├── BarWidget.qml
│   ├── KanjiCard.qml
│   ├── SettingsDrawer.qml
│   └── ThemeTokens.qml
├── scripts/
│   └── build_kanjidic.py    # Reproducible KANJIDIC2 XML -> SQLite builder
├── tests/                   # Comprehensive unit, integration, QML & UI tests
├── install.sh
└── uninstall.sh
```

## License & Attribution

- Kanji dictionary data is derived from **KANJIDIC2**, copyright © Electronic Dictionary Research and Development Group (EDRDG), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
