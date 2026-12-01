import QtQuick
import qs.Commons as Commons
import qs.Ui

// Omarchy 4 top-bar widget for OmaYaku.
// Left-click: toggle translator overlay.
// Right-click: summon overlay and immediately translate current selection / clipboard.
BarWidget {
    id: root

    moduleName: "io.github.krieger1356.omayaku"

    WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: "訳"

        onPressed: function(mouseButton) {
            if (!root.bar) return

            if (mouseButton === Qt.RightButton) {
                root.bar.run("omarchy-shell shell summon io.github.krieger1356.omayaku '{\"mode\":\"selection\"}'")
                return
            }

            root.bar.run("omarchy-shell shell toggle io.github.krieger1356.omayaku")
        }
    }
}
