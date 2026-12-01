import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons as Commons
import qs.Ui

// Native Omarchy 4 (Quattro) Overlay plugin entry point for OmaYaku.
// Implements the shell lifecycle contract: open(payloadJson) and close().
Item {
    id: root

    // Host-injected properties from omarchy-shell
    property var shell: null
    property var manifest: null
    property string omarchyPath: ""

    property bool isOpen: false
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
        id: theme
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

    function runTranslate() {
        const text = inputField.text.trim()
        if (text.length === 0) {
            root.translatedText = ""
            root.japaneseText = ""
            root.tokens = []
            root.kanjiList = []
            root.selectedKanji = null
            root.errorText = ""
            return
        }

        if (translateProc.running) {
            translateProc.running = false
        }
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

    // -------------------------------------------------------------------------
    // Backend CLI Processes (Quickshell.Io.Process)
    // -------------------------------------------------------------------------
    Process {
        id: translateProc
        stdout: StdioCollector {
            onStreamFinished: {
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
    // Fullscreen Wayland Layer-Shell Overlay Surface
    // -------------------------------------------------------------------------
    PanelWindow {
        id: overlayWindow

        visible: root.isOpen
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore

        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }

        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.namespace: "omayaku-translator"
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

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
            height: Math.min(mainLayout.implicitHeight + theme.space(32), parent.height - 64)
            color: theme.bg
            radius: theme.radius
            borderSpec: Commons.Border
                ? Commons.Border.surfaceSpec("popups", "border", theme.border, 2)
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
                anchors.margins: theme.space(16)
                spacing: theme.space(12)

                // =============================================================
                // HEADER BAR
                // =============================================================
                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.space(10)

                    Rectangle {
                        width: 26
                        height: 26
                        radius: theme.chipRadius
                        color: theme.accent

                        Text {
                            anchors.centerIn: parent
                            text: "訳"
                            font.family: theme.jpFontFamily
                            font.pixelSize: 15
                            font.bold: true
                            color: theme.accentFg
                        }
                    }

                    Text {
                        text: "OMAYAKU"
                        font.family: theme.fontFamily
                        font.pixelSize: 14
                        font.bold: true
                        font.letterSpacing: 1.4
                        color: theme.fg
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
                                required property var modelData
                                readonly property bool active: root.sourceLang === modelData.id

                                width: dirLbl.implicitWidth + 16
                                height: 26
                                radius: theme.chipRadius
                                color: active ? theme.accentSoft : (dirMouse.containsMouse ? theme.hover : "transparent")
                                border.color: active ? theme.accent : theme.borderSubtle
                                border.width: 1

                                Text {
                                    id: dirLbl
                                    anchors.centerIn: parent
                                    text: modelData.label
                                    font.family: theme.fontFamily
                                    font.pixelSize: 11
                                    font.bold: active
                                    color: active ? theme.accent : theme.fgMuted
                                }

                                MouseArea {
                                    id: dirMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.sourceLang = modelData.id
                                        root.targetLang = modelData.id === "en" ? "ja" : (modelData.id === "ja" ? "en" : "auto")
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
                        width: 28
                        height: 26
                        radius: theme.chipRadius
                        color: swapHover.containsMouse ? theme.hover : theme.surface
                        border.color: theme.borderSubtle
                        border.width: 1

                        Text {
                            anchors.centerIn: parent
                            text: "⇄"
                            font.family: theme.fontFamily
                            font.pixelSize: 13
                            color: theme.fg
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
                        width: backendLbl.implicitWidth + 18
                        height: 26
                        radius: theme.chipRadius
                        color: root.showSettings ? theme.accentSoft : (gearHover.containsMouse ? theme.hover : theme.surface)
                        border.color: root.showSettings ? theme.accent : theme.borderSubtle
                        border.width: 1

                        Text {
                            id: backendLbl
                            anchors.centerIn: parent
                            text: "⚙ " + root.backendLabel(root.backend)
                            font.family: theme.fontFamily
                            font.pixelSize: 11
                            color: root.showSettings ? theme.accent : theme.fgMuted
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
                        width: 26
                        height: 26
                        radius: theme.chipRadius
                        color: escHover.containsMouse ? theme.hover : "transparent"

                        Text {
                            anchors.centerIn: parent
                            text: "×"
                            font.family: theme.fontFamily
                            font.pixelSize: 16
                            color: theme.fgMuted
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
                    theme: theme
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
                    color: theme.surface
                    border.color: inputField.activeFocus ? theme.accent : theme.borderSubtle
                    border.width: 1
                    radius: theme.radius

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: theme.space(10)
                        spacing: theme.space(6)

                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true

                            TextArea {
                                id: inputField
                                placeholderText: "Type or paste English or Japanese…"
                                font.family: theme.jpFontFamily
                                font.pixelSize: 16
                                color: theme.fg
                                placeholderTextColor: theme.fgMuted
                                selectionColor: theme.accentSoft
                                selectedTextColor: theme.fg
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
                            spacing: theme.space(8)

                            Text {
                                text: inputField.text.length > 0 ? (inputField.text.length + " chars") : ""
                                font.family: theme.fontFamily
                                font.pixelSize: 10
                                color: theme.fgMuted
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                width: pasteLbl.implicitWidth + 14
                                height: 22
                                radius: theme.chipRadius
                                color: pasteHover.containsMouse ? theme.hover : "transparent"
                                border.color: theme.borderSubtle
                                border.width: 1

                                Text {
                                    id: pasteLbl
                                    anchors.centerIn: parent
                                    text: "Paste"
                                    font.family: theme.fontFamily
                                    font.pixelSize: 11
                                    color: theme.fgMuted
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
                                width: clearLbl.implicitWidth + 14
                                height: 22
                                radius: theme.chipRadius
                                color: clearHover.containsMouse ? theme.hover : "transparent"
                                border.color: theme.borderSubtle
                                border.width: 1

                                Text {
                                    id: clearLbl
                                    anchors.centerIn: parent
                                    text: "Clear"
                                    font.family: theme.fontFamily
                                    font.pixelSize: 11
                                    color: theme.fgMuted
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
                                width: goLbl.implicitWidth + 18
                                height: 22
                                radius: theme.chipRadius
                                color: theme.accent

                                Text {
                                    id: goLbl
                                    anchors.centerIn: parent
                                    text: root.busy ? "Translating…" : "Translate"
                                    font.family: theme.fontFamily
                                    font.pixelSize: 11
                                    font.bold: true
                                    color: theme.accentFg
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
                    color: theme.errorBg
                    border.color: theme.error
                    border.width: 1
                    radius: theme.chipRadius
                    implicitHeight: errTxt.implicitHeight + 14

                    Text {
                        id: errTxt
                        anchors.fill: parent
                        anchors.margins: 7
                        text: root.errorText
                        font.family: theme.fontFamily
                        font.pixelSize: 12
                        color: theme.error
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
                    implicitHeight: Math.max(110, outCol.implicitHeight + theme.space(20))
                    color: theme.surface
                    border.color: theme.borderSubtle
                    border.width: 1
                    radius: theme.radius

                    ColumnLayout {
                        id: outCol
                        anchors.fill: parent
                        anchors.margins: theme.space(10)
                        spacing: theme.space(8)

                        // Output metadata bar
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: theme.space(8)

                            Text {
                                text: root.translatedText.length > 0
                                    ? (root.detectedSource.toUpperCase() + " → " + root.detectedTarget.toUpperCase()
                                       + (root.elapsedMs > 0 ? (" · " + root.elapsedMs + "ms") : ""))
                                    : "TRANSLATION"
                                font.family: theme.fontFamily
                                font.pixelSize: 10
                                font.bold: true
                                color: theme.fgMuted
                            }

                            Text {
                                visible: root.kanjiList.length > 0
                                text: "· click any kanji to inspect"
                                font.family: theme.fontFamily
                                font.pixelSize: 10
                                color: theme.accent
                            }

                            Item { Layout.fillWidth: true }

                            Rectangle {
                                visible: root.translatedText.length > 0
                                width: copyLbl.implicitWidth + 16
                                height: 22
                                radius: theme.chipRadius
                                color: root.copiedFlash ? theme.accentSoft : (copyHover.containsMouse ? theme.hover : "transparent")
                                border.color: root.copiedFlash ? theme.accent : theme.borderSubtle
                                border.width: 1

                                Text {
                                    id: copyLbl
                                    anchors.centerIn: parent
                                    text: root.copiedFlash ? "Copied ✓" : "Copy"
                                    font.family: theme.fontFamily
                                    font.pixelSize: 11
                                    color: root.copiedFlash ? theme.accent : theme.fgMuted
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
                                spacing: theme.space(8)

                                // Empty placeholder
                                Text {
                                    visible: root.translatedText.length === 0 && !root.busy
                                    text: "Translation will appear here. Click any kanji character to view meanings & readings."
                                    font.family: theme.fontFamily
                                    font.pixelSize: 13
                                    color: theme.fgMuted
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }

                                // English output (when JA -> EN)
                                Text {
                                    visible: root.translatedText.length > 0 && root.detectedTarget === "en"
                                    text: root.translatedText
                                    font.family: theme.fontFamily
                                    font.pixelSize: 16
                                    color: theme.fg
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }

                                // Interactive Japanese Flow (inline clickable kanji for EN -> JA output,
                                // OR source Japanese breakdown for JA -> EN)
                                Flow {
                                    visible: root.tokens.length > 0
                                    Layout.fillWidth: true
                                    spacing: 1

                                    Repeater {
                                        model: root.tokens

                                        Item {
                                            required property var modelData
                                            readonly property bool isKanji: Boolean(modelData.is_kanji)
                                            readonly property bool isSelected: isKanji && root.selectedKanji
                                                && root.selectedKanji.kanji === modelData.text

                                            width: modelData.is_newline ? parent.width : (tokText.implicitWidth + (isKanji ? 4 : 0))
                                            height: modelData.is_newline ? 8 : (tokText.implicitHeight + 6)

                                            Rectangle {
                                                visible: isKanji
                                                anchors.fill: parent
                                                radius: theme.chipRadius
                                                color: isSelected
                                                    ? theme.accent
                                                    : (tokMouse.containsMouse ? theme.accentSoft : "transparent")

                                                // Subtle accent underline indicating clickable kanji
                                                Rectangle {
                                                    visible: !isSelected
                                                    anchors.left: parent.left
                                                    anchors.right: parent.right
                                                    anchors.bottom: parent.bottom
                                                    anchors.leftMargin: 2
                                                    anchors.rightMargin: 2
                                                    height: 2
                                                    color: Qt.alpha(theme.accent, 0.55)
                                                }
                                            }

                                            Text {
                                                id: tokText
                                                anchors.centerIn: parent
                                                visible: !modelData.is_newline
                                                text: modelData.text || ""
                                                font.family: theme.jpFontFamily
                                                font.pixelSize: root.detectedTarget === "ja" ? 20 : 15
                                                color: isSelected
                                                    ? theme.accentFg
                                                    : (root.detectedTarget === "ja" ? theme.fg : theme.fgMuted)
                                            }

                                            MouseArea {
                                                id: tokMouse
                                                anchors.fill: parent
                                                enabled: isKanji
                                                hoverEnabled: isKanji
                                                cursorShape: isKanji ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onClicked: root.selectKanjiEntry(modelData.entry)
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
                    spacing: theme.space(6)

                    Text {
                        text: "KANJI"
                        font.family: theme.fontFamily
                        font.pixelSize: 10
                        font.bold: true
                        color: theme.fgMuted
                        height: 28
                        verticalAlignment: Text.AlignVCenter
                    }

                    Repeater {
                        model: root.kanjiList

                        Rectangle {
                            required property var modelData
                            readonly property bool active: root.selectedKanji
                                && root.selectedKanji.kanji === modelData.kanji

                            width: 30
                            height: 28
                            radius: theme.chipRadius
                            color: active ? theme.accent : (chipMouse.containsMouse ? theme.hover : theme.card)
                            border.color: active ? theme.accent : theme.borderSubtle
                            border.width: 1

                            Text {
                                anchors.centerIn: parent
                                text: modelData.kanji
                                font.family: theme.jpFontFamily
                                font.pixelSize: 15
                                color: active ? theme.accentFg : theme.fg
                            }

                            MouseArea {
                                id: chipMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.selectKanjiEntry(modelData)
                            }
                        }
                    }
                }

                KanjiCard {
                    Layout.fillWidth: true
                    theme: theme
                    entry: root.selectedKanji
                    onClosed: root.selectedKanji = null
                }

                // =============================================================
                // FOOTER KEYBIND HINTS
                // =============================================================
                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme.space(12)

                    Text {
                        text: "Ctrl+Enter Translate  ·  Ctrl+Shift+S Swap  ·  Ctrl+Shift+C Copy  ·  Ctrl+, Settings  ·  Esc Close"
                        font.family: theme.fontFamily
                        font.pixelSize: 10
                        color: theme.fgMuted
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
