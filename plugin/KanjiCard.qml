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
        anchors.margins: theme.space(12)
        spacing: theme.space(14)

        // Large Kanji glyph box
        Rectangle {
            Layout.preferredWidth: 74
            Layout.preferredHeight: 74
            Layout.alignment: Qt.AlignTop
            color: theme.surface
            border.color: theme.accent
            border.width: 1
            radius: theme.chipRadius

            Text {
                anchors.centerIn: parent
                text: card.entry ? card.entry.kanji : ""
                font.family: theme.jpFontFamily
                font.pixelSize: 42
                color: theme.fg
            }
        }

        // Meanings, readings & metadata
        ColumnLayout {
            Layout.fillWidth: true
            spacing: theme.space(7)

            RowLayout {
                Layout.fillWidth: true
                spacing: theme.space(8)

                Text {
                    Layout.fillWidth: true
                    text: card.entry ? card.entry.meanings.join(", ") : ""
                    font.family: theme.fontFamily
                    font.pixelSize: 14
                    font.bold: true
                    color: theme.fg
                    wrapMode: Text.WordWrap
                }

                Rectangle {
                    Layout.alignment: Qt.AlignTop
                    width: 24
                    height: 24
                    radius: theme.chipRadius
                    color: closeHover.containsMouse ? theme.hover : "transparent"

                    Text {
                        anchors.centerIn: parent
                        text: "×"
                        font.family: theme.fontFamily
                        font.pixelSize: 15
                        color: theme.fgMuted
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
                spacing: theme.space(6)
                visible: card.entry && card.entry.onyomi && card.entry.onyomi.length > 0

                Text {
                    text: "ON"
                    font.family: theme.fontFamily
                    font.pixelSize: 10
                    font.bold: true
                    color: theme.fgMuted
                    height: 22
                    verticalAlignment: Text.AlignVCenter
                }

                Repeater {
                    model: card.entry && card.entry.onyomi ? card.entry.onyomi : []

                    Rectangle {
                        required property string modelData
                        width: onLabel.implicitWidth + 12
                        height: 22
                        radius: theme.chipRadius
                        color: theme.onyomiBg
                        border.color: Qt.alpha(theme.onyomi, 0.45)
                        border.width: 1

                        Text {
                            id: onLabel
                            anchors.centerIn: parent
                            text: modelData
                            font.family: theme.jpFontFamily
                            font.pixelSize: 12
                            color: theme.onyomi
                        }
                    }
                }
            }

            // Kun'yomi readings (hiragana)
            Flow {
                Layout.fillWidth: true
                spacing: theme.space(6)
                visible: card.entry && card.entry.kunyomi && card.entry.kunyomi.length > 0

                Text {
                    text: "KUN"
                    font.family: theme.fontFamily
                    font.pixelSize: 10
                    font.bold: true
                    color: theme.fgMuted
                    height: 22
                    verticalAlignment: Text.AlignVCenter
                }

                Repeater {
                    model: card.entry && card.entry.kunyomi ? card.entry.kunyomi : []

                    Rectangle {
                        required property string modelData
                        width: kunLabel.implicitWidth + 12
                        height: 22
                        radius: theme.chipRadius
                        color: theme.kunyomiBg
                        border.color: Qt.alpha(theme.kunyomi, 0.45)
                        border.width: 1

                        Text {
                            id: kunLabel
                            anchors.centerIn: parent
                            text: modelData
                            font.family: theme.jpFontFamily
                            font.pixelSize: 12
                            color: theme.kunyomi
                        }
                    }
                }
            }

            // Metadata row (JLPT, Grade, Strokes, Freq)
            Flow {
                Layout.fillWidth: true
                spacing: theme.space(8)

                Rectangle {
                    visible: card.entry && card.entry.jlpt_label && card.entry.jlpt_label.length > 0
                    width: jlptText.implicitWidth + 10
                    height: 20
                    radius: theme.chipRadius
                    color: theme.jlptBg

                    Text {
                        id: jlptText
                        anchors.centerIn: parent
                        text: card.entry ? ("JLPT " + card.entry.jlpt_label) : ""
                        font.family: theme.fontFamily
                        font.pixelSize: 10
                        font.bold: true
                        color: theme.jlpt
                    }
                }

                Text {
                    visible: card.entry && card.entry.grade_label && card.entry.grade_label.length > 0
                    text: card.entry ? card.entry.grade_label : ""
                    font.family: theme.fontFamily
                    font.pixelSize: 11
                    color: theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    visible: card.entry && card.entry.strokes
                    text: card.entry ? (card.entry.strokes + " strokes") : ""
                    font.family: theme.fontFamily
                    font.pixelSize: 11
                    color: theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    visible: card.entry && card.entry.freq
                    text: card.entry ? ("Freq #" + card.entry.freq) : ""
                    font.family: theme.fontFamily
                    font.pixelSize: 11
                    color: theme.fgMuted
                    height: 20
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }
}
