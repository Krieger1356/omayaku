pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons as Commons
import qs.Ui

// Native Omarchy 4.5 / 4.6+ Overlay plugin entry point for OmaYaku.
// Implements the shell lifecycle contract: open(payloadJson), close(), and opened.
Item {
    id: root

    // Host-injected properties from omarchy-shell
    property var shell: null
    property var manifest: null
    property string omarchyPath: ""

    property bool isOpen: false
    readonly property bool opened: isOpen
    property string sourceLang: "auto"   // "auto", "en", "ja"
    property string targetLang: "auto"   // "auto", "en", "ja"
    property string detectedSource: "en"
    property string detectedTarget: "ja"
    property string translatedText: ""
    property string japaneseText: ""
    property var tokens: []
    property var kanjiList: []
    property var selectedKanji: null
    property string errorText: ""
    property bool busy: false
    property int translateSeq: 0
    property int activeTranslateSeq: 0
    property int elapsedMs: 0
    property bool showSettings: false
    property bool copiedFlash: false

    // Persisted config state synced with omayaku-cli
    property string backend: "google"
    property string deeplApiKey: ""
    property string ollamaUrl: "http://localhost:11434"
    property string ollamaModel: "qwen2.5:7b"
    property string libretranslateUrl: "http://localhost:5000"
    property bool autoTranslate: true

    readonly property string cliCommand: {
        const bundled = Qt.resolvedUrl("../bin/omayaku-cli").toString()
        if (bundled.indexOf("file://") === 0) {
            return decodeURIComponent(bundled.slice(7))
        }
        return Quickshell.env("HOME") + "/.local/bin/omayaku-cli"
    }

    ThemeTokens {
        id: themeTokens
    }

    // -------------------------------------------------------------------------
    // Omarchy Overlay Contract: open(payloadJson) / close()
    // -------------------------------------------------------------------------
    function open(payloadJson) {
        let payload = {}
        if (typeof payloadJson === "string" && payloadJson.trim().length > 0) {
            try {
                payload = JSON.parse(payloadJson)
            } catch (e) {
                payload = {}
            }
        } else if (payloadJson && typeof payloadJson === "object") {
            payload = payloadJson
        }

        root.isOpen = true
        root.errorText = ""
        loadConfigProc.running = true

        Qt.callLater(function() {
            inputField.forceActiveFocus()
            if (payload.text && typeof payload.text === "string" && payload.text.trim().length > 0) {
                inputField.text = payload.text
                root.runTranslate()
            } else if (payload.mode === "selection" || payload.mode === "clipboard") {
                clipboardReadProc.running = true
            }
        })
    }

    function close() {
        root.isOpen = false
        root.showSettings = false
        debounceTimer.stop()
        root.cancelTranslate()
    }

    function swapLanguages() {
        if (root.sourceLang === "auto") {
            if (root.detectedSource === "en") {
                root.sourceLang = "ja"
                root.targetLang = "en"
            } else {
                root.sourceLang = "en"
                root.targetLang = "ja"
            }
        } else if (root.sourceLang === "en") {
            root.sourceLang = "ja"
            root.targetLang = "en"
        } else {
            root.sourceLang = "en"
            root.targetLang = "ja"
        }

        if (root.translatedText.trim().length > 0) {
            inputField.text = root.translatedText
            root.runTranslate()
        }
    }

    function selectKanjiEntry(entry) {
        if (!entry) return
        if (root.selectedKanji && root.selectedKanji.kanji === entry.kanji) {
            root.selectedKanji = null
        } else {
            root.selectedKanji = entry
        }
    }

    function translateTimeoutMs(backendId) {
        switch (backendId) {
        case "deepl": return 16000
        case "lingva": return 19000
        case "libretranslate": return 24000
        case "ollama": return 50000
        case "google":
        default:
            return 22000
        }
    }

    function cancelTranslate() {
        translateTimeoutTimer.stop()
        translateCleanupTimer.stop()
        root.activeTranslateSeq = 0
        if (translateProc.running) {
            translateProc.running = false
        }
        root.busy = false
    }

    function runTranslate() {
        const text = inputField.text.trim()
        if (text.length === 0) {
            root.cancelTranslate()
            root.translatedText = ""
            root.japaneseText = ""
            root.tokens = []
            root.kanjiList = []
            root.selectedKanji = null
            root.errorText = ""
            return
        }

        root.cancelTranslate()
        root.translateSeq += 1
        root.activeTranslateSeq = root.translateSeq
        root.busy = true
        root.errorText = ""
        translateProc.command = [
            root.cliCommand,
            "translate",
            "--text", text,
            "--source", root.sourceLang,
            "--target", root.targetLang,
            "--backend", root.backend
        ]
        translateTimeoutTimer.interval = root.translateTimeoutMs(root.backend)
        translateTimeoutTimer.restart()
        translateProc.running = true
    }

    function copyTranslation() {
        if (root.translatedText.trim().length === 0) return
        copyProc.command = [root.cliCommand, "copy", "--text", root.translatedText]
        copyProc.running = true
        root.copiedFlash = true
        copiedTimer.restart()
    }

    function backendLabel(id) {
        switch (id) {
        case "google": return "Google"
        case "lingva": return "Lingva"
        case "deepl": return "DeepL"
        case "ollama": return "Ollama"
        case "libretranslate": return "LibreTranslate"
        default: return id
        }
    }

    Timer {
        id: debounceTimer
        interval: 450
        repeat: false
        onTriggered: {
            if (root.autoTranslate && root.isOpen) {
                root.runTranslate()
            }
        }
    }

    Timer {
        id: copiedTimer
        interval: 1400
        repeat: false
        onTriggered: root.copiedFlash = false
    }

    Timer {
        id: translateTimeoutTimer
        interval: root.translateTimeoutMs(root.backend)
        repeat: false
        onTriggered: {
            if (root.activeTranslateSeq !== 0 || translateProc.running || root.busy) {
                translateCleanupTimer.stop()
                root.activeTranslateSeq = 0
                if (translateProc.running) {
                    translateProc.running = false
                }
                root.busy = false
                root.errorText = "Translation timed out."
            }
        }
    }

    Timer {
        id: translateCleanupTimer
        interval: 150
        repeat: false
        onTriggered: {
            if (root.activeTranslateSeq !== 0 && !translateProc.running) {
                translateTimeoutTimer.stop()
                root.activeTranslateSeq = 0
                root.busy = false
                root.errorText = "Translation process exited without output."
            }
        }
    }

    // -------------------------------------------------------------------------
    // Backend CLI Processes (Quickshell.Io.Process)
    // -------------------------------------------------------------------------
    Process {
        id: translateProc
        onRunningChanged: {
            if (!running && root.activeTranslateSeq !== 0) {
                translateCleanupTimer.restart()
            }
        }
        stdout: StdioCollector {
            onStreamFinished: {
                if (root.activeTranslateSeq === 0) {
                    return
                }
                root.activeTranslateSeq = 0
                translateTimeoutTimer.stop()
                translateCleanupTimer.stop()
                root.busy = false
                const raw = this.text.trim()
                if (!raw) {
                    root.errorText = "No response from omayaku-cli."
                    return
                }
                try {
                    const data = JSON.parse(raw)
                    if (!data.ok) {
                        root.errorText = data.error || "Translation failed."
                        return
                    }
                    root.translatedText = data.translated_text || ""
                    root.detectedSource = data.source_lang || "en"
                    root.detectedTarget = data.target_lang || "ja"
                    root.japaneseText = data.japanese_text || ""
                    root.tokens = data.tokens || []
                    root.kanjiList = data.kanji || []
                    root.elapsedMs = data.elapsed_ms || 0
                    root.selectedKanji = null
                    root.errorText = ""
                } catch (e) {
                    root.errorText = "Failed to parse translation output."
                }
            }
        }
    }

    Process {
        id: clipboardReadProc
        command: [root.cliCommand, "clipboard"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const data = JSON.parse(this.text.trim())
                    if (data.ok && data.text && data.text.trim().length > 0) {
                        inputField.text = data.text
                        root.runTranslate()
                    }
                } catch (e) {}
            }
        }
    }

    Process {
        id: copyProc
    }

    Process {
        id: loadConfigProc
        command: [root.cliCommand, "config", "get", "--reveal-secrets"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const data = JSON.parse(this.text.trim())
                    if (data.ok && data.config) {
                        root.backend = data.config.backend || "google"
                        root.deeplApiKey = data.config.deepl_api_key || ""
                        root.ollamaUrl = data.config.ollama_url || "http://localhost:11434"
                        root.ollamaModel = data.config.ollama_model || "qwen2.5:7b"
                        root.libretranslateUrl = data.config.libretranslate_url || "http://localhost:5000"
                        root.autoTranslate = data.config.auto_translate !== false
                    }
                } catch (e) {}
            }
        }
    }

    Process {
        id: saveConfigProc
    }

    function saveSettings(backend, deeplKey, ollamaUrl, ollamaModel, libreUrl, autoTr) {
        root.backend = backend
        root.deeplApiKey = deeplKey
        root.ollamaUrl = ollamaUrl
        root.ollamaModel = ollamaModel
        root.libretranslateUrl = libreUrl
        root.autoTranslate = autoTr
        root.showSettings = false

        const payload = JSON.stringify({
            backend: backend,
            deepl_api_key: deeplKey,
            ollama_url: ollamaUrl,
            ollama_model: ollamaModel,
            libretranslate_url: libreUrl,
            auto_translate: autoTr
        })
        saveConfigProc.command = [root.cliCommand, "config", "set-json", "--json", payload]
        saveConfigProc.running = true
    }

    // -------------------------------------------------------------------------
    // Fullscreen Wayland Layer-Shell Overlay Surface (qs.Ui.OverlayWindow)
    // -------------------------------------------------------------------------
    OverlayWindow {
        id: overlayWindow

        shown: root.isOpen
        shownLayer: WlrLayer.Overlay
        shownKeyboardFocus: WlrKeyboardFocus.Exclusive
        WlrLayershell.namespace: "omayaku-translator"

        // Dimmed backdrop; clicking outside dismisses overlay
        Rectangle {
            anchors.fill: parent
            color: Qt.alpha("#000000", 0.48)

            MouseArea {
                anchors.fill: parent
                onClicked: root.close()
            }
        }

        // Centered Omarchy BorderSurface modal
        BorderSurface {
            id: surface

            anchors.centerIn: parent
            width: Math.min(780, parent.width - 48)
            height: Math.min(mainLayout.implicitHeight + themeTokens.space(32), parent.height - 64)
            color: themeTokens.bg
            radius: themeTokens.radius
            borderSpec: Commons.Border
                ? Commons.Border.surfaceSpec("popups", "border", themeTokens.border, 2)
                : null

            // Absorb clicks inside the card so backdrop doesn't close it
            MouseArea {
                anchors.fill: parent
                onClicked: function(mouse) { mouse.accepted = true }
            }

            // Global overlay keyboard shortcuts
            Keys.onEscapePressed: {
                if (root.showSettings) {
                    root.showSettings = false
                } else if (root.selectedKanji !== null) {
                    root.selectedKanji = null
                } else {
                    root.close()
                }
            }

            Shortcut {
                sequences: ["Ctrl+Return", "Ctrl+Enter"]
                enabled: root.isOpen
                onActivated: root.runTranslate()
            }

            Shortcut {
                sequence: "Ctrl+Shift+S"
                enabled: root.isOpen
                onActivated: root.swapLanguages()
            }

            Shortcut {
                sequence: "Ctrl+Shift+C"
                enabled: root.isOpen
                onActivated: root.copyTranslation()
            }

            Shortcut {
                sequence: "Ctrl+,"
                enabled: root.isOpen
                onActivated: root.showSettings = !root.showSettings
            }

            ColumnLayout {
                id: mainLayout
                anchors.fill: parent
                anchors.margins: themeTokens.space(16)
                spacing: themeTokens.space(12)

                // =============================================================
                // HEADER BAR
                // =============================================================
                RowLayout {
                    Layout.fillWidth: true
                    spacing: themeTokens.space(10)

                    Rectangle {
                        Layout.preferredWidth: 26
                        Layout.preferredHeight: 26
                        radius: themeTokens.chipRadius
                        color: themeTokens.accent

                        Text {
                            anchors.centerIn: parent
                            text: "訳"
                            font.family: themeTokens.jpFontFamily
                            font.pixelSize: 15
                            font.bold: true
                            color: themeTokens.accentFg
                        }
                    }

                    Text {
                        text: "OMAYAKU"
                        font.family: themeTokens.fontFamily
                        font.pixelSize: 14
                        font.bold: true
                        font.letterSpacing: 1.4
                        color: themeTokens.fg
                    }

                    Item { Layout.fillWidth: true }

                    // Direction switcher pills: AUTO | EN→JA | JA→EN
                    Row {
                        spacing: 2

                        Repeater {
                            model: [
                                { id: "auto", label: "AUTO" },
                                { id: "en", label: "EN → JA" },
                                { id: "ja", label: "JA → EN" }
                            ]

                            Rectangle {
                                id: dirPill
                                required property var modelData
                                readonly property bool active: root.sourceLang === modelData.id

                                width: dirLbl.implicitWidth + 16
                                height: 26
                                radius: themeTokens.chipRadius
                                color: dirPill.active ? themeTokens.accentSoft : (dirMouse.containsMouse ? themeTokens.hover : "transparent")
                                border.color: dirPill.active ? themeTokens.accent : themeTokens.borderSubtle
                                border.width: 1

                                Text {
                                    id: dirLbl
                                    anchors.centerIn: parent
                                    text: dirPill.modelData.label
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 11
                                    font.bold: dirPill.active
                                    color: dirPill.active ? themeTokens.accent : themeTokens.fgMuted
                                }

                                MouseArea {
                                    id: dirMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.sourceLang = dirPill.modelData.id
                                        root.targetLang = dirPill.modelData.id === "en" ? "ja" : (dirPill.modelData.id === "ja" ? "en" : "auto")
                                        if (inputField.text.trim().length > 0) {
                                            root.runTranslate()
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // Swap button
                    Rectangle {
                        Layout.preferredWidth: 28
                        Layout.preferredHeight: 26
                        radius: themeTokens.chipRadius
                        color: swapHover.containsMouse ? themeTokens.hover : themeTokens.surface
                        border.color: themeTokens.borderSubtle
                        border.width: 1

                        Text {
                            anchors.centerIn: parent
                            text: "⇄"
                            font.family: themeTokens.fontFamily
                            font.pixelSize: 13
                            color: themeTokens.fg
                        }

                        MouseArea {
                            id: swapHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.swapLanguages()
                        }
                    }

                    // Backend settings pill
                    Rectangle {
                        Layout.preferredWidth: backendLbl.implicitWidth + 18
                        Layout.preferredHeight: 26
                        radius: themeTokens.chipRadius
                        color: root.showSettings ? themeTokens.accentSoft : (gearHover.containsMouse ? themeTokens.hover : themeTokens.surface)
                        border.color: root.showSettings ? themeTokens.accent : themeTokens.borderSubtle
                        border.width: 1

                        Text {
                            id: backendLbl
                            anchors.centerIn: parent
                            text: "⚙ " + root.backendLabel(root.backend)
                            font.family: themeTokens.fontFamily
                            font.pixelSize: 11
                            color: root.showSettings ? themeTokens.accent : themeTokens.fgMuted
                        }

                        MouseArea {
                            id: gearHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.showSettings = !root.showSettings
                        }
                    }

                    // Close button
                    Rectangle {
                        Layout.preferredWidth: 26
                        Layout.preferredHeight: 26
                        radius: themeTokens.chipRadius
                        color: escHover.containsMouse ? themeTokens.hover : "transparent"

                        Text {
                            anchors.centerIn: parent
                            text: "×"
                            font.family: themeTokens.fontFamily
                            font.pixelSize: 16
                            color: themeTokens.fgMuted
                        }

                        MouseArea {
                            id: escHover
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.close()
                        }
                    }
                }

                // Inline settings drawer
                SettingsDrawer {
                    Layout.fillWidth: true
                    visible: root.showSettings
                    theme: themeTokens
                    activeBackend: root.backend
                    deeplApiKey: root.deeplApiKey
                    ollamaUrl: root.ollamaUrl
                    ollamaModel: root.ollamaModel
                    libretranslateUrl: root.libretranslateUrl
                    autoTranslate: root.autoTranslate
                    onSaveRequested: function(b, dk, ou, om, lu, at) {
                        root.saveSettings(b, dk, ou, om, lu, at)
                    }
                    onClosed: root.showSettings = false
                }

                // =============================================================
                // INPUT PANE
                // =============================================================
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 110
                    color: themeTokens.surface
                    border.color: inputField.activeFocus ? themeTokens.accent : themeTokens.borderSubtle
                    border.width: 1
                    radius: themeTokens.radius

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: themeTokens.space(10)
                        spacing: themeTokens.space(6)

                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true

                            TextArea {
                                id: inputField
                                placeholderText: "Type or paste English or Japanese…"
                                font.family: themeTokens.jpFontFamily
                                font.pixelSize: 16
                                color: themeTokens.fg
                                placeholderTextColor: themeTokens.fgMuted
                                selectionColor: themeTokens.accentSoft
                                selectedTextColor: themeTokens.fg
                                wrapMode: TextArea.Wrap
                                background: null
                                padding: 0

                                onTextChanged: {
                                    if (root.autoTranslate) {
                                        debounceTimer.restart()
                                    }
                                }

                                Keys.onPressed: function(event) {
                                    if (event.key === Qt.Key_Escape) {
                                        event.accepted = true
                                        root.close()
                                    } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                                               && (event.modifiers & Qt.ControlModifier)) {
                                        event.accepted = true
                                        root.runTranslate()
                                    }
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: themeTokens.space(8)

                            Text {
                                text: inputField.text.length > 0 ? (inputField.text.length + " chars") : ""
                                font.family: themeTokens.fontFamily
                                font.pixelSize: 10
                                color: themeTokens.fgMuted
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                Layout.preferredWidth: pasteLbl.implicitWidth + 14
                                Layout.preferredHeight: 22
                                radius: themeTokens.chipRadius
                                color: pasteHover.containsMouse ? themeTokens.hover : "transparent"
                                border.color: themeTokens.borderSubtle
                                border.width: 1

                                Text {
                                    id: pasteLbl
                                    anchors.centerIn: parent
                                    text: "Paste"
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 11
                                    color: themeTokens.fgMuted
                                }

                                MouseArea {
                                    id: pasteHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: clipboardReadProc.running = true
                                }
                            }

                            Rectangle {
                                visible: inputField.text.length > 0
                                Layout.preferredWidth: clearLbl.implicitWidth + 14
                                Layout.preferredHeight: 22
                                radius: themeTokens.chipRadius
                                color: clearHover.containsMouse ? themeTokens.hover : "transparent"
                                border.color: themeTokens.borderSubtle
                                border.width: 1

                                Text {
                                    id: clearLbl
                                    anchors.centerIn: parent
                                    text: "Clear"
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 11
                                    color: themeTokens.fgMuted
                                }

                                MouseArea {
                                    id: clearHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        inputField.text = ""
                                        root.runTranslate()
                                        inputField.forceActiveFocus()
                                    }
                                }
                            }

                            Rectangle {
                                Layout.preferredWidth: goLbl.implicitWidth + 18
                                Layout.preferredHeight: 22
                                radius: themeTokens.chipRadius
                                color: themeTokens.accent

                                Text {
                                    id: goLbl
                                    anchors.centerIn: parent
                                    text: root.busy ? "Translating…" : "Translate"
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 11
                                    font.bold: true
                                    color: themeTokens.accentFg
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.runTranslate()
                                }
                            }
                        }
                    }
                }

                // Error banner
                Rectangle {
                    Layout.fillWidth: true
                    visible: root.errorText.length > 0
                    color: themeTokens.errorBg
                    border.color: themeTokens.error
                    border.width: 1
                    radius: themeTokens.chipRadius
                    implicitHeight: errTxt.implicitHeight + 14

                    Text {
                        id: errTxt
                        anchors.fill: parent
                        anchors.margins: 7
                        text: root.errorText
                        font.family: themeTokens.fontFamily
                        font.pixelSize: 12
                        color: themeTokens.error
                        wrapMode: Text.WordWrap
                    }
                }

                // =============================================================
                // OUTPUT PANE WITH INLINE CLICKABLE KANJI
                // =============================================================
                Rectangle {
                    Layout.fillWidth: true
                    Layout.minimumHeight: 110
                    Layout.maximumHeight: 210
                    implicitHeight: Math.max(110, outCol.implicitHeight + themeTokens.space(20))
                    color: themeTokens.surface
                    border.color: themeTokens.borderSubtle
                    border.width: 1
                    radius: themeTokens.radius

                    ColumnLayout {
                        id: outCol
                        anchors.fill: parent
                        anchors.margins: themeTokens.space(10)
                        spacing: themeTokens.space(8)

                        // Output metadata bar
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: themeTokens.space(8)

                            Text {
                                text: root.translatedText.length > 0
                                    ? (root.detectedSource.toUpperCase() + " → " + root.detectedTarget.toUpperCase()
                                       + (root.elapsedMs > 0 ? (" · " + root.elapsedMs + "ms") : ""))
                                    : "TRANSLATION"
                                font.family: themeTokens.fontFamily
                                font.pixelSize: 10
                                font.bold: true
                                color: themeTokens.fgMuted
                            }

                            Text {
                                visible: root.kanjiList.length > 0
                                text: "· click any kanji to inspect"
                                font.family: themeTokens.fontFamily
                                font.pixelSize: 10
                                color: themeTokens.accent
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                visible: root.translatedText.length > 0
                                Layout.preferredWidth: copyLbl.implicitWidth + 16
                                Layout.preferredHeight: 22
                                radius: themeTokens.chipRadius
                                color: root.copiedFlash ? themeTokens.accentSoft : (copyHover.containsMouse ? themeTokens.hover : "transparent")
                                border.color: root.copiedFlash ? themeTokens.accent : themeTokens.borderSubtle
                                border.width: 1

                                Text {
                                    id: copyLbl
                                    anchors.centerIn: parent
                                    text: root.copiedFlash ? "Copied ✓" : "Copy"
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 11
                                    color: root.copiedFlash ? themeTokens.accent : themeTokens.fgMuted
                                }

                                MouseArea {
                                    id: copyHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.copyTranslation()
                                }
                            }
                        }

                        // Output body: when target is Japanese, render clickable kanji tokens inline!
                        Flickable {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            contentHeight: outContent.implicitHeight
                            clip: true

                            ColumnLayout {
                                id: outContent
                                width: parent.width
                                spacing: themeTokens.space(8)

                                // Empty placeholder
                                Text {
                                    visible: root.translatedText.length === 0 && !root.busy
                                    text: "Translation will appear here. Click any kanji character to view meanings & readings."
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 13
                                    color: themeTokens.fgMuted
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }

                                // English output (when JA -> EN)
                                Text {
                                    visible: root.translatedText.length > 0 && root.detectedTarget === "en"
                                    text: root.translatedText
                                    font.family: themeTokens.fontFamily
                                    font.pixelSize: 16
                                    color: themeTokens.fg
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }

                                // Interactive Japanese Flow (inline clickable kanji for EN -> JA output,
                                // OR source Japanese breakdown for JA -> EN)
                                Flow {
                                    id: tokenFlow
                                    visible: root.tokens.length > 0
                                    Layout.fillWidth: true
                                    spacing: 1

                                    Repeater {
                                        model: root.tokens

                                        Item {
                                            id: tokItem
                                            required property var modelData
                                            readonly property bool isKanji: Boolean(modelData.is_kanji)
                                            readonly property bool isSelected: isKanji && root.selectedKanji
                                                && root.selectedKanji.kanji === modelData.text

                                            width: tokItem.modelData.is_newline ? tokenFlow.width : (tokText.implicitWidth + (tokItem.isKanji ? 4 : 0))
                                            height: tokItem.modelData.is_newline ? 8 : (tokText.implicitHeight + 6)

                                            Rectangle {
                                                visible: tokItem.isKanji
                                                anchors.fill: parent
                                                radius: themeTokens.chipRadius
                                                color: tokItem.isSelected
                                                    ? themeTokens.accent
                                                    : (tokMouse.containsMouse ? themeTokens.accentSoft : "transparent")

                                                // Subtle accent underline indicating clickable kanji
                                                Rectangle {
                                                    visible: !tokItem.isSelected
                                                    anchors.left: parent.left
                                                    anchors.right: parent.right
                                                    anchors.bottom: parent.bottom
                                                    anchors.leftMargin: 2
                                                    anchors.rightMargin: 2
                                                    height: 2
                                                    color: Qt.alpha(themeTokens.accent, 0.55)
                                                }
                                            }

                                            Text {
                                                id: tokText
                                                anchors.centerIn: parent
                                                visible: !tokItem.modelData.is_newline
                                                text: tokItem.modelData.text || ""
                                                font.family: themeTokens.jpFontFamily
                                                font.pixelSize: root.detectedTarget === "ja" ? 20 : 15
                                                color: tokItem.isSelected
                                                    ? themeTokens.accentFg
                                                    : (root.detectedTarget === "ja" ? themeTokens.fg : themeTokens.fgMuted)
                                            }

                                            MouseArea {
                                                id: tokMouse
                                                anchors.fill: parent
                                                enabled: tokItem.isKanji
                                                hoverEnabled: tokItem.isKanji
                                                cursorShape: tokItem.isKanji ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onClicked: root.selectKanjiEntry(tokItem.modelData.entry)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // =============================================================
                // KANJI QUICK STRIP + INSPECTOR CARD
                // =============================================================
                Flow {
                    Layout.fillWidth: true
                    visible: root.kanjiList.length > 0
                    spacing: themeTokens.space(6)

                    Text {
                        text: "KANJI"
                        font.family: themeTokens.fontFamily
                        font.pixelSize: 10
                        font.bold: true
                        color: themeTokens.fgMuted
                        height: 28
                        verticalAlignment: Text.AlignVCenter
                    }

                    Repeater {
                        model: root.kanjiList

                        Rectangle {
                            id: kanjiChip
                            required property var modelData
                            readonly property bool active: root.selectedKanji
                                && root.selectedKanji.kanji === modelData.kanji

                            width: 30
                            height: 28
                            radius: themeTokens.chipRadius
                            color: kanjiChip.active ? themeTokens.accent : (chipMouse.containsMouse ? themeTokens.hover : themeTokens.card)
                            border.color: kanjiChip.active ? themeTokens.accent : themeTokens.borderSubtle
                            border.width: 1

                            Text {
                                anchors.centerIn: parent
                                text: kanjiChip.modelData.kanji
                                font.family: themeTokens.jpFontFamily
                                font.pixelSize: 15
                                color: kanjiChip.active ? themeTokens.accentFg : themeTokens.fg
                            }

                            MouseArea {
                                id: chipMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.selectKanjiEntry(kanjiChip.modelData)
                            }
                        }
                    }
                }

                KanjiCard {
                    Layout.fillWidth: true
                    theme: themeTokens
                    entry: root.selectedKanji
                    onClosed: root.selectedKanji = null
                }

                // =============================================================
                // FOOTER KEYBIND HINTS
                // =============================================================
                RowLayout {
                    Layout.fillWidth: true
                    spacing: themeTokens.space(12)

                    Text {
                        text: "Ctrl+Enter Translate  ·  Ctrl+Shift+S Swap  ·  Ctrl+Shift+C Copy  ·  Ctrl+, Settings  ·  Esc Close"
                        font.family: themeTokens.fontFamily
                        font.pixelSize: 10
                        color: themeTokens.fgMuted
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
