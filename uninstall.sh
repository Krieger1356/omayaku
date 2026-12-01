#!/usr/bin/env bash
# Clean uninstaller for OmaYaku.

set -euo pipefail

PLUGIN_ID="io.github.krieger1356.omayaku"
INSTALL_SHARE="${XDG_DATA_HOME:-$HOME/.local/share}/omayaku"
INSTALL_BIN="${HOME}/.local/bin"
OMARCHY_PLUGIN_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/plugins/${PLUGIN_ID}"
OMARCHY_HOOK="${XDG_CONFIG_HOME:-$HOME/.config}/omarchy/hooks/theme-set.d/omayaku.sh"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/omayaku.desktop"
HYPR_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/hypr"

if command -v omarchy >/dev/null 2>&1; then
    omarchy plugin disable "${PLUGIN_ID}" 2>/dev/null || true
fi

rm -rf "${INSTALL_SHARE}" "${OMARCHY_PLUGIN_DIR}"
rm -f "${INSTALL_BIN}/omayaku" "${INSTALL_BIN}/omayaku-cli" "${INSTALL_BIN}/omayaku-toggle"
rm -f "${OMARCHY_HOOK}" "${DESKTOP_FILE}"

for cfg in "${HYPR_DIR}/bindings.lua" "${HYPR_DIR}/bindings.conf"; do
    if [[ -f "$cfg" ]] && grep -q ">>> omayaku >>>" "$cfg"; then
        python3 - "$cfg" <<'PY'
import re, sys
from pathlib import Path
p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
cleaned = re.sub(r"\n?(--|#) >>> omayaku >>>.*?(--|#) <<< omayaku <<<\n?", "\n", text, flags=re.S)
p.write_text(cleaned.strip() + "\n", encoding="utf-8")
PY
        echo "==> Removed OmaYaku bindings from $cfg"
    fi
done

echo "OmaYaku uninstalled. User config kept at ~/.config/omayaku/config.json (remove manually if desired)."
