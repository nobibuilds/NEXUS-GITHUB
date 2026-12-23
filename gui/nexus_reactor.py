"""State-driven geometric display for the native command center."""
import math
from core import branding
import random
import time
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QWidget

from gui.look import LOOK
from gui.style import px_font
from gui.theme import C, qcol


class NexusReactor(QWidget):
    def __init__(self):
        super().__init__()
        self.state = "Offline"
        self.amplitude = 0.0
        self.samples = deque([0.] * 48, maxlen=48)
        self.last_sample = 0.
        self.output_frames = deque(maxlen=256)
        self.epoch = time.monotonic()
        self.boot = self.epoch
        self.phase = 0.
        self.speed = 0.
        self.last_paint = self.epoch
        self.power = 0.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.paint_cost = 0.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(140, 130)
        self.setAccessibleName(f"{branding.NAME} reactor")
        self.in_level = 0.
        self.out_level = 0.
        self.in_samples = deque([0.] * 48, maxlen=48)
        self.out_samples = deque([0.] * 48, maxlen=48)
        self.last_levels = 0.

    def set_levels(self, in_level, out_level):
        self.in_level = min(1., max(0., float(in_level)))
        self.out_level = min(1., max(0., float(out_level)))
        self.in_samples.append(self.in_level)
        self.out_samples.append(self.out_level)
        self.last_levels = time.monotonic()
        if not LOOK.motion and self.isVisible() and time.monotonic() - self.last_paint > .12:
            self.update()

    def set_level(self, level):
        self.amplitude = min(1., max(0., level))
        self.samples.append(self.amplitude)
        self.last_sample = time.monotonic()
        if not LOOK.motion and self.isVisible() and time.monotonic() - self.last_paint > .12:
            self.update()

    def playback(self, frames, hop, at):
        # Playback timestamps use wall time, as supplied by the audio output loop.
        self.output_frames.extend((at + i * hop, float(frame[0])) for i, frame in enumerate(frames))
        if not LOOK.motion and self.isVisible() and time.monotonic() - self.last_paint > .12:
            self.update()

    def sample_playback(self, wall_time):
        while self.output_frames and self.output_frames[0][0] <= wall_time:
            at, level = self.output_frames.popleft()
            if wall_time - at < .25:
                self.amplitude = min(1., max(0., level))
                self.samples.append(self.amplitude)
                self.last_sample = time.monotonic()

    def set_state(self, state):
        if self.state != state:
            if self.state == "Speaking" and state != "Speaking":
                self.output_frames.clear()
            self.state = state
            self.schedule()
            self.update()

    def schedule(self):
        animate = self.isVisible() and not self.window().isMinimized() and LOOK.motion
        if animate and (self.state != "Offline" or time.monotonic() - self.boot < .8):
            self.timer.start(170 if self.state in ("Offline", "Idle") else 42)
        else:
            self.timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self,"started",False):
            self.boot = time.monotonic()
            self.started = True
        self.schedule()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        now = time.monotonic()
        dt = min(.12, now - self.last_paint)
        self.last_paint = now
        boot = min(1., (now - self.boot) / .75) if LOOK.motion else 1.
        if self.state == "Offline" and boot >= 1:
            self.timer.stop()
        if self.state == "Speaking":
            self.sample_playback(time.time())
        level = self.amplitude * max(0., 1 - (now - self.last_sample) * 3)
        level = level if self.state in ("Speaking", "Listening") else 0.
        mix = min(1., dt * 7) if LOOK.motion else 1.
        target = {"Offline":0, "Idle":.13, "Listening":.28, "Speaking":.42,
                  "Processing":.93, "Thinking":.93, "Executing":1.5, "Error":.35}.get(self.state,.15)
        self.speed += (target - self.speed) * mix
        self.phase += self.speed * dt * LOOK.motion
        self.power += ((0 if self.state == "Offline" else 1) - self.power) * mix
        t = self.phase
        active = self.power
        if self.state == "Error":
            active *= .55 + .45 * math.cos(14*t)
        hue = C.RED if self.state == "Error" else C.PRI
        def ink(a):
            return qcol(hue, min(255, int(a * (.62 + .38 * active))))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(), self.height()
        center = QPointF(w/2, h*.48)
        radius = max(32, min(w*.415, h*.416))
        p.fillRect(self.rect(), QColor(C.BG))
        p.translate(center)
        p.scale(radius/100,radius/100)
        def bloom(x,y,r,color,alpha):
            glow = QRadialGradient(x,y,r)
            alpha = min(255,alpha*LOOK.glow) if color!=C.DEEP else alpha
            glow.setColorAt(0,qcol(color, int(alpha)))
            glow.setColorAt(.42,qcol(color,int(alpha*.33)))
            glow.setColorAt(1,qcol(color,0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(x,y),r,r)
        bloom(0,0,142,C.AZURE,71 + active*24)
        bloom(-17,-23,94,hue,45 + active*38 + level*55)
        stars = random.Random(31)
        for _ in range(145):
            x,y = stars.uniform(-170,170),stars.uniform(-118,118)
            p.setPen(QPen(ink(stars.randrange(38,152)),stars.uniform(.22,.74)))
            p.drawPoint(QPointF(x,y))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r,alpha in [(69,50),(77,93),(85,42),(97,66),(105,23)]:
            p.setPen(QPen(ink(alpha),.32))
            p.drawEllipse(QPointF(),r,r)
        for i in range(144):
            a = i*math.tau/144
            x,y = math.cos(a), math.sin(a)
            p.setPen(QPen(ink(190 if i%6==0 else 70),.48))
            length = 3.3 if i%6==0 else 1.4
            p.drawLine(QPointF(x*91,y*91),QPointF(x*(91+length),y*(91+length)))
        for r,n,spin,width,span in [(97,3,1,.86,38),(85,4,-1.4,1.45,18),(77,3,.62,.5,58)]:
            for i in range(n):
                a = 360*i/n + 20 + spin*t*50 + r*3
                arc = 44 if self.state=="Executing" and n==4 else span
                p.setPen(QPen(ink(215),width))
                p.drawArc(QRectF(-r,-r,2*r,2*r),int(a*16),int(arc*16*boot))
                angle = math.radians(a)
                x,y = r*math.cos(angle),-r*math.sin(angle)
                bloom(x,y,6,hue,116)
                p.setBrush(ink(255))
                p.drawEllipse(QPointF(x,y),.91,.91)
                p.setBrush(Qt.BrushStyle.NoBrush)
        p.save()
        p.rotate(-22)
        scale = (.76 + .24*boot) * (1 + level*.085)
        p.scale(scale,scale)
        orb = QRadialGradient(-12,-17,81)
        orb.setColorAt(0,qcol(hue,105))
        orb.setColorAt(.34,qcol(C.AZURE,98))
        orb.setColorAt(.73,qcol(C.DEEP,213))
        orb.setColorAt(.91,qcol(hue,96))
        orb.setColorAt(1,qcol(C.AZURE,18))
        p.setPen(QPen(ink(158),.52))
        p.setBrush(orb)
        p.drawEllipse(QPointF(),62,62)
        bloom(0,0,60,hue,82+level*115)
        # Project gently rippling latitude lines on a sphere. The same vertices
        # supply the neural links and light points so they stay attached.
        previous = None
        count = 56
        for i in range(-11,12):
            lat = i*.129
            r = math.cos(lat)*61
            y = math.sin(lat)*61
            points = []
            for j in range(count+1):
                a = math.tau*j/count + t*.31
                z = math.sin(a)*r
                wave = math.cos(a*3 + t*3 + lat*4) * math.cos(lat)
                points.append(QPointF(math.cos(a)*(r+wave*2), y*.84 + z*.54 + wave*(6+level*7)))
            p.setPen(QPen(ink(95 + 65*math.cos(lat)),.31))
            p.drawPolyline(QPolygonF(points))
            if previous:
                p.setPen(QPen(qcol(C.AZURE,130),.28))
                links = []
                for j in range(i%2,count,2):
                    links.extend((points[j],previous[(j-1)%count],points[j],previous[j+1]))
                p.drawLines(links)
            p.setPen(QPen(ink(235),1.05))
            p.drawPoints(QPolygonF(points[i%3:count:3]))
            previous = points
        bloom(0,0,27,C.DEEP,245)
        bloom(0,0,21,hue,150+level*100)
        p.restore()
        from gui.identity import mark
        p.save()
        p.translate(-14,-14)
        p.scale(28/24,28/24)
        mark(p)
        p.restore()
        p.resetTransform()
        fresh = now - self.last_levels < .6
        meter_active = fresh and self.state != "Offline" and (max(self.in_samples) > .02 or max(self.out_samples) > .02)
        if meter_active:
            # Inner ring breathes with the user's voice, outer with NEXUS's.
            p.setBrush(Qt.BrushStyle.NoBrush)
            for r_scale, lvl, colour in ((.70, self.in_level, C.GREEN), (1.07, self.out_level, C.PRI)):
                if lvl > .02:
                    p.setPen(QPen(qcol(colour, int(70 + 170 * lvl)), 1. + 3. * lvl))
                    p.drawEllipse(center, radius * r_scale * (1 + .03 * lvl), radius * r_scale * (1 + .03 * lvl))
            for row, samples, colour in ((h - 27, self.in_samples, C.GREEN), (h - 12, self.out_samples, C.PRI)):
                p.setPen(QPen(qcol(colour, 215), 1.5))
                for i, amp in enumerate(samples):
                    x = w/2 + (i-24)*3
                    dy = amp*min(h*.035, 7)
                    p.drawLine(QPointF(x, row-dy), QPointF(x, row+1+dy))
        elif self.state in ("Listening","Speaking"):
            p.setPen(QPen(ink(213),1.6))
            for i,amp in enumerate(self.samples):
                x = w/2 + (i-24)*3
                dy = amp*min(h*.05,11) if now-self.last_sample<.5 else 0
                p.drawLine(QPointF(x,h-16-dy),QPointF(x,h-15+dy))
        p.end()
        # Budget roughly a quarter of one core on slower devices.
        self.paint_cost = .88*self.paint_cost + .12*(time.monotonic()-now)
        if self.timer.isActive():
            base = 170 if self.state in ("Idle","Offline") else 42
            interval = max(base, min(150, round(self.paint_cost*400)*10))
            if abs(self.timer.interval()-interval)>=10:
                self.timer.setInterval(interval)
