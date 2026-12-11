import QtQuick 2.15
// A physical key: the only glossy element on the panel
Rectangle {
    id: key
    property string label: ""
    property bool red: false
    property int labelSize: 11
    signal clicked()
    radius: 3
    border.width: 1
    border.color: red ? "#FF7A66" : "#454B53"
    gradient: Gradient {
        GradientStop { position: 0.0; color: key.red ? "#F0513C" : "#3A3F46" }
        GradientStop { position: 0.5; color: key.red ? "#E0301E" : "#2A2E33" }
        GradientStop { position: 1.0; color: key.red ? "#B8200F" : "#24272B" }
    }
    Rectangle { x: 1; y: 1; width: parent.width - 2; height: 1; color: key.red ? "#59FFFFFF" : "#24FFFFFF" }
    Rectangle { x: 0; y: parent.height; width: parent.width; height: 2; color: "#0B0C0D"; visible: !area.pressed }
    transform: Translate {
        y: area.pressed ? 2 : 0
        Behavior on y { NumberAnimation { duration: area.pressed ? 40 : 160; easing.type: Easing.OutBack; easing.overshoot: 2 } }
    }
    Text {
        anchors.centerIn: parent
        text: key.label
        color: key.red ? "#FFFFFF" : "#E8E8E3"
        font.family: "IBM Plex Sans Condensed"
        font.pixelSize: key.labelSize
        font.weight: Font.DemiBold
        font.letterSpacing: 1.3
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: key.clicked()
    }
}
