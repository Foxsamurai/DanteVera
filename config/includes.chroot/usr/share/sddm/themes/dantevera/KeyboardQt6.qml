// On-screen keyboard for Qt 6 greeters. Loaded only if the virtual keyboard is installed.
// It stays hidden until you press the keyboard button (root.showKeyboard).
import QtQuick
import QtQuick.VirtualKeyboard

InputPanel {
    property bool wanted: false
    visible: wanted
    width: parent ? parent.width : 800
}
