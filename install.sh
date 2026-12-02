#!/usr/bin/env bash
# Idempotent installer for OmaYaku (Omarchy 4 Quickshell plugin + standalone app + OS hotkeys).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ID="io.github.krieger1356.omayaku"
INSTALL_SHARE="${XDG_DATA_HOME:-$HOME/.local/share}/omayaku"
INSTALL_BIN="${HOME}/.local/bin"
OMARCHY_PLUGIN_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/${PLUGIN_ID}"
OMARCHY_HOOK_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/hooks/theme-set.d"
APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
HYPR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"

INSTALL_PLUGIN=true
INSTALL_STANDALONE=true
INSTALL_KEYBINDS=true
DRY_RUN=false
HOTKEY="SUPER + SHIFT + J"
HOTKEY_SEL="SUPER + SHIFT + ALT + J"

usage() {
    cat <<EOF
Usage: ./install.sh [options]

Options:
  --plugin-only       Install CLI backend + Omarchy 4 QML plugin only
  --standalone-only   Install CLI backend + standalone GTK app only
  --no-keybinds       Skip adding Hyprland hotkey bindings
  --hotkey KEY        Custom toggle hotkey (default: "SUPER + SHIFT + J")
  --dry-run           Print planned actions without modifying files
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --plugin-only) INSTALL_STANDALONE=false; shift ;;
        --standalone-only) INSTALL_PLUGIN=false; shift ;;
        --no-keybinds) INSTALL_KEYBINDS=false; shift ;;
        --hotkey) HOTKEY="$2"; HOTKEY_SEL="${2/SHIFT/SHIFT + ALT}"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

run() {
    if $DRY_RUN; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

echo "==> Installing OmaYaku from ${SCRIPT_DIR}"

if [[ ! -f "${SCRIPT_DIR}/data/kanjidic.db" ]]; then
    echo "Error: data/kanjidic.db is missing. Run scripts/build_kanjidic.py --download first." >&2
    exit 1
fi

# 1. Core Python backend, KANJIDIC2 DB, and CLI executables
echo "==> Installing core library & offline KANJIDIC2 database -> ${INSTALL_SHARE}"
run mkdir -p "${INSTALL_SHARE}" "${INSTALL_BIN}"
run rm -rf "${INSTALL_SHARE}/omayaku" "${INSTALL_SHARE}/data" "${INSTALL_SHARE}/bin"
run cp -r "${SCRIPT_DIR}/omayaku" "${INSTALL_SHARE}/omayaku"
run cp -r "${SCRIPT_DIR}/data" "${INSTALL_SHARE}/data"
run cp -r "${SCRIPT_DIR}/bin" "${INSTALL_SHARE}/bin"
run chmod +x "${INSTALL_SHARE}/bin/omayaku-cli" "${INSTALL_SHARE}/bin/omayaku" "${INSTALL_SHARE}/bin/omayaku-toggle"

run ln -sfn "${INSTALL_SHARE}/bin/omayaku-cli" "${INSTALL_BIN}/omayaku-cli"
run ln -sfn "${INSTALL_SHARE}/bin/omayaku-toggle" "${INSTALL_BIN}/omayaku-toggle"

if $INSTALL_STANDALONE; then
    run ln -sfn "${INSTALL_SHARE}/bin/omayaku" "${INSTALL_BIN}/omayaku"
    run mkdir -p "${APPLICATIONS_DIR}"
    run cp "${SCRIPT_DIR}/integrations/omayaku.desktop" "${APPLICATIONS_DIR}/omayaku.desktop"
    echo "==> Installed standalone app (${INSTALL_BIN}/omayaku) & desktop entry"
fi

# 2. Omarchy 4 Quickshell Plugin (mirrors `omarchy plugin add` repo layout)
if $INSTALL_PLUGIN; then
    echo "==> Installing Omarchy 4 Quickshell plugin -> ${OMARCHY_PLUGIN_DIR}"
    run mkdir -p "${OMARCHY_PLUGIN_DIR}"
    run rm -rf "${OMARCHY_PLUGIN_DIR}/plugin" "${OMARCHY_PLUGIN_DIR}/omayaku" "${OMARCHY_PLUGIN_DIR}/data" "${OMARCHY_PLUGIN_DIR}/bin"
    run cp "${SCRIPT_DIR}/manifest.json" "${OMARCHY_PLUGIN_DIR}/manifest.json"
    if [[ -f "${SCRIPT_DIR}/preview.png" ]]; then
        run cp "${SCRIPT_DIR}/preview.png" "${OMARCHY_PLUGIN_DIR}/preview.png"
    fi
    run cp -r "${SCRIPT_DIR}/plugin" "${OMARCHY_PLUGIN_DIR}/plugin"
    run cp -r "${SCRIPT_DIR}/omayaku" "${OMARCHY_PLUGIN_DIR}/omayaku"
    run cp -r "${SCRIPT_DIR}/data" "${OMARCHY_PLUGIN_DIR}/data"
    run cp -r "${SCRIPT_DIR}/bin" "${OMARCHY_PLUGIN_DIR}/bin"
    run chmod +x "${OMARCHY_PLUGIN_DIR}/bin/omayaku-cli" "${OMARCHY_PLUGIN_DIR}/bin/omayaku" "${OMARCHY_PLUGIN_DIR}/bin/omayaku-toggle"

    if command -v omarchy >/dev/null 2>&1; then
        echo "==> Validating & enabling plugin via omarchy CLI"
        run omarchy plugin validate "${OMARCHY_PLUGIN_DIR}" || true
        if command -v omarchy-shell >/dev/null 2>&1 && pgrep -x quickshell >/dev/null 2>&1; then
            run omarchy-shell shell rescanPlugins || true
            if ! $DRY_RUN; then
                # Give omarchy-shell a moment to settle after local file reload if needed.
                if ! omarchy plugin enable "${PLUGIN_ID}" 2>/dev/null; then
                    sleep 0.4
                    omarchy-shell shell rescanPlugins || true
                    omarchy plugin enable "${PLUGIN_ID}" || true
                fi
            else
                run omarchy plugin enable "${PLUGIN_ID}"
            fi
        else
            run omarchy plugin enable "${PLUGIN_ID}" || true
        fi
    else
        echo "    (omarchy CLI not detected on this host — plugin files staged at ${OMARCHY_PLUGIN_DIR})"
    fi
fi

# 3. Omarchy theme-set hook (live sync for standalone fallback)
if [[ -d "${XDG_CONFIG_HOME:-$HOME/.config}/omarchy" ]] || $DRY_RUN; then
    echo "==> Installing Omarchy theme-set hook -> ${OMARCHY_HOOK_DIR}/omayaku.sh"
    run mkdir -p "${OMARCHY_HOOK_DIR}"
    run cp "${SCRIPT_DIR}/integrations/omarchy/theme-set-hook.sh" "${OMARCHY_HOOK_DIR}/omayaku.sh"
    run chmod +x "${OMARCHY_HOOK_DIR}/omayaku.sh"
fi

# 4. Hyprland keybindings (collision-safe, idempotent)
if $INSTALL_KEYBINDS && [[ -d "${HYPR_DIR}" ]]; then
    if [[ -f "${HYPR_DIR}/bindings.lua" ]]; then
        TARGET="${HYPR_DIR}/bindings.lua"
        if grep -q ">>> omayaku >>>" "${TARGET}"; then
            echo "==> OmaYaku bindings already present in ${TARGET}"
        elif grep -qF "${HOTKEY}" "${TARGET}"; then
            echo "WARNING: '${HOTKEY}' is already referenced in ${TARGET}."
            echo "Skipping automatic keybind append to avoid collision. Add manually from integrations/hypr/bindings.lua."
        else
            echo "==> Appending Omarchy 4 keybindings (${HOTKEY}) -> ${TARGET}"
            if ! $DRY_RUN; then
                {
                    echo ""
                    echo "-- >>> omayaku >>>"
                    echo "o.bind(\"${HOTKEY}\", \"OmaYaku Translator (EN <-> JA)\", \"omayaku-toggle\")"
                    echo "o.bind(\"${HOTKEY_SEL}\", \"OmaYaku Translate Selection\", \"omayaku-toggle --selection\")"
                    echo "-- <<< omayaku <<<"
                } >> "${TARGET}"
            else
                echo "[dry-run] append bindings to ${TARGET}"
            fi
        fi
    elif [[ -f "${HYPR_DIR}/bindings.conf" ]]; then
        TARGET="${HYPR_DIR}/bindings.conf"
        if grep -q ">>> omayaku >>>" "${TARGET}"; then
            echo "==> OmaYaku bindings already present in ${TARGET}"
        else
            echo "==> Appending Hyprland keybindings -> ${TARGET}"
            if ! $DRY_RUN; then
                echo "" >> "${TARGET}"
                cat "${SCRIPT_DIR}/integrations/hypr/bindings.conf" >> "${TARGET}"
            else
                echo "[dry-run] append bindings to ${TARGET}"
            fi
        fi
    else
        echo "==> No ~/.config/hypr/bindings.lua or bindings.conf found; see integrations/hypr/ to wire hotkeys."
    fi
fi

echo ""
echo "OmaYaku installation complete!"
echo "  Toggle hotkey : ${HOTKEY}  (omayaku-toggle)"
echo "  Selection key : ${HOTKEY_SEL}  (omayaku-toggle --selection)"
echo "  Make sure ${INSTALL_BIN} is in your PATH."
