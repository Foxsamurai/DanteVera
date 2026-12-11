// DanteVera login screen for SDDM · Lab Instrument: a tall control panel on the left.
// Works with the Qt 5 and Qt 6 greeters (only plain QtQuick is used).
import QtQuick 2.15

Rectangle {
    id: root
    width: 1920
    height: 1080
    color: "#111315"

    readonly property color accent: config.accent || "#E0301E"
    readonly property color accentHi: config.accentHi || "#FF6A55"
    readonly property color amber: "#F2A900"
    readonly property color ink: "#E8E8E3"
    readonly property color soft: "#B4B8BC"
    readonly property color muted: "#9AA0A8"
    readonly property color g1: "#181A1D"
    readonly property color g2: "#202327"
    readonly property color g3: "#2A2E33"
    readonly property color line: "#34393F"
    readonly property string sans: "IBM Plex Sans"
    readonly property string cond: "IBM Plex Sans Condensed"
    readonly property string mono: "IBM Plex Mono"
    property int userIndex: userModel.lastIndex >= 0 ? userModel.lastIndex : 0
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property string userName: ""
    property string userReal: ""
    property string sessionName: ""
    property bool busy: false

    // Read the current user's name from the model through a hidden list.
    ListView {
        id: users
        model: userModel
        width: 1; height: 1
        opacity: 0
        currentIndex: root.userIndex
        delegate: Item {
            property string uname: model.name
            property string ureal: model.realName || ""
        }
        onCurrentItemChanged: if (currentItem) { root.userName = currentItem.uname; root.userReal = currentItem.ureal }
        Component.onCompleted: if (currentItem) { root.userName = currentItem.uname; root.userReal = currentItem.ureal }
    }
    ListView {
        id: sessions
        model: sessionModel
        width: 1; height: 1
        opacity: 0
        currentIndex: root.sessionIndex
        delegate: Item { property string sname: model.name }
        onCurrentItemChanged: if (currentItem) root.sessionName = currentItem.sname
        Component.onCompleted: if (currentItem) root.sessionName = currentItem.sname
    }

    Image {
        id: wallpaper
        anchors.fill: parent
        source: config.background || ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
    }

    // ---------------------------------------------------------------- side panel
    Rectangle {
        id: panel
        width: 440
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        x: 0
        color: root.g1
        // Slides in from the left edge and settles (a tiny overshoot, like a drawer clicking shut).
        NumberAnimation on x { from: -440; to: 0; duration: 340; easing.type: Easing.OutBack; easing.overshoot: 0.6 }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: root.line }

        // screws
        Repeater {
            model: [[14, 14], [412, 14], [14, -23], [412, -23]]
            delegate: Rectangle {
                x: modelData[0]
                y: modelData[1] < 0 ? panel.height + modelData[1] : modelData[1]
                width: 9; height: 9; radius: 4.5
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#6A7078" }
                    GradientStop { position: 1.0; color: "#2A2E33" }
                }
                Rectangle { anchors.centerIn: parent; width: 7; height: 1; color: "#111111"; rotation: 35 }
            }
        }

        Column {
            id: top
            x: 48; y: 56
            width: panel.width - 96
            spacing: 0
            Row {
                spacing: 12
                Image { source: "lens-mark.svg"; width: 30; height: 30; sourceSize.width: 60; sourceSize.height: 60 }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "DANTEVERA"; color: root.ink
                    font.family: root.cond; font.pixelSize: 18; font.weight: Font.Bold; font.letterSpacing: 4.3
                }
            }
            Item { width: 1; height: 22 }
            Ticks { width: top.width }
            Item { width: 1; height: 56 }
            Text {
                id: clock
                color: root.ink
                font.family: root.mono; font.pixelSize: 88; font.weight: Font.Medium
                text: Qt.formatTime(new Date(), "HH:mm")
            }
            Item { width: 1; height: 12 }
            Text {
                id: date
                color: root.muted
                font.family: root.cond; font.pixelSize: 12; font.weight: Font.DemiBold; font.letterSpacing: 1.7
                text: Qt.formatDate(new Date(), "dddd · d MMMM").toUpperCase()
            }
            Timer {
                interval: 1000; running: true; repeat: true
                onTriggered: { clock.text = Qt.formatTime(new Date(), "HH:mm"); date.text = Qt.formatDate(new Date(), "dddd · d MMMM").toUpperCase() }
            }
        }

        Column {
            id: form
            x: 48
            opacity: 0
            NumberAnimation on opacity { from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic }
            width: panel.width - 96
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 40
            spacing: 0

            Label { text: "OPERATOR" }
            Item { width: 1; height: 10 }
            Rectangle {
                width: form.width; height: 66
                color: root.g2
                border.width: 1; border.color: root.line
                Rectangle {
                    x: 14; anchors.verticalCenter: parent.verticalCenter
                    width: 40; height: 40; color: root.g3; border.width: 1; border.color: "#4A5058"
                    Text {
                        anchors.centerIn: parent
                        text: (root.userReal !== "" ? root.userReal : root.userName).charAt(0).toUpperCase()
                        color: root.ink; font.family: root.cond; font.pixelSize: 18; font.weight: Font.Bold
                    }
                }
                Column {
                    x: 68; anchors.verticalCenter: parent.verticalCenter
                    Text { text: root.userReal !== "" ? root.userReal : root.userName; color: root.ink; font.family: root.sans; font.pixelSize: 16; font.weight: Font.DemiBold }
                    Text { text: root.userName + "@" + sddm.hostName; color: root.muted; font.family: root.mono; font.pixelSize: 12 }
                }
                Label {
                    visible: userModel.count > 1
                    anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                    text: "SWITCH"
                    color: switchArea.containsMouse ? root.ink : root.muted
                    MouseArea {
                        id: switchArea
                        anchors.fill: parent; anchors.margins: -10
                        hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { root.userIndex = (root.userIndex + 1) % userModel.count; password.text = ""; password.forceActiveFocus() }
                    }
                }
            }

            Item { width: 1; height: 22 }
            Label { text: "PASSWORD" }
            Item { width: 1; height: 10 }

            Row {
                id: pwRow
                spacing: 10
                transform: Translate { id: shake; x: 0 }
                SequentialAnimation {
                    id: shakeAnim
                    NumberAnimation { target: shake; property: "x"; to: -12; duration: 50 }
                    NumberAnimation { target: shake; property: "x"; to: 12; duration: 70 }
                    NumberAnimation { target: shake; property: "x"; to: -6; duration: 60 }
                    NumberAnimation { target: shake; property: "x"; to: 0; duration: 50 }
                }
                Rectangle {
                    width: form.width - 66; height: 48
                    color: "#0B0D0C"
                    border.width: 1
                    border.color: password.activeFocus ? "#6A7078" : "#2B302C"
                    TextInput {
                        id: password
                        anchors.fill: parent
                        anchors.leftMargin: 14; anchors.rightMargin: 14
                        verticalAlignment: TextInput.AlignVCenter
                        echoMode: TextInput.Password
                        passwordCharacter: "●"
                        color: "#D9E6D3"
                        font.family: root.mono; font.pixelSize: 18; font.letterSpacing: 3
                        selectionColor: root.accent
                        clip: true; focus: true
                        enabled: !root.busy
                        Keys.onReturnPressed: root.login()
                        Keys.onEnterPressed: root.login()
                    }
                }
                Key {
                    width: 56; height: 48
                    red: true
                    label: "→"
                    labelSize: 20
                    onClicked: root.login()
                }
            }

            Item { width: 1; height: 12 }
            Item {
                width: form.width; height: 16
                Row {
                    spacing: 8
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 8; height: 8; radius: 4
                        color: message.isError ? root.accent : (keyboard && keyboard.capsLock ? root.amber : "#3A3F46")
                    }
                    Text {
                        id: message
                        property bool isError: false
                        property string custom: ""
                        text: custom !== "" ? custom : (keyboard && keyboard.capsLock ? "CAPS LOCK ON" : "CAPS LOCK OFF")
                        color: isError ? root.accentHi : root.muted
                        font.family: root.cond; font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 1.5
                    }
                }
                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    Label { text: "SESSION"; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        text: root.sessionName + (sessionModel.rowCount() > 1 ? " ▾" : "")
                        color: sessionArea.containsMouse ? root.ink : root.soft
                        font.family: root.mono; font.pixelSize: 12
                        MouseArea {
                            id: sessionArea
                            anchors.fill: parent; anchors.margins: -8
                            hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: root.sessionIndex = (root.sessionIndex + 1) % Math.max(1, sessionModel.rowCount())
                        }
                    }
                }
            }

            Item { width: 1; height: 34 }
            Ticks { width: form.width }
            Item { width: 1; height: 18 }
            Row {
                spacing: 10
                Repeater {
                    model: [
                        { label: "SLEEP", action: "suspend", show: sddm.canSuspend },
                        { label: "RESTART", action: "reboot", show: sddm.canReboot },
                        { label: "OFF", action: "poweroff", show: sddm.canPowerOff }
                    ]
                    delegate: Key {
                        visible: modelData.show
                        width: (form.width - 20) / 3; height: 40
                        label: modelData.label
                        onClicked: {
                            if (modelData.action === "suspend") sddm.suspend()
                            else if (modelData.action === "reboot") sddm.reboot()
                            else sddm.powerOff()
                        }
                    }
                }
            }
        }
    }

    Column {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 40
        spacing: 4
        Label { anchors.right: parent.right; text: "HOST" }
        Text { anchors.right: parent.right; text: sddm.hostName; color: root.ink; font.family: root.mono; font.pixelSize: 13 }
    }

    function login() {
        if (root.busy) return
        root.busy = true
        message.isError = false
        message.custom = "SIGNING IN"
        sddm.login(root.userName, password.text, root.sessionIndex)
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            password.text = ""
            message.isError = true
            message.custom = "WRONG PASSWORD"
            shakeAnim.start()
            password.forceActiveFocus()
        }
        function onLoginSucceeded() {
            message.custom = "WELCOME BACK"
        }
    }

    Component.onCompleted: password.forceActiveFocus()
}
