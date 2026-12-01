import QtQuick
import qs.Commons as Commons

// Reactive Omarchy theme bridge.
// Always qualifies `Commons.Color` to stay safe under Qt 6.12's built-in `Color` singleton.
QtObject {
    id: tokens

    readonly property var _menu: Commons.Color && Commons.Color.menu ? Commons.Color.menu : null
    readonly property var _popups: Commons.Color && Commons.Color.popups ? Commons.Color.popups : null
    readonly property var _style: Commons.Style ? Commons.Style : null

    readonly property color bg: _menu && _menu.background !== undefined
        ? _menu.background
        : (_popups && _popups.background !== undefined
            ? _popups.background
            : (Commons.Color && Commons.Color.background !== undefined ? Commons.Color.background : "#1a1b26"))

    readonly property color fg: _menu && _menu.text !== undefined
        ? _menu.text
        : (_popups && _popups.text !== undefined
            ? _popups.text
            : (Commons.Color && Commons.Color.foreground !== undefined ? Commons.Color.foreground : "#c0caf5"))

    readonly property color fgMuted: Commons.Color && Commons.Color.muted !== undefined
        ? Commons.Color.muted
        : Qt.alpha(fg, 0.58)

    readonly property color accent: Commons.Color && Commons.Color.accent !== undefined
        ? Commons.Color.accent
        : "#7aa2f7"

    readonly property color border: _popups && _popups.border !== undefined
        ? _popups.border
        : (_menu && _menu.border !== undefined ? _menu.border : accent)

    readonly property bool isLight: (0.2126 * bg.r + 0.7152 * bg.g + 0.0722 * bg.b) > 0.5

    readonly property color borderSubtle: Qt.alpha(fg, 0.16)
    readonly property color surface: Qt.tint(bg, Qt.alpha(fg, 0.055))
    readonly property color card: Qt.tint(bg, Qt.alpha(fg, 0.095))
    readonly property color hover: Qt.tint(bg, Qt.alpha(fg, 0.14))
    readonly property color accentSoft: Qt.alpha(accent, 0.18)

    readonly property color accentFg: {
        const lum = 0.2126 * accent.r + 0.7152 * accent.g + 0.0722 * accent.b
        return lum > 0.45 ? "#111116" : "#f8f9fc"
    }

    readonly property color onyomi: accent
    readonly property color onyomiBg: Qt.alpha(accent, 0.16)
    readonly property color kunyomi: isLight ? "#40a02b" : "#9ece6a"
    readonly property color kunyomiBg: Qt.alpha(kunyomi, 0.16)
    readonly property color jlpt: isLight ? "#8839ef" : "#bb9af7"
    readonly property color jlptBg: Qt.alpha(jlpt, 0.16)
    readonly property color error: Commons.Color && Commons.Color.urgent !== undefined
        ? Commons.Color.urgent
        : (isLight ? "#d20f39" : "#f7768e")
    readonly property color errorBg: Qt.alpha(error, 0.14)

    readonly property string fontFamily: _style && _style.font && _style.font.family
        ? _style.font.family
        : "JetBrainsMono Nerd Font"

    readonly property string jpFontFamily: "Noto Sans CJK JP"

    readonly property int radius: _style && _style.cornerRadius !== undefined
        ? _style.cornerRadius
        : 0

    readonly property int chipRadius: Math.min(radius, 4)

    function space(n) {
        if (_style && typeof _style.space === "function") {
            return _style.space(n)
        }
        return n
    }
}
