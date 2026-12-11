"""DanteVera 'Lab Instrument' icon set: 24px grid, 1.75 stroke, square caps, mitred joins,
chamfered (cut) corners instead of rounded ones."""


def ch(x1, y1, x2, y2, c=2):
    """A rectangle with chamfered corners."""
    return (f"M{x1 + c} {y1}H{x2 - c}L{x2} {y1 + c}V{y2 - c}L{x2 - c} {y2}H{x1 + c}"
            f"L{x1} {y2 - c}V{y1 + c}Z")


ICONS = {
    "terminal": ch(3, 5, 21, 19) + " M7 10l3 2-3 2 M12.5 15H17",
    "files": "M3 6h6l2 2h8l2 2v9H3z M3 11h18",
    "browser": "M12 4a8 8 0 1 0 0.01 0z M4 12h16 M12 4c3.2 3 3.2 13 0 16 M12 4c-3.2 3-3.2 13 0 16",
    "vera": "M12 5a7 7 0 1 0 0.01 0z M12 9a3 3 0 1 0 0.01 0z M12 2v2.5 M12 19.5V22 M2 12h2.5 M19.5 12H22",
    "glove": "M7 21v-7.5L4.5 11l1.5-1.5 2 1.8V5h2v6 M10 11V3.5h2V11 M12 11V4.5h2V11 M14 11V6.5h2v7.5L14.5 21z",
    "flash": ch(7, 7, 17, 17, 1.5) + " M9.5 4v3 M14.5 4v3 M9.5 17v3 M14.5 17v3 M4 9.5h3 M4 14.5h3 M17 9.5h3 M17 14.5h3 M12.8 9l-2.3 3h3l-2.3 3",
    "print": ch(3, 3, 21, 21) + " M3 8h18 M10 8h4v2.5l-2 2-2-2z M7 17.5h10",
    "games": "M7 8h10l3 2 1 6-1.5 2.5h-2L15 16H9l-2.5 2.5h-2L3 16l1-6z M7.5 11.5v3.5 M5.75 13.25h3.5 M15.5 12h.01 M17.5 14h.01",
    "settings": "M12 6a6 6 0 1 0 0.01 0z M12 12l3.5-3.5 M12 2v2 M2 12h2 M20 12h2 M4.9 4.9l1.4 1.4 M19.1 4.9l-1.4 1.4",
    "wifi": "M2.5 9.5a13.5 13.5 0 0 1 19 0 M5.5 12.8a9 9 0 0 1 13 0 M8.7 16a4.6 4.6 0 0 1 6.6 0 M12 19.5h.01",
    "bluetooth": "M7 7.5l10 9-5 4.5V3l5 4.5-10 9",
    "mic": ch(9, 3, 15, 14, 1.5) + " M9 7h6 M9 10h6 M5.5 11v.5a6.5 6.5 0 0 0 13 0V11 M12 18v3 M8.5 21h7",
    "night": "M19.5 14.5A8 8 0 1 1 9.5 4.5a6.2 6.2 0 0 0 10 10z",
    "awake": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 9a3 3 0 1 0 0.01 0z",
    "airplane": "M12 2.5l1.6 6.8 7.4 4v2.2l-7.6-2.2-.9 4.9 2.5 1.8v2l-3-.9-3 .9v-2l2.5-1.8-.9-4.9L3 15.5v-2.2l7.4-4z",
    "power": "M12 3v8.5 M7 6.2a7.5 7.5 0 1 0 10 0",
    "bell": "M6 17v-6a6 6 0 0 1 12 0v6l2 2H4z M10 21.5h4",
    "update": "M12 3v11 M8 10l4 4 4-4 M4 15v5h16v-5",
    "snapshot": "M3.5 8L12 4l8.5 4L12 12z M3.5 12.2L12 16.2l8.5-4 M3.5 16.2L12 20.2l8.5-4",
    "look": "M3 7.5h4l2-3h6l2 3h4V20H3z M12 9.5a3.75 3.75 0 1 0 0.01 0z",
    "desktop": ch(3, 4, 21, 16) + " M8 20.5h8 M12 16v4.5",
    "trash": "M4 6.5h16 M9 6.5V3.5h6v3 M6 6.5l1 14h10l1-14 M10 10.5v6.5 M14 10.5v6.5",
    "volume": "M4 9h4l5-4v14l-5-4H4z M16.5 9.5a3.5 3.5 0 0 1 0 5 M18.8 7a7 7 0 0 1 0 10",
    "restart": "M19.5 12a7.5 7.5 0 1 1-2.2-5.3 M19.5 3.5v4h-4",
    "phone": ch(7, 2.5, 17, 21.5, 1.5) + " M10.5 18.5h3",
}


def svg(name, size=24, color="currentColor", stroke=1.75, label=None):
    d = ICONS[name]
    aria = f'role="img" aria-label="{label}"' if label else 'aria-hidden="true"'
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-linecap="square" stroke-linejoin="miter" style="flex:none" {aria}>'
            f'<path d="{d}"></path></svg>')
