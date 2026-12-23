"""NEXUS vector marks, painted at the display's own pixel density."""
from PyQt6.QtCore import Qt, QPointF, QRectF, QSize
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF, QLinearGradient
from core import branding
from gui.style import px_font
from gui.theme import C

P = QPointF
PATHS = {
    "home": "12,2 21,7 21,17 12,22 3,17 3,7 12,2;3,7 12,12 21,7;12,12 12,22",
    "chat": "5,4 19,4 21,6 21,16 19,18 10,18 5,22 5,18 3,16 3,6 5,4;7,9 17,9;7,13 13,13",
    "omnivision": "2,12 7,6 12,4 17,6 22,12 17,18 12,20 7,18 2,12",
    "vision": "3,8 3,4 8,4;16,4 21,4 21,8;3,16 3,20 8,20;16,20 21,20 21,16",
    "agents": "10,7 6,16;14,7 18,16;8,18 16,18",
    "operator": "3,3 21,3 21,17 3,17 3,3;8,21 16,21;12,17 12,21;8,7 11,10 8,13;13,13 17,13",
    "tasks": "8,5 4,5 4,21 20,21 20,5 16,5;8,3 16,3 16,7 8,7 8,3;8,13 11,16 16,11",
    "memory": "2,7 12,2 22,7 12,12 2,7;2,12 12,17 22,12;2,17 12,22 22,17",
    "monitor": "2,12 7,12 10,4 14,20 17,12 22,12",
    "settings": "3,7 6,7;12,7 21,7;3,17 12,17;18,17 21,17",
    "logs": "12,2 21,6 20,15 17,19 12,22 7,19 4,15 3,6 12,2;8,12 11,15 16,9",
    "attach": "8,13 16,5 19,5 21,7 21,10 10,21 6,21 3,18 3,14 14,3;8,13 8,15 10,15 17,8",
    "send": "5,12 12,5 19,12;12,5 12,20",
    "overlay":"3,4 21,4 21,20 3,20 3,4;12,12 18,12 18,17 12,17 12,12",
    "tray":"4,15 4,20 20,20 20,15;7,10 12,15 17,10;12,15 12,3",
    "full":"3,9 3,4 9,4;15,4 21,4 21,9;3,15 3,20 9,20;15,20 21,20 21,15",
    "workspace":"3,4 21,4 21,20 3,20 3,4;9,4 9,20;15,4 15,20",
    "copy":"9,9 20,9 20,21 9,21 9,9;5,15 4,15 4,3 15,3 15,5",
    "stop":"6,6 18,6 18,18 6,18 6,6",
    "mic":"5,11 5,13 8,17 12,18 16,17 19,13 19,11;12,18 12,22",
    "camera":"3,6 16,6 16,18 3,18 3,6;16,10 21,7 21,17 16,14",
}
CIRCLES = {"omnivision":[(12,12,4)], "vision":[(12,12,4)], "agents":[(12,5,3),(5,18,3),(19,18,3)], "settings":[(9,7,3),(15,17,3)]}


def mark(p):
    g = QLinearGradient(0, 2, 19, 22)
    g.setColorAt(0, QColor(C.WHITE))
    g.setColorAt(.45, QColor(C.PRI))
    g.setColorAt(1, QColor(C.AZURE))
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    for coords in [[(2,21),(2,8),(6,12),(6,17)],[(2,3),(7,3),(22,18),(22,21),(18,21),(2,5)],
                   [(22,3),(22,15),(18,11),(18,7)]]:
        p.drawPolygon(QPolygonF([P(*v) for v in coords]))


def glyph(name, color=None):
    canvas = QPixmap(96,96)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(4,4)
    if name == "logo":
        mark(p)
    else:
        p.setPen(QPen(QColor(color or C.TEXT_MED),1.65, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for path in PATHS[name].split(";"):
            p.drawPolyline(QPolygonF([P(*map(int, pair.split(","))) for pair in path.split()]))
        for x,y,r in CIRCLES.get(name, []):
            p.drawEllipse(P(x,y),r,r)
        if name == "mic":
            p.drawRoundedRect(QRectF(9,2,6,12),3,3)
    p.end()
    return QIcon(canvas)


def icon_button(btn, key, size=18, color=None):
    btn.setText("")
    btn.setIcon(glyph(key, color))
    btn.setIconSize(QSize(size,size))
    btn.setFixedSize(size+20,size+20)
    return btn


def splash(app):
    from PyQt6.QtWidgets import QSplashScreen
    pix = QPixmap(960,480)
    pix.setDevicePixelRatio(2)
    pix.fill(QColor(C.BG))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.save()
    p.translate(210,45)
    p.scale(2.5,2.5)
    mark(p)
    p.restore()
    p.setPen(QColor(C.WHITE))
    p.setFont(px_font(26))
    p.drawText(QRectF(0,115,480,42), Qt.AlignmentFlag.AlignCenter, branding.WORDMARK)
    p.setFont(px_font(11,mono=True))
    p.setPen(QColor(C.TEXT_MED))
    p.drawText(QRectF(0,161,480,24), Qt.AlignmentFlag.AlignCenter, "LOADING WORKSPACE")
    p.end()
    screen = QSplashScreen(pix)
    screen.show()
    app.processEvents()
    return screen


def export_icon(path):
    """Write a multiple-resolution PNG-backed ICO using the Qt vector mark."""
    import struct
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QImage
    sizes = [16,24,32,48,64,128,256]
    header = bytearray(struct.pack("<HHH",0,1,len(sizes)))
    data = bytearray()
    for size in sizes:
        image = QImage(size,size,QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size/24,size/24)
        mark(painter)
        painter.end()
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer,"PNG"):
            raise OSError("PNG encoder unavailable")
        encoded = bytes(buffer.data())
        header.extend(struct.pack("<BBBBHHII",size%256,size%256,0,0,1,32,
                                  len(encoded),6+16*len(sizes)+len(data)))
        data.extend(encoded)
    path.write_bytes(header+data)
