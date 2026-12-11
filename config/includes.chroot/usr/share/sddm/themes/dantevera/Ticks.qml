import QtQuick 2.15
// A ruler of tick marks
Row {
    height: 6
    spacing: 7
    clip: true
    Repeater {
        model: 80
        delegate: Rectangle { width: 1; height: 6; color: "#34393F" }
    }
}
