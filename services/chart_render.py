"""
Trader Pro — draws a daily price chart as a PNG for LongCat-2.5's vision, with no plotting library
(numpy + zlib only, so nothing extra has to be installed).

Layout (960 x 540): candles for the last ~120 sessions, 20/50/200-day averages, volume bars underneath.
Colours: green up candles, red down candles, blue 20-day, amber 50-day, grey 200-day.
"""

from __future__ import annotations

import base64
import struct
import zlib
from typing import List, Sequence

import numpy as np

W, H = 960, 540
PRICE_H, VOL_TOP = 400, 420
BG, GRID = (255, 255, 255), (232, 236, 240)
UP, DOWN = (11, 122, 94), (191, 58, 43)
SMA_COL = {20: (37, 71, 208), 50: (154, 106, 11), 200: (120, 128, 140)}


def _png(img: np.ndarray) -> bytes:
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(img.shape[0]))
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", img.shape[1], img.shape[0], 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _line(img: np.ndarray, x0: int, y0: int, x1: int, y1: int, col, w: int = 1) -> None:
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    xs = np.linspace(x0, x1, n + 1).round().astype(int)
    ys = np.linspace(y0, y1, n + 1).round().astype(int)
    for dx in range(-(w // 2), w - w // 2):
        ok = (xs + dx >= 0) & (xs + dx < W) & (ys >= 0) & (ys < H)
        img[ys[ok], xs[ok] + dx] = col


def render(o: Sequence[float], h: Sequence[float], l: Sequence[float], c: Sequence[float], v: Sequence[float],
           sessions: int = 120) -> bytes:
    o, h, l, c, v = (np.asarray(a, float) for a in (o, h, l, c, v))
    full_c = c.copy()
    n = min(sessions, len(c))
    o, h, l, c, v = o[-n:], h[-n:], l[-n:], c[-n:], v[-n:]
    img = np.full((H, W, 3), BG, np.uint8)
    lo, hi = float(np.nanmin(l)), float(np.nanmax(h))
    pad = (hi - lo) * 0.05 or 1.0
    lo, hi = lo - pad, hi + pad
    y = lambda p: int(round(10 + (hi - p) / (hi - lo) * (PRICE_H - 20)))  # noqa: E731
    step = (W - 20) / n
    x = lambda i: int(round(10 + (i + 0.5) * step))  # noqa: E731
    for g in np.linspace(lo, hi, 6):
        img[y(g), :] = GRID
    img[VOL_TOP - 8, :] = GRID
    for period, col in SMA_COL.items():
        if len(full_c) >= period:
            sma = np.convolve(full_c, np.ones(period) / period, mode="valid")[-n:]
            off = n - len(sma)
            for i in range(1, len(sma)):
                _line(img, x(off + i - 1), y(sma[i - 1]), x(off + i), y(sma[i]), col, 2)
    bw = max(1, int(step * 0.6))
    vmax = float(np.nanmax(v)) or 1.0
    for i in range(n):
        col = UP if c[i] >= o[i] else DOWN
        cx = x(i)
        _line(img, cx, y(h[i]), cx, y(l[i]), col)
        top, bot = sorted((y(o[i]), y(c[i])))
        img[top:max(bot, top + 1) + 1, max(0, cx - bw // 2):min(W, cx + bw // 2 + 1)] = col
        vh = int((v[i] / vmax) * (H - VOL_TOP - 10))
        img[H - 10 - vh:H - 10, max(0, cx - bw // 2):min(W, cx + bw // 2 + 1)] = col
    return _png(img)


def render_b64(candles: List) -> str:
    """candles: provider OHLCV objects (open/high/low/close/volume)."""
    return base64.b64encode(render([b.open for b in candles], [b.high for b in candles], [b.low for b in candles],
                                   [b.close for b in candles], [b.volume or 0 for b in candles])).decode()
