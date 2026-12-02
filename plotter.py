#!/usr/bin/env python3
"""
Rotating plotter overlay: a see-through plotter that floats over any chart.

Run:  python plotter.py     (installs PySide6 automatically on first run)

DRAG (the cursor changes over each zone)
  Ruler ends ......... resize
  Ruler long edges ... rotate the plotter
  Wheel rim .......... turn the wheel (rotates the plotter instead when locked)
  Center pin ......... click to LOCK / UNLOCK the heading;
                       drag to slide the wheel along the ruler (pull it across
                       the middle of the ruler to move it to the other edge)
  Anywhere else ...... move
  Clicks outside the plastic go straight through to the chart.
  The ruler's scales always read upright, whichever way it points.

HEADING LOCK
  When locked (red pin and rim), the wheel keeps its compass orientation
  while you rotate the ruler. Set N on the wheel to true north once,
  lock it, then swing the ruler onto each course line and read the course
  at the black triangle pointing the way you are flying.

CALIBRATE SCALE (C key or right click menu)
  The screen freezes and a magnifier appears. Click two points that are
  10 NM apart on the chart (for example 0 and 10 on its nautical mile bar).
  The plotter resizes to match. Esc cancels.

MOUSE WHEEL
  Over the wheel: turn the wheel (Shift: 0.1 deg)
  Over the ruler: rotate the plotter (Shift: 0.1 deg)
  Ctrl + wheel:   resize

KEYS (click the plotter first)
  L lock   C calibrate   N wheel north to screen up   F wheel to other edge
  [ ] rotate plotter   , . turn wheel   + - resize   arrows nudge (Shift: 10 px)
  Home reset   Q / Esc quit
Size, position, angle, lock and wheel position are remembered between runs.
"""
import math
import os
import subprocess
import sys
from functools import lru_cache

try:
    import PySide6  # noqa: F401
except ImportError:
    print("First run: installing PySide6 (one time, about a minute)...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "PySide6"])

from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QIcon, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygon, QPolygonF, QRegion)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

# ---------------- geometry (nautical miles at chart scale) ----------------
SCALE_NM = 60                       # length of the NM scale
HALF = SCALE_NM / 2 + 3.5           # half length of the ruler body
WIDTH = 16
TOP, BOT = -WIDTH / 2, WIDTH / 2
WHEEL_R = 11
WHEEL_U0 = 10.0                     # default wheel position along the ruler (it slides; pin sits on an edge)
GRID_R = WHEEL_R - 4.6
NM_PER_SM = 0.868976
CAL_NM = 10                         # distance clicked during calibration
MIN_PPN, MAX_PPN = 0.8, 60.0        # allowed screen pixels per NM
LINUX = sys.platform.startswith("linux")   # Windows/macOS pass clicks through clear pixels; Linux needs a mask
WINDOWS = sys.platform == "win32"
SETTLE_MS = 120                     # redraw crisp this long after the last change
SLIDE_PX = 4                        # dragging the pin further than this slides the wheel instead of locking

# ---------------- colors and pens ----------------
INK = QColor(10, 10, 10, 235)
INK_SOFT = QColor(25, 30, 36, 190)
EDGE = QColor(50, 60, 72, 200)
LOCK = QColor(200, 0, 30, 230)
TINT = QColor(214, 224, 234, 52)
GLINT = QColor(255, 255, 255, 150)


def pen(color, width):
    p = QPen(color, width)
    p.setCosmetic(True)             # constant pixel width at any scale
    p.setCapStyle(Qt.FlatCap)
    return p


PEN_MINOR, PEN_MAJOR = pen(INK, 0.8), pen(INK, 1.3)
PEN_GRID, PEN_AXIS = pen(QColor(20, 26, 34, 165), 0.9), pen(INK, 1.5)
PEN_EDGE, PEN_LOCK, PEN_GLINT = pen(EDGE, 1.5), pen(LOCK, 2.2), pen(GLINT, 1.0)
PEN_GRIP = pen(QColor(60, 72, 86, 110), 1.0)
PEN_PADLOCK = pen(LOCK, 1.4)


# ---------------- static artwork, built once ----------------
def _build_ruler():
    minor, major, grips = QPainterPath(), QPainterPath(), QPainterPath()
    labels = []                                      # (u, v, text, size, bold, color)
    u0 = -SCALE_NM / 2
    for n in range(SCALE_NM + 1):                    # bottom edge: nautical miles
        L = 2.2 if n % 10 == 0 else 1.5 if n % 5 == 0 else 0.8
        path = major if n % 5 == 0 else minor
        path.moveTo(u0 + n, BOT)
        path.lineTo(u0 + n, BOT - L)
        if n % 10 == 0:
            labels.append((u0 + n, BOT - 4.0, str(n), 1.5, True, INK))
    for s in range(int(SCALE_NM / NM_PER_SM) + 1):  # top edge: statute miles
        u = u0 + s * NM_PER_SM
        L = 2.0 if s % 10 == 0 else 1.4 if s % 5 == 0 else 0.7
        path = major if s % 5 == 0 else minor
        path.moveTo(u, TOP)
        path.lineTo(u, TOP + L)
        if s % 10 == 0:
            labels.append((u, TOP + 4.0, str(s), 1.4, False, INK))
    labels += [(-17, TOP + 6.4, "STATUTE  MILES", 1.0, True, INK_SOFT),
               (-17, BOT - 6.4, "NAUTICAL  MILES", 1.0, True, INK_SOFT)]
    for sgn in (-1, 1):                              # grip lines mark the resize zones
        for k in (1.4, 2.4, 3.4):
            grips.moveTo(sgn * (HALF - k), TOP + 2.5)
            grips.lineTo(sgn * (HALF - k), BOT - 2.5)
    body = QPainterPath()
    body.addRoundedRect(QRectF(-HALF, TOP, 2 * HALF, WIDTH), 0.9, 0.9)
    index = QPainterPath()                           # course triangles where the edge meets the rim,
    for sgn in (-1, 1):                              # relative to the wheel pin
        tip = sgn * (WHEEL_R - 0.2)
        base = tip + sgn * 2.6
        index.addPolygon(QPolygonF([QPointF(tip, 0), QPointF(base, -1.2), QPointF(base, 1.2)]))
        index.closeSubpath()
    return body, minor, major, grips, index, labels


def _build_wheel():
    minor, major, grid = QPainterPath(), QPainterPath(), QPainterPath()
    R = WHEEL_R
    for d in range(360):
        L = 1.9 if d % 10 == 0 else 1.3 if d % 5 == 0 else 0.7
        s, c = math.sin(math.radians(d)), -math.cos(math.radians(d))
        path = major if d % 5 == 0 else minor
        path.moveTo(s * R, c * R)
        path.lineTo(s * (R - L), c * (R - L))
    grid.addEllipse(QPointF(0, 0), GRID_R, GRID_R)
    step = GRID_R / 4
    for k in (-3, -2, -1, 1, 2, 3):
        x, h = k * step, math.sqrt(GRID_R ** 2 - (k * step) ** 2)
        grid.moveTo(x, -h)
        grid.lineTo(x, h)
        grid.moveTo(-h, x)
        grid.lineTo(h, x)
    axes = QPainterPath()
    axes.moveTo(0, -GRID_R)
    axes.lineTo(0, GRID_R)
    axes.moveTo(-GRID_R, 0)
    axes.lineTo(GRID_R, 0)
    arrow = QPolygonF([QPointF(0, -GRID_R), QPointF(-0.8, -GRID_R + 2.2), QPointF(0.8, -GRID_R + 2.2)])
    disk = QPainterPath()
    disk.addEllipse(QPointF(0, 0), R, R)
    return disk, minor, major, grid, axes, arrow


def _build_padlock():
    lock = QPainterPath()
    lock.addRoundedRect(QRectF(-0.8, -0.2, 1.6, 1.2), 0.2, 0.2)
    lock.moveTo(-0.5, -0.2)
    lock.arcTo(QRectF(-0.5, -1.1, 1.0, 1.4), 180, -180)
    return lock


RULER_BODY, RULER_MINOR, RULER_MAJOR, RULER_GRIPS, RULER_INDEX, RULER_LABELS = _build_ruler()
WHEEL_DISK, WHEEL_MINOR, WHEEL_MAJOR, WHEEL_GRID, WHEEL_AXES, WHEEL_ARROW = _build_wheel()
PADLOCK = _build_padlock()
LABEL_BOX = QRectF(-600, -120, 1200, 240)


@lru_cache(maxsize=None)
def font(size, bold):
    f = QFont("Arial")
    f.setPixelSize(max(1, round(size * 10)))   # laid out at 10x, drawn at 0.1x for crisp tiny text
    f.setBold(bold)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def sheen(a, b):
    g = QLinearGradient(a, b)
    g.setColorAt(0.0, QColor(255, 255, 255, 80))
    g.setColorAt(0.5, QColor(255, 255, 255, 6))
    g.setColorAt(1.0, QColor(255, 255, 255, 48))
    return g


RULER_SHEEN = sheen(QPointF(-HALF, TOP), QPointF(HALF * 0.3, BOT))
WHEEL_SHEEN = sheen(QPointF(-WHEEL_R, -WHEEL_R), QPointF(WHEEL_R, WHEEL_R))


def label(p, u, v, text, size, bold, color):
    p.save()
    p.translate(u, v)
    p.scale(0.1, 0.1)
    p.setFont(font(size, bold))
    p.setPen(color)
    p.drawText(LABEL_BOX, Qt.AlignCenter, text)
    p.restore()


def plastic(p, shape, gradient):
    p.setPen(Qt.NoPen)
    p.setBrush(TINT)
    p.drawPath(shape)
    p.setBrush(gradient)
    p.drawPath(shape)
    p.setBrush(Qt.NoBrush)


def draw_ruler(p):
    plastic(p, RULER_BODY, RULER_SHEEN)
    p.setPen(PEN_EDGE)
    p.drawPath(RULER_BODY)
    p.setPen(PEN_MINOR)
    p.drawPath(RULER_MINOR)
    p.setPen(PEN_MAJOR)
    p.drawPath(RULER_MAJOR)
    p.setPen(PEN_GRIP)
    p.drawPath(RULER_GRIPS)
    for lab in RULER_LABELS:
        label(p, *lab)


def draw_rose(p):
    """Wheel disk and everything printed on it, centered on the pin, north up."""
    plastic(p, WHEEL_DISK, WHEEL_SHEEN)
    p.setPen(PEN_MINOR)
    p.drawPath(WHEEL_MINOR)
    p.setPen(PEN_MAJOR)
    p.drawPath(WHEEL_MAJOR)
    for d in range(0, 360, 30):
        p.save()
        p.rotate(d)
        if d % 90 == 0:
            label(p, 0, -(WHEEL_R - 3.4), "NESW"[d // 90], 1.9, True, INK)
        else:
            label(p, 0, -(WHEEL_R - 3.3), str(d), 1.1, False, INK)
        p.restore()
    p.setPen(PEN_GRID)
    p.drawPath(WHEEL_GRID)
    p.setPen(PEN_AXIS)
    p.drawPath(WHEEL_AXES)
    p.setPen(Qt.NoPen)
    p.setBrush(INK)
    p.drawPolygon(WHEEL_ARROW)


RULER_RECT = QRectF(-HALF - 0.5, TOP - 0.5, 2 * HALF + 1, WIDTH + 1)
WHEEL_RECT = QRectF(-WHEEL_R - 0.5, -WHEEL_R - 0.5, 2 * WHEEL_R + 1, 2 * WHEEL_R + 1)


def render(draw, rect, ppn, dpr):
    """Rasterize a drawing once so it can be blitted (and rotated) cheaply while dragging."""
    img = QImage(math.ceil(rect.width() * ppn * dpr), math.ceil(rect.height() * ppn * dpr),
                 QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p.scale(ppn, ppn)
    p.translate(-rect.x(), -rect.y())
    draw(p)
    p.end()
    return img


# ---------------- Windows: move, resize and repaint the window in one step ----------------
if WINDOWS:
    import ctypes
    from ctypes import wintypes

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    _user32, _gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    _user32.GetDC.argtypes, _user32.GetDC.restype = [wintypes.HWND], wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
        wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
        ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD]
    _user32.UpdateLayeredWindow.restype = wintypes.BOOL
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SendMessageW.restype = ctypes.c_ssize_t
    _gdi32.CreateCompatibleDC.argtypes, _gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    _gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes, _gdi32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]

    def window_rect(hwnd):
        r = wintypes.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(r))
        return r

    def present_layered(hwnd, x, y, img):
        """Give Windows the new position, size and picture in ONE UpdateLayeredWindow call.
        Moving/resizing through Qt sends the move first and the picture a moment later, and Windows
        can show a frame in between with the old picture pinned to the new corner."""
        w, h = img.width(), img.height()
        data = img.constBits().tobytes()                # ARGB32 premultiplied == Windows BGRA premultiplied
        screen_dc = _user32.GetDC(None)
        mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
        bmi = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)  # top-down
        bits = ctypes.c_void_p()
        bmp = _gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        ok = False
        if bmp and bits.value:
            ctypes.memmove(bits, data, min(len(data), w * h * 4))
            old = _gdi32.SelectObject(mem_dc, bmp)
            ok = _user32.UpdateLayeredWindow(hwnd, screen_dc, ctypes.byref(wintypes.POINT(x, y)),
                                             ctypes.byref(wintypes.SIZE(w, h)), mem_dc,
                                             ctypes.byref(wintypes.POINT(0, 0)), 0,
                                             ctypes.byref(_BLENDFUNCTION(0, 0, 255, 1)), 2)  # AC_SRC_ALPHA, ULW_ALPHA
            _gdi32.SelectObject(mem_dc, old)
            _gdi32.DeleteObject(bmp)
        _gdi32.DeleteDC(mem_dc)
        _user32.ReleaseDC(None, screen_dc)
        if ok:
            # UpdateLayeredWindow does not send the moved/resized messages, so Qt would keep its old
            # geometry and push the window back on its next paint. Send them ourselves: Qt answers them
            # by reading the real (already updated) window rect from Windows.
            def lparam(a, b):
                return ((b & 0xFFFF) << 16) | (a & 0xFFFF)
            _user32.SendMessageW(hwnd, 0x0003, 0, lparam(x, y))   # WM_MOVE
            _user32.SendMessageW(hwnd, 0x0005, 0, lparam(w, h))   # WM_SIZE, SIZE_RESTORED
        return bool(ok)


# ---------------- the plotter window ----------------
class Plotter(QWidget):
    CURSORS = {"move": Qt.SizeAllCursor, "resize": Qt.SizeHorCursor, "rotate": Qt.OpenHandCursor,
               "wheel": Qt.OpenHandCursor, "pin": Qt.PointingHandCursor}

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setWindowTitle("Rotating Plotter")
        self.mode = self._start = self._cal = None
        self.side = 0
        self.live = False                    # True while being dragged or scrolled: draw from the cache
        self.cache_key = None
        self._hover_zone = "?"
        self._settle_timer = QTimer(self, singleShot=True, interval=SETTLE_MS, timeout=self._settle)
        self.default_ppn = QGuiApplication.primaryScreen().availableGeometry().width() * 0.5 / (2 * HALF)
        self._load()
        self._resize_window(exact=True)
        self._update_mask()

    # ----- settings -----
    def _load(self):
        s = QSettings("RotatingPlotter", "RotatingPlotter")
        c = QGuiApplication.primaryScreen().availableGeometry().center()
        self.ox = float(s.value("ox", c.x()))
        self.oy = float(s.value("oy", c.y()))
        self.ppn = min(MAX_PPN, max(MIN_PPN, float(s.value("ppn", self.default_ppn))))
        self.angle = float(s.value("angle", -25.0))
        self.heading = float(s.value("heading", 0.0))   # wheel north, deg clockwise from screen up
        self.locked = str(s.value("locked", "false")).lower() in ("true", "1")
        self.wu = min(HALF, max(-HALF, float(s.value("wheel_u", WHEEL_U0))))   # wheel pin, along the ruler
        self.wv = TOP if str(s.value("wheel_top", "true")).lower() in ("true", "1") else BOT
        self._normalize()
        if QGuiApplication.screenAt(QPoint(int(self.ox), int(self.oy))) is None:
            self.ox, self.oy = float(c.x()), float(c.y())

    def save(self):
        s = QSettings("RotatingPlotter", "RotatingPlotter")
        for k in ("ox", "oy", "ppn", "angle", "heading", "locked"):
            s.setValue(k, getattr(self, k))
        s.setValue("wheel_u", self.wu)
        s.setValue("wheel_top", self.wv == TOP)

    # ----- geometry -----
    def _normalize(self):
        """Keep the ruler's angle in (-90, 90] so its scales always read upright, left to right. The ruler
        is symmetric, so turning it 180 deg looks the same; the wheel is mirrored through the center so it
        stays exactly where it was on screen."""
        while self.angle > 90:
            self.angle -= 180
            self.wu, self.wv = -self.wu, -self.wv
        while self.angle <= -90:
            self.angle += 180
            self.wu, self.wv = -self.wu, -self.wv

    def _reach(self):
        """Farthest point of the plastic from the ruler center, in NM."""
        return max(math.hypot(HALF, BOT), math.hypot(self.wu, self.wv) + WHEEL_R + 2.6)

    def _resize_window(self, exact=False):
        """The window is a square that fits the plotter at any rotation. While scaling it only
        grows (with headroom) so it is not reallocated on every step; it is fitted exactly once settled."""
        need = int(math.ceil(2 * (self._reach() * self.ppn + 6)))
        if need > self.side or (exact and need != self.side):
            self.side = need if exact else int(need * 1.3)
            x, y = round(self.ox - self.side / 2), round(self.oy - self.side / 2)
            if WINDOWS and self.isVisible():
                self._present_at(x, y)                  # new place + new picture together: no glitch frame
            self.setGeometry(x, y, self.side, self.side)  # now only tells Qt; the window is already there
            if LINUX:
                self._update_mask()
            self.repaint()

    def _present_at(self, x, y):
        """Windows: render the plotter for a window at logical (x, y) and show it there in one native call."""
        hwnd = int(self.winId())
        dpr = self.devicePixelRatioF()
        g, r = self.geometry(), window_rect(hwnd)
        n = round(self.side * dpr)
        img = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.transparent)
        p = QPainter(img)
        self._draw(p, x, y)
        p.end()
        present_layered(hwnd, r.left + round((x - g.x()) * dpr), r.top + round((y - g.y()) * dpr), img)

    def _place(self):
        self.move(round(self.ox - self.side / 2), round(self.oy - self.side / 2))

    def _changed(self):
        """Something visual changed: repaint fast now, crisp shortly after it stops changing."""
        self.live = True
        self._settle_timer.start()
        if LINUX:
            self._update_mask()                         # the mask also clips drawing, keep it current
        self.update()

    def _settle(self):
        self.live = False
        self._resize_window(exact=True)
        self._update_mask()
        self.update()

    def _rot(self):
        a = math.radians(self.angle)
        return math.cos(a), math.sin(a)

    def _to_global(self, u, v):
        c, s = self._rot()
        return self.ox + (u * c - v * s) * self.ppn, self.oy + (u * s + v * c) * self.ppn

    def _local(self, g):
        c, s = self._rot()
        dx, dy = g.x() - self.ox, g.y() - self.oy
        return (dx * c + dy * s) / self.ppn, (-dx * s + dy * c) / self.ppn

    def _update_mask(self):
        """Linux only: limit clicks to the plastic so the rest passes through to the chart."""
        if not LINUX:
            return
        x0, y0 = self.geometry().x(), self.geometry().y()
        m = 4 / self.ppn
        pts = [self._to_global(u, v) for u, v in
               ((-HALF - m, TOP - m), (HALF + m, TOP - m), (HALF + m, BOT + m), (-HALF - m, BOT + m))]
        region = QRegion(QPolygon([QPoint(round(x - x0), round(y - y0)) for x, y in pts]))
        wx, wy = self._to_global(self.wu, self.wv)
        r = WHEEL_R * self.ppn + 4
        self.setMask(region.united(QRegion(round(wx - x0 - r), round(wy - y0 - r), round(2 * r), round(2 * r),
                                           QRegion.Ellipse)))

    # ----- drawing -----
    def _ensure_cache(self):
        key = (self.ppn, self.devicePixelRatioF())
        if self.cache_key != key:
            self.ruler_img = render(draw_ruler, RULER_RECT, *key)
            self.rose_img = render(draw_rose, WHEEL_RECT, *key)
            self.cache_key = key

    def paintEvent(self, _):
        p = QPainter(self)
        self._draw(p, self.geometry().x(), self.geometry().y())
        p.end()

    def _draw(self, p, wx, wy):
        """Paint the plotter into a window whose top-left corner is at screen (wx, wy)."""
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.translate(self.ox - wx, self.oy - wy)
        p.rotate(self.angle)
        p.scale(self.ppn, self.ppn)
        if self.live:
            if self.cache_key is None:
                self._ensure_cache()
            # fast path: two image blits (scaled smoothly if the size changed since the cache was made)
            p.drawImage(RULER_RECT, self.ruler_img)
            p.save()
            p.translate(self.wu, self.wv)
            p.rotate(self.heading - self.angle)
            p.drawImage(WHEEL_RECT, self.rose_img)
            p.restore()
        else:
            self._ensure_cache()            # refresh the cache while idle so the next drag is instant
            p.setRenderHint(QPainter.TextAntialiasing)
            draw_ruler(p)
            p.save()
            p.translate(self.wu, self.wv)
            p.rotate(self.heading - self.angle)
            draw_rose(p)
            p.restore()

        # parts that depend on state: rim, index, pin, lock badge (all centered on the wheel pin)
        p.translate(self.wu, self.wv)
        p.setBrush(Qt.NoBrush)
        p.setPen(PEN_LOCK if self.locked else PEN_EDGE)
        p.drawEllipse(QPointF(0, 0), WHEEL_R, WHEEL_R)
        p.setPen(PEN_AXIS)
        p.drawLine(QPointF(-WHEEL_R, 0), QPointF(WHEEL_R, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawPath(RULER_INDEX)
        p.setBrush(LOCK if self.locked else QColor(255, 255, 255, 210))
        p.setPen(PEN_AXIS)
        p.drawEllipse(QPointF(0, 0), 0.6, 0.6)
        if self.locked:
            p.rotate(-self.angle)                      # padlock upright, just below-right of the pin
            p.translate(2.0, 2.0)
            p.setPen(PEN_PADLOCK)
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawPath(PADLOCK)

    # ----- hit testing -----
    def _zone(self, g):
        u, v = self._local(g)
        d = math.hypot(u - self.wu, v - self.wv)
        px = 1 / self.ppn                               # one screen pixel in NM
        if d <= max(1.4, 11 * px):
            return "pin"
        if d <= WHEEL_R:
            if d >= WHEEL_R - max(4.5, 16 * px):
                return "rotate" if self.locked else "wheel"
            return "move"
        if abs(u) <= HALF and abs(v) <= BOT:
            if abs(u) >= HALF - max(6, 18 * px):
                return "resize"
            return "rotate" if abs(v) >= BOT - max(2.5, 10 * px) else "move"
        return None

    def _press(self, g):
        self.mode = self._zone(g)
        x, y = g.x(), g.y()
        if self.mode == "pin":                          # click: lock; drag: slide the wheel (decided on move)
            u, v = self._local(g)
            self._start = (x, y, self.wu - u)
        elif self.mode == "move":
            self._start = (x, y, self.ox, self.oy)
        elif self.mode == "rotate":
            self._start = (math.atan2(y - self.oy, x - self.ox), self.angle)
        elif self.mode == "wheel":
            wx, wy = self._to_global(self.wu, self.wv)
            self._start = (math.atan2(y - wy, x - wx), self.heading)
        elif self.mode == "resize":
            self._start = (abs(self._local(g)[0]) * self.ppn, self.ppn)
        return self.mode

    def _drag(self, g):
        x, y = g.x(), g.y()
        if self.mode == "pin" and math.hypot(x - self._start[0], y - self._start[1]) > SLIDE_PX:
            self.mode = "slide"
            self.setCursor(Qt.ClosedHandCursor)
        if self.mode == "slide":
            # along the ruler: follow the mouse; across it: snap to whichever edge the mouse is nearer
            u, v = self._local(g)
            self.set_wheel(u + self._start[2], TOP if v < 0 else BOT)
        elif self.mode == "move":
            x0, y0, ox, oy = self._start
            self.ox, self.oy = ox + x - x0, oy + y - y0
            self._place()
        elif self.mode == "rotate":
            a0, ang0 = self._start
            self.set_angle(ang0 + math.degrees(math.atan2(y - self.oy, x - self.ox) - a0))
        elif self.mode == "wheel":
            wx, wy = self._to_global(self.wu, self.wv)
            a0, h0 = self._start
            self.set_heading(h0 + math.degrees(math.atan2(y - wy, x - wx) - a0))
        elif self.mode == "resize":
            px0, ppn0 = self._start
            c, s = self._rot()
            if px0 > 1:
                self.set_ppn(ppn0 * abs((x - self.ox) * c + (y - self.oy) * s) / px0)

    # ----- Qt events -----
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.activateWindow()
            self.setFocus()
            if self._press(e.globalPosition()) in ("rotate", "wheel"):
                self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self.mode and e.buttons() & Qt.LeftButton:
            self._drag(e.globalPosition())
        else:
            self._hover(e.globalPosition())

    def _hover(self, g):
        z = self._zone(g)
        if z != self._hover_zone:
            self._hover_zone = z
            self.setCursor(self.CURSORS.get(z, Qt.ArrowCursor))

    def mouseReleaseEvent(self, e):
        if self.mode == "pin" and e.button() == Qt.LeftButton:     # pin clicked without dragging
            self.toggle_lock()
        self.mode = None
        self._hover_zone = "?"
        self._hover(e.globalPosition())

    def contextMenuEvent(self, e):
        m = QMenu(self)
        lock = m.addAction("Lock heading (L)", self.toggle_lock)
        lock.setCheckable(True)
        lock.setChecked(self.locked)
        m.addAction(f"Calibrate: click {CAL_NM} NM (C)", self.calibrate)
        m.addAction("Wheel north to screen up (N)", lambda: self.set_heading(0))
        m.addAction("Level the ruler", lambda: self.set_angle(0))
        m.addAction("Wheel to other edge (F)", self.flip_wheel)
        m.addAction("Reset size and position (Home)", self.reset)
        m.addSeparator()
        m.addAction("Quit (Q)", QApplication.quit)
        m.exec(e.globalPos())

    def wheelEvent(self, e):
        dy = e.angleDelta().y() or e.angleDelta().x()
        if not dy:
            return
        d = 1 if dy > 0 else -1
        if e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            self.set_ppn(self.ppn * 1.08 ** d)
            return
        step = -d * (0.1 if e.modifiers() & Qt.ShiftModifier else 1.0)
        u, v = self._local(e.globalPosition())
        if not self.locked and math.hypot(u - self.wu, v - self.wv) <= WHEEL_R:
            self.set_heading(self.heading + step)
        else:
            self.set_angle(self.angle + step)

    def keyPressEvent(self, e):
        k, n = e.key(), 10 if e.modifiers() & Qt.ShiftModifier else 1
        nudge = {Qt.Key_Left: (-n, 0), Qt.Key_Right: (n, 0), Qt.Key_Up: (0, -n), Qt.Key_Down: (0, n)}
        actions = {
            Qt.Key_BracketLeft: lambda: self.set_angle(self.angle - 0.5),
            Qt.Key_BracketRight: lambda: self.set_angle(self.angle + 0.5),
            Qt.Key_Comma: lambda: self.locked or self.set_heading(self.heading - 1),
            Qt.Key_Period: lambda: self.locked or self.set_heading(self.heading + 1),
            Qt.Key_Plus: lambda: self.set_ppn(self.ppn * 1.05),
            Qt.Key_Equal: lambda: self.set_ppn(self.ppn * 1.05),
            Qt.Key_Minus: lambda: self.set_ppn(self.ppn / 1.05),
            Qt.Key_L: self.toggle_lock,
            Qt.Key_C: self.calibrate,
            Qt.Key_N: lambda: self.set_heading(0),
            Qt.Key_F: self.flip_wheel,
            Qt.Key_Home: self.reset,
            Qt.Key_Q: QApplication.quit,
            Qt.Key_Escape: QApplication.quit,
        }
        if k in nudge:
            self.ox += nudge[k][0]
            self.oy += nudge[k][1]
            self._place()
        elif k in actions:
            actions[k]()

    # ----- state changes -----
    def set_angle(self, a):
        # the ruler looks the same turned 180 deg, so only the change modulo 180 matters
        d = (a - self.angle + 90) % 180 - 90
        if not self.locked:
            self.heading = (self.heading + d) % 360    # unlocked: the wheel rides along with the ruler
        self.angle += d
        self._normalize()
        self._changed()

    def set_wheel(self, u, v):
        """Slide the wheel pin to u along the ruler, on the TOP or BOT edge."""
        self.wu, self.wv = min(HALF, max(-HALF, u)), v
        self.live = True                                # the window may need to grow: fast repaint
        self._resize_window()
        self._changed()

    def flip_wheel(self):
        self.set_wheel(self.wu, -self.wv)

    def set_heading(self, h):
        self.heading = h % 360
        self._changed()

    def set_ppn(self, s):
        self.ppn = min(MAX_PPN, max(MIN_PPN, s))
        self.live = True                                # so the immediate repaint below uses the fast path
        self._resize_window()
        self._changed()

    def toggle_lock(self):
        self.locked = not self.locked
        self.update()

    def reset(self):
        c = self.screen().availableGeometry().center()
        self.ox, self.oy = float(c.x()), float(c.y())
        self._place()
        self.set_ppn(self.default_ppn)

    # ----- calibration -----
    def calibrate(self):
        if self._cal:
            return
        screen = self.screen()
        self.hide()                                     # get the plotter out of the screenshot
        QTimer.singleShot(250, lambda: setattr(self, "_cal", Calibrator(screen, self._calibrated)))

    def _calibrated(self, px):
        self._cal = None
        if px:
            self.set_ppn(px / CAL_NM)
        self.show()
        self.activateWindow()


class Calibrator(QWidget):
    """Frozen full screen snapshot: click two points CAL_NM apart, with a magnifier for precision."""
    LOUPE, ZOOM = 160, 4

    def __init__(self, screen, done):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.done, self.a, self.mouse = done, None, None
        self.shot = screen.grabWindow(0)
        if self.shot.isNull():                          # no screenshot permission: see through instead
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.show()
        self.activateWindow()
        self.setFocus()

    def paintEvent(self, _):
        p = QPainter(self)
        if self.shot.isNull():
            p.fillRect(self.rect(), QColor(0, 0, 0, 30))
        else:
            p.drawPixmap(self.rect(), self.shot)
        p.setRenderHint(QPainter.Antialiasing)
        m = self.mouse
        if self.a and m:
            p.setPen(QPen(LOCK, 2))
            p.drawLine(self.a, m)
        if self.a:
            self._cross(p, self.a, 9)
        step = "second" if self.a else "first"
        msg = f"Click the {step} point.  The two points must be {CAL_NM} NM apart on the chart.  Esc cancels."
        if self.a and m:
            msg += f"   ({math.hypot(m.x() - self.a.x(), m.y() - self.a.y()):.1f} px)"
        f = QFont("Arial")
        f.setPixelSize(16)
        f.setBold(True)
        p.setFont(f)
        box = QRectF(0, 0, self.width(), 38)
        p.fillRect(box, QColor(20, 20, 20, 200))
        p.setPen(Qt.white)
        p.drawText(box, Qt.AlignCenter, msg)
        if m and not self.shot.isNull():
            self._loupe(p, m)
        p.end()

    @staticmethod
    def _cross(p, pt, r):
        p.setPen(QPen(LOCK, 2))
        p.drawLine(QPointF(pt.x() - r, pt.y()), QPointF(pt.x() + r, pt.y()))
        p.drawLine(QPointF(pt.x(), pt.y() - r), QPointF(pt.x(), pt.y() + r))

    def _loupe(self, p, m):
        L, half = self.LOUPE, self.LOUPE / self.ZOOM / 2
        x = m.x() + 24 if m.x() + 24 + L < self.width() else m.x() - 24 - L
        y = m.y() + 24 if m.y() + 24 + L < self.height() else m.y() - 24 - L
        target = QRectF(x, y, L, L)
        dpr = self.shot.devicePixelRatio()
        src = QRectF((m.x() - half) * dpr, (m.y() - half) * dpr, 2 * half * dpr, 2 * half * dpr)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawPixmap(target, self.shot, src)
        p.setPen(QPen(QColor(20, 20, 20), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(target)
        self._cross(p, target.center(), 10)

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            return self._finish(None)
        if e.button() != Qt.LeftButton:
            return
        pt = e.position()
        if self.a is None:
            self.a = pt
            self.update()
        else:
            d = math.hypot(pt.x() - self.a.x(), pt.y() - self.a.y())
            self._finish(d if d >= 5 else None)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._finish(None)

    def _finish(self, px):
        self.close()
        self.done(px)


def main():
    app = QApplication(sys.argv)
    here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))   # _MEIPASS: inside the built exe
    icon = os.path.join(here, "plotter.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    w = Plotter()
    app.aboutToQuit.connect(w.save)
    w.show()
    w.activateWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
