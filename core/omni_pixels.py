"""Local analysis of an authorized window image. Never persists a frame."""
import base64
import io
import json
import subprocess

from core.paths import resource


def png(image):
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


def client_image(hwnd):
    """Ask one foreground app to paint its client into memory. No desktop crop."""
    import ctypes
    import win32gui
    import win32ui
    from PIL import Image
    from contextlib import ExitStack
    if win32gui.GetForegroundWindow()!=hwnd or win32gui.IsIconic(hwnd):
        raise RuntimeError("Window lost focus before client capture")
    affinity = ctypes.c_ulong()
    if not ctypes.windll.user32.GetWindowDisplayAffinity(ctypes.c_void_p(hwnd),ctypes.byref(affinity)) or affinity.value:
        raise PermissionError("Window has capture protection")
    _,_,width,height = win32gui.GetClientRect(hwnd)
    if min(width,height)<=0 or width*height>24000000:
        raise ValueError("Invalid client size")
    with ExitStack() as stack:
        dc = win32gui.GetDC(hwnd)
        stack.callback(win32gui.ReleaseDC,hwnd,dc)
        source = win32ui.CreateDCFromHandle(dc)
        memory = source.CreateCompatibleDC()
        stack.callback(memory.DeleteDC)
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(source,width,height)
        stack.callback(win32gui.DeleteObject,bmp.GetHandle())
        old = memory.SelectObject(bmp)
        stack.callback(memory.SelectObject,old)
        memory.FillSolidRect((0,0,width,height),0)
        # Reject unresponsive targets before synchronous PW_CLIENTONLY capture.
        win32gui.SendMessageTimeout(hwnd,0,0,0,2,500)
        if not ctypes.windll.user32.PrintWindow(ctypes.c_void_p(hwnd),ctypes.c_void_p(memory.GetSafeHdc()),1):
            raise RuntimeError("Client capture unavailable")
        if win32gui.GetForegroundWindow()!=hwnd:
            raise RuntimeError("Window changed during client capture")
        image = Image.frombytes("RGB",(width,height),bmp.GetBitmapBits(True),"raw","BGRX")
        if image.convert("L").getextrema() in ((0,0),(255,255)):
            raise RuntimeError("No readable client pixels")
        return image


def words(image):
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                           str(resource("core", "omni_ocr.ps1"))],
                          input=base64.b64encode(png(image)), capture_output=True, timeout=9,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise RuntimeError("Local Windows OCR unavailable: " +
                           proc.stderr.decode("utf8", "replace").splitlines()[0][:130])
    return [(r["text"], tuple(round(r[k]) for k in "xywh")) for r in json.loads(proc.stdout)][:500]


def shapes(image):
    """Geometric candidates only. A contour is never proof of a clickable control."""
    import cv2
    import numpy as np
    edges = cv2.Canny(np.array(image.convert("L")), 65, 170)
    edges = cv2.morphologyEx(edges,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    seen = set()
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 15 <= h <= 120 and 15 <= w <= 420 and abs(cv2.contourArea(contour)) > w*h*.45:
            key = x//5, y//5, w//5, h//5
            if key not in seen:
                seen.add(key)
                yield x, y, w, h
                if len(seen) >= 80:
                    break
