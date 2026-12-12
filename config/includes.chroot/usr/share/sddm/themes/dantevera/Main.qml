// DanteVera login screen for SDDM: like a Windows sign-in, in the Lab Instrument style.
// Clock at the top, your tile in the middle, other people bottom left, power bottom right.
// Everything scales with the screen, so it's readable on high-resolution laptops too.
// Works with the Qt 5 and Qt 6 greeters (only plain QtQuick is used).
import QtQuick 2.15

Rectangle {
    id: root
    width: 1920
    height: 1080
    color: "#111315"

    // 1 on a 1080p screen, about 2 on a Surface (3000 × 2000)
    readonly property real u: Math.max(1, Math.min(width / 1600, height / 1000))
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
    property bool showKeyboard: false
    readonly property string shownName: userReal !== "" ? userReal : userName

    // Read the chosen user's and session's names from the models through hidden lists.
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
        anchors.fill: parent
        source: config.background || ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
    }
    Rectangle { anchors.fill: parent; color: "#111315"; opacity: 0.62 }

    // ---------------------------------------------------------------- clock
    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 70 * root.u
        spacing: 6 * root.u
        opacity: 0
        NumberAnimation on opacity { from: 0; to: 1; duration: 320; easing.type: Easing.OutCubic }
        Text {
            id: clock
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.ink
            font.family: root.sans; font.pixelSize: 96 * root.u; font.weight: Font.Light
            text: root.timeNow()
        }
        Text {
            id: date
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.soft
            font.family: root.sans; font.pixelSize: 19 * root.u
            text: Qt.formatDate(new Date(), "dddd, MMMM d")
        }
        Timer {
            interval: 1000; running: true; repeat: true
            onTriggered: { clock.text = root.timeNow(); date.text = Qt.formatDate(new Date(), "dddd, MMMM d") }
        }
    }

    // ---------------------------------------------------------------- you
    Column {
        id: form
        width: 340 * root.u
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: 40 * root.u
        spacing: 0
        transform: Translate { id: rise; y: 18 * root.u }
        NumberAnimation on opacity { from: 0; to: 1; duration: 300; easing.type: Easing.OutCubic }
        Component.onCompleted: riseAnim.start()
        NumberAnimation { id: riseAnim; target: rise; property: "y"; to: 0; duration: 360; easing.type: Easing.OutBack; easing.overshoot: 1.2 }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 120 * root.u; height: width
            color: root.g3; radius: 3
            border.width: 1; border.color: "#4A5058"
            Rectangle { x: 1; y: 1; width: parent.width - 2; height: 1; color: "#24FFFFFF" }
            Text {
                anchors.centerIn: parent
                text: root.shownName.charAt(0).toUpperCase()
                color: root.ink; font.family: root.cond; font.pixelSize: 50 * root.u; font.weight: Font.Bold
            }
        }
        Item { width: 1; height: 16 * root.u }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.shownName
            color: root.ink; font.family: root.sans; font.pixelSize: 24 * root.u; font.weight: Font.Medium
        }
        Item { width: 1; height: 24 * root.u }

        Row {
            id: pwRow
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8 * root.u
            transform: Translate { id: shake; x: 0 }
            SequentialAnimation {
                id: shakeAnim
                NumberAnimation { target: shake; property: "x"; to: -12; duration: 50 }
                NumberAnimation { target: shake; property: "x"; to: 12; duration: 70 }
                NumberAnimation { target: shake; property: "x"; to: -6; duration: 60 }
                NumberAnimation { target: shake; property: "x"; to: 0; duration: 50 }
            }
            Rectangle {
                width: form.width - 60 * root.u; height: 50 * root.u
                color: "#E60B0C0D"; radius: 2
                border.width: 1
                border.color: password.activeFocus ? root.accent : "#4A5058"
                Text {
                    anchors.fill: parent; anchors.leftMargin: 14 * root.u
                    verticalAlignment: Text.AlignVCenter
                    visible: password.text.length === 0
                    text: "Password"
                    color: root.muted; font.family: root.sans; font.pixelSize: 16 * root.u
                }
                TextInput {
                    id: password
                    anchors.fill: parent
                    anchors.leftMargin: 14 * root.u; anchors.rightMargin: 14 * root.u
                    verticalAlignment: TextInput.AlignVCenter
                    echoMode: TextInput.Password
                    passwordCharacter: "●"
                    color: root.ink
                    font.family: root.mono; font.pixelSize: 18 * root.u; font.letterSpacing: 3
                    selectionColor: root.accent
                    clip: true; focus: true
                    enabled: !root.busy
                    Keys.onReturnPressed: root.login()
                    Keys.onEnterPressed: root.login()
                }
            }
            Key {
                width: 52 * root.u; height: 50 * root.u
                red: true
                label: "→"
                labelSize: 20 * root.u
                onClicked: root.login()
            }
        }
        Item { width: 1; height: 14 * root.u }
        Text {
            id: message
            anchors.horizontalCenter: parent.horizontalCenter
            property bool isError: false
            property string custom: ""
            text: custom !== "" ? custom : (keyboard && keyboard.capsLock ? "Caps Lock is on" : " ")
            color: isError ? root.accentHi : (keyboard && keyboard.capsLock ? root.amber : root.muted)
            font.family: root.sans; font.pixelSize: 14 * root.u
        }
    }

    // ---------------------------------------------------------------- other people (bottom left)
    Column {
        visible: userModel.count > 1
        anchors.left: parent.left; anchors.bottom: parent.bottom
        anchors.margins: 36 * root.u
        spacing: 4 * root.u
        Repeater {
            model: userModel
            delegate: Rectangle {
                width: 260 * root.u; height: 54 * root.u
                color: index === root.userIndex ? "#CC2A2E33" : (pick.containsMouse ? "#99202327" : "transparent")
                border.width: index === root.userIndex ? 1 : 0; border.color: "#4A5058"; radius: 2
                Rectangle {
                    x: 10 * root.u; anchors.verticalCenter: parent.verticalCenter
                    width: 34 * root.u; height: width; color: root.g3; border.width: 1; border.color: "#4A5058"
                    Text { anchors.centerIn: parent; text: (model.realName || model.name).charAt(0).toUpperCase(); color: root.ink; font.family: root.cond; font.pixelSize: 16 * root.u; font.weight: Font.Bold }
                }
                Text {
                    x: 56 * root.u; anchors.verticalCenter: parent.verticalCenter
                    text: model.realName || model.name
                    color: root.ink; font.family: root.sans; font.pixelSize: 15 * root.u
                }
                MouseArea {
                    id: pick
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { root.userIndex = index; password.text = ""; message.custom = ""; message.isError = false; password.forceActiveFocus() }
                }
            }
        }
    }

    // ---------------------------------------------------------------- session and power (bottom right)
    Row {
        anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 36 * root.u
        spacing: 10 * root.u
        visible: !(osk.item && osk.item.visible)
        Key {
            visible: osk.status === Loader.Ready
            width: 54 * root.u; height: 42 * root.u
            label: "⌨"
            labelSize: 20 * root.u
            onClicked: { root.showKeyboard = !root.showKeyboard; password.forceActiveFocus() }
        }
        Text {
            visible: sessionModel.rowCount() > 1
            anchors.verticalCenter: parent.verticalCenter
            text: root.sessionName + "  ▾"
            color: sessionArea.containsMouse ? root.ink : root.soft
            font.family: root.sans; font.pixelSize: 14 * root.u
            MouseArea {
                id: sessionArea
                anchors.fill: parent; anchors.margins: -8
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: root.sessionIndex = (root.sessionIndex + 1) % Math.max(1, sessionModel.rowCount())
            }
        }
        Item { width: 10 * root.u; height: 1 }
        Repeater {
            model: [
                { label: "SLEEP", action: "suspend", show: sddm.canSuspend },
                { label: "RESTART", action: "reboot", show: sddm.canReboot },
                { label: "SHUT DOWN", action: "poweroff", show: sddm.canPowerOff }
            ]
            delegate: Key {
                visible: modelData.show
                width: 112 * root.u; height: 42 * root.u
                label: modelData.label
                labelSize: 12 * root.u
                onClicked: {
                    if (modelData.action === "suspend") sddm.suspend()
                    else if (modelData.action === "reboot") sddm.reboot()
                    else sddm.powerOff()
                }
            }
        }
    }

    // The clock in your region's style (12- or 24-hour), without AM/PM, like Windows' lock screen
    function timeNow() {
        return Qt.formatTime(new Date(), Qt.locale().timeFormat(Locale.ShortFormat)).replace(/\s*[AaPp]\.?[Mm]\.?$/, "")
    }

    // On-screen keyboard: only when you ask for it (the ⌨ key, bottom right). Tries the Qt 6 and
    // the Qt 5 versions; if neither is installed, the key simply isn't shown.
    Loader {
        id: osk
        width: Math.min(root.width, 1100 * root.u)
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.height - (item && item.visible ? item.height : 0)
        z: 10
        source: "KeyboardQt6.qml"
        onStatusChanged: if (status === Loader.Error && source.toString().indexOf("Qt6") >= 0) source = "KeyboardQt5.qml"
        onLoaded: item.wanted = Qt.binding(function () { return root.showKeyboard })
    }
    Key {
        visible: root.showKeyboard && osk.status === Loader.Ready
        z: 11
        anchors.right: parent.right; anchors.rightMargin: 24 * root.u
        y: osk.y - height - 12 * root.u
        width: 150 * root.u; height: 40 * root.u
        label: "HIDE KEYBOARD"
        labelSize: 12 * root.u
        onClicked: root.showKeyboard = false
    }

    function login() {
        if (root.busy) return
        root.busy = true
        message.isError = false
        message.custom = "Signing in…"
        sddm.login(root.userName, password.text, root.sessionIndex)
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            password.text = ""
            message.isError = true
            message.custom = "That password isn't right. Try again."
            shakeAnim.start()
            password.forceActiveFocus()
        }
        function onLoginSucceeded() {
            message.custom = "Welcome back"
        }
    }

    Component.onCompleted: password.forceActiveFocus()
}
