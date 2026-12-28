/* DanteVera installer slideshow. */
import QtQuick 2.0;
import calamares.slideshow 1.0;

Presentation
{
    id: presentation

    // Behind the slides, which leave a margin: it was white
    Rectangle { anchors.fill: parent; color: "#0E0F12"; z: -1 }

    Timer {
        interval: 6000
        running: presentation.activatedInCalamares
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    Slide {
        Rectangle { anchors.fill: parent; color: "#0E0F12" }
        Image {
            id: logo
            source: "welcome.png"
            width: 600; fillMode: Image.PreserveAspectFit
            anchors.centerIn: parent
        }
        Text {
            anchors.top: logo.bottom; anchors.horizontalCenter: parent.horizontalCenter
            color: "#F4F5F7"; font.pixelSize: 18
            text: "Installing DanteVera. Your lab is almost ready."
        }
    }

    Slide {
        Rectangle { anchors.fill: parent; color: "#0E0F12" }
        Text {
            anchors.centerIn: parent; width: parent.width * 0.8
            wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
            color: "#F4F5F7"; font.pixelSize: 18
            text: "Built in: ESP32 tools, OpenSCAD, PrusaSlicer, and the glove bridge.\nRun \"DanteVera Lab Setup\" from the menu after install."
        }
    }

    function onActivate() { presentation.currentSlide = 0; }
    function onLeave() { }
}
