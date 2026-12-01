import QtQuick
import qs.Commons as Commons
import qs.Ui

// Omarchy 4.5 / 4.6+ bar widget for OmaYaku (supports horizontal & vertical bars).
// Left-click: toggle translator overlay.
// Right-click: summon overlay and immediately translate current selection / clipboard.
BarWidget {
    id: root

    moduleName: "io.github.krieger1356.omayaku"

    readonly property var barApi: root.bar
    readonly property var styleBar: Commons.Style ? Commons.Style.bar : null
    readonly property real verticalSlotHeight: Math.max(
        styleBar && styleBar.iconSlot ? styleBar.iconSlot : 27,
        root.barSize
    )

    implicitWidth: root.vertical ? root.barSize : button.implicitWidth
    implicitHeight: root.vertical ? button.implicitHeight : root.barSize

    WidgetButton {
        id: button

        x: root.vertical
            ? 0
            : (root.fixedEdge === "start"
                ? 0
                : (root.fixedEdge === "end"
                    ? root.width - width
                    : (root.width - width) / 2))
        y: !root.vertical
            ? 0
            : (root.fixedEdge === "start"
                ? 0
                : (root.fixedEdge === "end"
                    ? root.height - height
                    : (root.height - height) / 2))
        width: root.vertical ? root.barSize : implicitWidth
        height: root.vertical ? implicitHeight : root.barSize

        bar: root.bar
        text: "訳"
        centerFigures: false
        horizontalMargin: root.vertical ? 0 : 8.5
        verticalPadding: root.vertical ? 4 : 6
        fixedWidth: root.vertical ? root.barSize : -1
        fixedHeight: root.vertical ? root.verticalSlotHeight : root.barSize
        tooltipText: "OmaYaku (EN ⇄ JA)"

        onPressed: function(mouseButton) {
            if (!root.barApi || typeof root.barApi.run !== "function") return

            if (mouseButton === Qt.RightButton) {
                root.barApi.run("omarchy-shell shell summon io.github.krieger1356.omayaku '{\"mode\":\"selection\"}'")
                return
            }

            root.barApi.run("omarchy-shell shell toggle io.github.krieger1356.omayaku")
        }
    }
}
