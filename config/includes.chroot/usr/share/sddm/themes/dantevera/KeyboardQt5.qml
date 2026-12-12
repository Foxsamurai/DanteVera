// On-screen keyboard for Qt 5 greeters. Loaded only if the virtual keyboard is installed.
// It stays hidden until you press the keyboard button (root.showKeyboard).
import QtQuick 2.15
import QtQuick.VirtualKeyboard 2.15

InputPanel {
    property bool wanted: false
    visible: wanted
    width: parent ? parent.width : 800
}
