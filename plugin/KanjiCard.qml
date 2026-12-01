pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// Inline Kanji Inspector Card shown when a user clicks any kanji in a translation.
Rectangle {
    id: card

    required property var theme
    property var entry: null

    signal closed()

    visible: entry !== null
    color: theme.card
    border.color: theme.border
    border.width: 1
    radius: theme.radius
    implicitHeight: contentRow.implicitHeight + theme.space(24)

    RowLayout {
        id: contentRow
        anchors.fill: parent
        anchors.margins: card.theme.space(12)
        spacing: card.theme.space(14)

        // Large Kanji glyph box
        Rectangle {
            Layout.preferredWidth: 74
            Layout.preferredHeight: 74
            Layout.alignment: Qt.AlignTop
            color: card.theme.surface
            border.color: card.theme.accent
            border.width: 1
            radius: card.theme.chipRadius

            Text {
                anchors.centerIn: parent
                text: card.entry ? card.entry.kanji : ""
                font.family: card.theme.jpFontFamily
                font.pixelSize: 42
                color: card.theme.fg
            }
        }

        // Meanings, readings & metadata
        ColumnLayout {
            Layout.fillWidth: true
            spacing: card.theme.space(7)

            RowLayout {
                Layout.fillWidth: true
                spacing: card.theme.space(8)

                Text {
                    Layout.fillWidth: true
                    text: card.entry ? card.entry.meanings.join(", ") : ""
                    font.family: card.theme.fontFamily
                    font.pixelSize: 14
                    font.bold: true
                    color: card.theme.fg
                    wrapMode: Text.WordWrap
                }

                Rectangle {
                    Layout.alignment: Qt.AlignTop
                    Layout.preferredWidth: 24
                    Layout.preferredHeight: 24
                    radius: card.theme.chipRadius
                    color: closeHover.containsMouse ? card.theme.hover : "transparent"

                    Text {
                        anchors.centerIn: parent
                        text: "×"
                        font.family: card.theme.fontFamily
                        font.pixelSize: 15
                        color: card.theme.fgMuted
                    }

                    MouseArea {
                        id: closeHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: card.closed()
                    }
                }
            }

            // On'yomi readings (katakana)
            Flow {
                Layout.fillWidth: true
                spacing: card.theme.space(6)
                visible: card.entry && card.entry.onyomi && card.entry.onyomi.length > 0

                Text {
                    text: "ON"
                    font.family: card.theme.fontFamily
                    font.pixelSize: 10
                    font.bold: true
                    color: card.theme.fgMuted
                    height: 22
                    verticalAlignment: Text.AlignVCenter
                }

                Repeater {
                    model: card.entry && card.entry.onyomi ? card.entry.onyomi : []

                    Rectangle {
                        id: onChip
                        required property string modelData
                        width: onLabel.implicitWidth + 12
                        height: 22
                        radius: card.theme.chipRadius
                        color: card.theme.onyomiBg
                        border.color: Qt.alpha(card.theme.onyomi, 0.45)
                        border.width: 1

                        Text {
                            id: onLabel
                            anchors.centerIn: parent
                            text: onChip.modelData
                            font.family: card.theme.jpFontFamily
                            font.pixelSize: 12
                            color: card.theme.onyomi
                        }
                    }
                }
            }

            // Kun'yomi readings (hiragana)
            Flow {
                Layout.fillWidth: true
                spacing: card.theme.space(6)
                visible: card.entry && card.entry.kunyomi && card.entry.kunyomi.length > 0

                Text {
                    text: "KUN"
                    font.family: card.theme.fontFamily
                    font.pixelSize: 10
                    font.bold: true
                    color: card.theme.fgMuted
                    height: 22
                    verticalAlignment: Text.AlignVCenter
                }

                Repeater {
                    model: card.entry && card.entry.kunyomi ? card.entry.kunyomi : []

                    Rectangle {
                        id: kunChip
                        required property string modelData
                        width: kunLabel.implicitWidth + 12
                        height: 22
                        radius: card.theme.chipRadius
                        color: card.theme.kunyomiBg
                        border.color: Qt.alpha(card.theme.kunyomi, 0.45)
                        border.width: 1

                        Text {
                            id: kunLabel
                            anchors.centerIn: parent
                            text: kunChip.modelData
                            font.family: card.theme.jpFontFamily
                            font.pixelSize: 12
                            color: card.theme.kunyomi
                        }
                    }
                }
            }

            // Metadata row (JLPT, Grade, Strokes, Freq)
            Flow {
                Layout.fillWidth: true
                spacing: card.theme.space(8)

                Rectangle {
                    visible: card.entry && card.entry.jlpt_label && card.entry.jlpt_label.length > 0
                    width: jlptText.implicitWidth + 10
                    height: 20
                    radius: card.theme.chipRadius
                    color: card.theme.jlptBg

                    Text {
                        id: jlptText
                        anchors.centerIn: parent
                        text: card.entry ? ("JLPT " + card.entry.jlpt_label) : ""
                        font.family: card.theme.fontFamily
                        font.pixelSize: 10
                        font.bold: true
                        color: card.theme.jlpt
                    }
                }

                Text {
                    visible: card.entry && card.entry.grade_label && card.entry.grade_label.length > 0
                    text: card.entry ? card.entry.grade_label : ""
                    font.family: card.theme.fontFamily
                    font.pixelSize: 11
                    color: card.theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    visible: card.entry && card.entry.strokes
                    text: card.entry ? (card.entry.strokes + " strokes") : ""
                    font.family: card.theme.fontFamily
                    font.pixelSize: 11
                    color: card.theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    visible: card.entry && card.entry.freq
                    text: card.entry ? ("Freq #" + card.entry.freq) : ""
                    font.family: card.theme.fontFamily
                    font.pixelSize: 11
                    color: card.theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }
}
