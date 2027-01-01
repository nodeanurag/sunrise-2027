
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import time
import wave
import zlib
from dataclasses import dataclass, field, replace
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:
    sys.exit("This needs numpy and pillow. Install them with:  python3 -m pip install numpy pillow imageio-ffmpeg")


# ====================================================================================================================
# 1. WHAT YOU CAN CHANGE
# ====================================================================================================================
PALETTE = "reel"                                   # "reel" as posted, "rose" a pink dawn, "mint" a green one


@dataclass(frozen=True)
class Hour:
    """The colours of one time of day."""
    sky: tuple               # from the horizon (first) to the top of the picture (last)
    at: tuple                # where each of them sits, 0 the horizon, 1 the top
    sun_top: str             # upper edge of the sun
    sun_low: str             # and its lower edge
    glow: str                # the light round the sun
    lit: str                 # sunlight on a cloud
    above: str               # shade on the top of a cloud
    below: str               # and on its underside
    shape: str               # the dark things: numbers, people, hill
    deep: str                # the water itself, where it mirrors nothing
    high: str = "#ffffff"    # tint of the highest clouds
    glow_k: float = 1.0      # how strong the glow is
    lit_k: float = 1.0       # how bright the clouds are
    cover: float = 1.0       # how many clouds: 0 a clear sky, 1 a full one
    stars: float = 0.0       # 1 stars, 0 none
    path: str = "#ffa040"    # the sun's path on the water
    ember: str = "#ff3b2e"   # clouds while the sun is just under the horizon


# seconds 0 to 1.8 and 9 to 11
SUNSET = Hour(sky=("#ffb03e", "#ff7f38", "#ee4f5c", "#c4357a", "#7a2a82", "#371f6b"), at=(0, .12, .3, .52, .78, 1),
              sun_top="#fff3c4", sun_low="#ff8a1e", glow="#ff8f35", lit="#ff8640", above="#2a1452", below="#3c1550",
              shape="#160a2e", deep="#3a1550", lit_k=1.65, high="#ffa8c4", path="#ffa23a", ember="#ff3b2e")
# seconds 1.8 to 2.9
NIGHT = Hour(sky=("#3b4c8c", "#2c3b7c", "#1f2d68", "#172155", "#101742", "#080d2a"), at=(0, .12, .3, .52, .78, 1),
             sun_top="#ff9a50", sun_low="#ff5a2a", glow="#7a4a80", lit="#3a3f78", above="#1a2250", below="#141a40",
             shape="#080a1c", deep="#0a1230", glow_k=0.0, lit_k=0.3, stars=1.0, path="#e8683a", ember="#ff5a50")
# seconds 2.9 to 9, the part in full colour
MORNING = Hour(sky=("#ffb24a", "#ff8c5e", "#eb829f", "#8db4ea", "#3a84dc", "#1a54ac"), at=(0, .11, .26, .47, .73, 1),
               sun_top="#fffbe6", sun_low="#ff8c12", glow="#ffd074", lit="#ffd9a0", above="#6b98d8", below="#9678bc",
               shape="#171140", deep="#0f5c92", glow_k=0.28, lit_k=0.9, cover=0.88, path="#ffc045", ember="#ff7d92",
               high="#ffe4d2")

# replace(MORNING, sky=..., glow=...) is MORNING with only those colours changed: the way to make a palette of your own
PALETTES = {
    "reel": (SUNSET, NIGHT, MORNING),
    "rose": (replace(SUNSET, sky=("#ffb49a", "#ff7f8e", "#e8508a", "#b03a92", "#6a2c8c", "#2f1d63"), lit="#ff7f90", glow="#ff8a80", path="#ff9c90"),
             NIGHT,
             replace(MORNING, sky=("#ffb58a", "#fb9a98", "#ee8fb4", "#d79ad6", "#a88fe0", "#7470cf"), lit="#ffdcdc", above="#a58fd6",
                     below="#a778b4", shape="#3a1048", deep="#6a4aa0", path="#ffd0a0", glow="#ffc0a0")),
    "mint": (replace(SUNSET, sky=("#ffd257", "#f79a45", "#d9665a", "#8a4a7c", "#3f3f7c", "#152c56"), lit="#ffa04a", glow="#ffb040"),
             NIGHT,
             replace(MORNING, sky=("#f6cf6a", "#efc987", "#c9d6a4", "#8fd0bd", "#4fb3b0", "#1f8492"), lit="#fff0c4", above="#78bdb8",
                     below="#7fa39a", shape="#0c2f3a", deep="#12707a", path="#ffe07a", glow="#ffe08a")),
    "aurora": (replace(SUNSET, sky=("#ffb478", "#f06a72", "#b0488e", "#5b3b8c", "#263a72", "#0f1e44"), lit="#ff9678", glow="#ff9c6e",
                       high="#9ee8d8", deep="#20204a", path="#ffb070"),
               replace(NIGHT, sky=("#204068", "#183358", "#122648", "#0e1d3b", "#09142e", "#060d20"), glow="#489888", lit="#2a6868"),
               replace(MORNING, sky=("#ffd29c", "#f4a8b0", "#c2b8e0", "#76cbb8", "#3a98a8", "#1a5c88"), lit="#fff0d8", above="#68b0b8",
                       below="#6a6e9c", shape="#10183a", deep="#144e78", path="#ffe090", glow="#ffd696")),
}


@dataclass(frozen=True)
class Look:
    """Every setting of the picture; each line says what changes on the screen."""
    # what is written
    year_from: str = "2026"                        # the year that sets
    year_to: str = "2027"                          # the year that rises: as long as the other, with a 0 in the same place
    message: str = "happy new year"                # the words in the morning sky; they fill the width of the year
    biggest: float = 96.0                          # tallest type for the words, px: short words stop growing here
    ink: str = "#1c1446"                           # colour of those words
    words: tuple = ("sunset", "night", "sunrise", "sea", "together", "you", "me", "sun")   # small letters: 3 skies, water, hill, the two, the sun
    # colours
    sunset: Hour = PALETTES[PALETTE][0]
    night: Hour = PALETTES[PALETTE][1]
    morning: Hour = PALETTES[PALETTE][2]
    pace: float = 1.0                              # speed of the whole film
    # who is there
    people: bool = True                            # the two on the hill
    tall: float = 0.095                            # their height, share of the frame
    slit: float = 1.6                              # light left open between the two while they lean
    birds: bool = True                             # the flock between the words and the year
    # the year
    size: float = 216.0                            # height of the digits and width of the sun, px
    left: float = 0.105                            # where the year begins, share of the width
    sink: tuple = (1.00, 1.90)                     # seconds in which the old digits go under
    rise: tuple = (1.93, 2.53)                     # and the new ones come up, in the dark
    # water and air
    calm: float = 0.10                             # how blurred the digits are in the water, 1: as the rest
    wind: float = 0.022                            # how fast the clouds go
    # letters over the colours
    cols: int = 160                                # letters across the picture: 120 larger ones, 200 finer ones
    hush: float = 0.40                             # how much paler the letters get while the sun goes down
    fill: float = 0.80                             # brightness of the ground behind the letters
    cloud: str = "#ffe6df"                         # hue of the ground under the letters on a white cloud
    cloud_by: float = 0.28                         # how far that ground goes down: more, and the letters stand out more
    sun_ground: str = "#ffffff"                    # tint of the sun
    sun_k: float = 1.04                            # brightness of the sun
    sun_ink: str = "#ffc890"                       # the word on the sun: this shade of what is under it
    # the world of signs, before the colour comes
    sky_signs: str = " .:-=+*"                     # sky, from dark to bright (keep the . and the +, the stars use them)
    sea_signs: str = " .-~=≈"                      # water, from dark to bright
    sun_sign: str = "@"                            # what the sun is made of
    cell: tuple = (13.5, 24.0)                     # one sign, px across and down
    color_from: float = 2.75                       # the colour leaves the sun; it fills the picture at 4.2 s
    color_back: tuple = (9.0, 10.75)               # and goes back into the sun between these
    spread: float = 1.7                            # how the colour runs: 1 evenly, more: slow at first, fast at the end
    rough: float = 150.0                           # how torn its edge is, px
    edge: float = 70.0                             # how wide the edge is, px: every cell flares, fills, is done
    words_from: float = 3.68                       # the first letter of the message
    hold: float = 0.30                             # how far past a step the light must go before a sign changes (no flicker)
    # polish & output options
    sun_halo: float = 0.28                         # extra warm atmospheric corona around the sun disc
    mist: float = 0.11                             # subtle warm horizon haze separating sea and hill
    glitter_bloom: float = 0.30                    # soft golden shimmer glow on the sun's path on water
    wind_sway: float = 1.0                         # gentle loop-synced breeze across the hill grass (0 = still)
    wipe_tint: str = "#ffd28a"                     # warm golden frontier glow during the ASCII->colour transition
    vignette: float = 0.14                         # subtle edge darkening (0..0.4) to focus the eye on the sun
    bloom: float = 0.24                            # soft cinematic halation around sun, clouds and glitter (0 = off)
    audio: bool = True                             # procedural ambient stereo soundtrack when writing MP4

    @property
    def hours(self):
        return self.sunset, self.night, self.morning


LOOK = Look()


# ====================================================================================================================
# 2. WHEN THINGS HAPPEN: t is the second, 0 to 11, and the last frame runs into the first
# ====================================================================================================================
LOOP, PLACE = 11.0, 4.20                           # seconds of the loop; the new sun stands in its 0


def ease(t, a, b):
    x = np.clip((t - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def sun_up(t):
    if t > 9:
        t -= LOOP
    if t < 2.3:
        return 1.04 - 1.34 * ease(t, -.35, 2.75)
    rise = 1.25 * ease(t, 2.3, 4.3)
    return rise - .25 + .04 * ease(t, 4, 9)


def evening(t, up):
    late = .7 * (1 - up)
    fade = 1 - ease(t, .2 + late, 1.6 + late)
    return fade + ease(t, 9, 10.9)


def morning(t, up):
    dawn = ease(t, 2.1 + .8 * up, 3.1 + .9 * up)
    return dawn - ease(t, 9, 10.9)


def night(t, up):
    return 1 - evening(t, up) - morning(t, up)


def zero(text):
    return text.index("0")


def lean(t):
    return ease(t, 5.0, 6.3) - ease(t, 9, 10.6)


def message(t, k):
    on = ease(t, 3.3 + .035 * k, 3.7 + .035 * k)
    return on - ease(t, 9, 9.7)


def path_reach(t):                                # how far the sun's path comes toward us
    return 1 if t < 2.3 else .55 + .45 * ease(t, 4, 5.2)


# ====================================================================================================================
# 3. SMALL TOOLS: numbers from a seed, blur, colour, type
# ====================================================================================================================
W, H, FPS = 1080, 1920, 30                         # the picture is thought of as a 9:16 frame ...
SHOWN = 1350                                       # ... and these upper rows of it are drawn: 4:5
FRAMES = round(LOOP * FPS)
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
EXPOSURE, HUE_KEEP = 1.24, 0.7


def key_seed(seed: int, *keys: object) -> int:
    """Stable 64-bit integer from a seed and any repr-able keys (platform independent)."""
    text = repr((int(seed),) + tuple(keys)).encode()
    return int.from_bytes(hashlib.blake2b(text, digest_size=8).digest(), "little")


def rng(seed: int, *keys: object) -> np.random.Generator:
    """Independent generator per (seed, key). Use a new key per geometric part."""
    return np.random.Generator(np.random.PCG64(key_seed(seed, *keys)))


def _mix32(x: np.ndarray) -> np.ndarray:
    # lowbias32 integer hash (public domain, C. Wellons)
    x = x.astype(np.uint32)
    x ^= x >> np.uint32(16)
    x *= np.uint32(0x7FEB352D)
    x ^= x >> np.uint32(15)
    x *= np.uint32(0x846CA68B)
    x ^= x >> np.uint32(16)
    return x


def hash01(ix: np.ndarray, iy: np.ndarray, seed: int = 0) -> np.ndarray:
    """Fixed per-cell noise in [0, 1). Same cell -> same value every frame (no flicker)."""
    s = np.uint32(key_seed(seed, "hash01") & 0xFFFFFFFF)
    with np.errstate(over="ignore"):
        h = _mix32(np.asarray(ix, np.uint32) * np.uint32(0x9E3779B1) ^ s)
        h = _mix32(h ^ (np.asarray(iy, np.uint32) * np.uint32(0x85EBCA77)))
    return (h >> np.uint32(8)).astype(np.float32) / np.float32(1 << 24)


def _box_blur(img: np.ndarray, r: int) -> np.ndarray:
    """Separable box blur via cumulative sums (edge-clamped). Three passes ~ Gaussian."""
    if r < 1:
        return img
    for axis in (0, 1):
        pad = [(0, 0)] * img.ndim
        pad[axis] = (r + 1, r)
        p = np.pad(img, pad, mode="edge")
        c = np.cumsum(p, axis=axis, dtype=np.float64)
        n = img.shape[axis]
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        img = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return img


def gaussianish(img: np.ndarray, r: int) -> np.ndarray:
    for _ in range(3):
        img = _box_blur(img, r)
    return img


def _shoulder(x: np.ndarray, knee: float = 0.75) -> np.ndarray:
    over = np.maximum(x - knee, 0)
    return np.where(x > knee, knee + (1 - knee) * (1 - np.exp(-over / (1 - knee))), x)


def tone(img: np.ndarray, exposure: float = 1.0, hue_keep: float = 0.0) -> np.ndarray:
    """Linear HDR -> sRGB uint8. Soft shoulder keeps highlights from clipping to flat white.

    hue_keep (0..1): the shoulder is per channel by default, so a bright saturated light (a gold
    bulb and its bloom) has its strong channel squeezed while the weak ones catch up: it turns
    white. hue_keep = 1 applies the shoulder to the max channel and scales all three by the same
    factor (hue and saturation kept); in between blends the two (a hot core can still whiten a
    little). 0 = the old curve, bit for bit."""
    x = np.maximum(img * exposure, 0)
    per = _shoulder(x)
    if hue_keep > 0:
        m = x.max(axis=-1, keepdims=True)
        same = x * (_shoulder(m) / np.maximum(m, 1e-9))
        x = per + hue_keep * (same - per)
    else:
        x = per
    srgb = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    h, w = srgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    dith = (hash01(xx, yy, 0) - 0.5)[..., None] / 255.0  # fixed, not per frame
    return np.clip(np.round((srgb + dith) * 255), 0, 255).astype(np.uint8)


def pchip(x, xs, ys):
    """Monotone cubic through (xs, ys) (Fritsch-Carlson): smooth in phase, no overshoot."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    h = np.diff(xs)
    d = np.diff(ys, axis=0) / h.reshape((-1,) + (1,) * (ys.ndim - 1))
    m = np.zeros_like(ys)
    m[1:-1] = np.where(d[:-1] * d[1:] > 0, 2 / (1 / np.where(d[:-1] == 0, 1, d[:-1]) + 1 / np.where(d[1:] == 0, 1, d[1:])), 0)
    m[0], m[-1] = d[0], d[-1]
    i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(h) - 1))
    t = (x - xs[i]) / h[i]
    h00, h10, h01, h11 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t, -2 * t**3 + 3 * t**2, t**3 - t**2
    return h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i + 1]


@lru_cache(maxsize=8)
def type_face(heavy: bool, size: float):
    """The code font packed in at the end of this file."""
    return ImageFont.truetype(io.BytesIO(zlib.decompress(base64.b85decode(HEAVY if heavy else BOLD))), size)


@lru_cache(maxsize=32)
def glyph_masks(chars: str, cell_w: int, cell_h: int, heavy: bool = False) -> np.ndarray:
    """(len(chars), cell_h, cell_w): every character in the middle of its cell, 0..1."""
    font = type_face(heavy, max(1, round(cell_w / 0.6)))                      # a letter of this font is 0.6 em wide
    ascent, descent = font.getmetrics()
    masks = np.zeros((len(chars), cell_h, cell_w), np.float32)
    for i, ch in enumerate(chars):
        if ch != " ":
            img = Image.new("L", (cell_w, cell_h), 0)
            ImageDraw.Draw(img).text((cell_w / 2, (cell_h - (ascent + descent)) / 2 + ascent), ch, fill=255, font=font, anchor="ms")
            masks[i] = np.asarray(img, np.float32) / 255.0
    return masks


# ====================================================================================================================
# 4. SKY, CLOUDS AND SEA
# ====================================================================================================================
def linear(hexes) -> np.ndarray:
    """'#rrggbb' or a list of them -> linear light."""
    one = isinstance(hexes, str)
    v = np.array([[int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in ([hexes] if one else hexes)])
    v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)
    return v[0] if one else v


@lru_cache(maxsize=64)
def _table(sky: tuple, at: tuple) -> np.ndarray:
    c = linear(list(sky)).astype(float) ** (1 / 2.2)
    return np.array([pchip(u, at, c) for u in np.linspace(0, 1, 513)], np.float32)


def sky_colour(hour: Hour, up: np.ndarray) -> np.ndarray:
    """(..., 3) linear colour at heights `up`; smooth between the stops (mixed as the eye sees, not as light)."""
    table = _table(hour.sky, hour.at)
    x = np.clip(up, 0, 1) * 512
    i = np.minimum(x.astype(int), 511)
    f = (x - i)[..., None].astype(np.float32)
    return np.clip(table[i] * (1 - f) + table[i + 1] * f, 0, None) ** 2.2


def tint(name: str, hours, weights) -> np.ndarray:
    """A colour (or number) of several hours mixed by weights that add up to 1."""
    vals = [getattr(h, name) for h in hours]
    if isinstance(vals[0], str):
        g = sum(w * linear(v) ** (1 / 2.2) for w, v in zip(weights, vals))
        return (g ** 2.2).astype(np.float32)
    return float(sum(w * v for w, v in zip(weights, vals)))


def halo(dx, dy, radius, tight=1.1, wide=4.5, flat=1.0) -> tuple:
    """Two rings of light round a disc at distance (dx, dy) from its centre: (tight, wide), 1 at the edge of the disc."""
    d = np.maximum(np.sqrt(dx ** 2 + (dy * flat) ** 2) / radius - 1, 0)
    return np.exp(-d / tight), np.exp(-d / wide)


def shoulder(x, white=0.45) -> np.ndarray:
    """Bright light rolls off instead of clipping; very bright light turns pale (white: how much)."""
    m = x.max(-1, keepdims=True)
    roll = lambda v: np.where(v < 0.7, v, 0.7 + 0.3 * (1 - np.exp(-(v - 0.7) / 0.3)))
    same = x * roll(m) / np.maximum(m, 1e-6)
    pale = roll(x)
    return same + white * (pale - same)


TILE = 96                                                                   # the noise tile, voxels a side


def _worley(freq: int, seed: int, n: int = TILE) -> np.ndarray:
    """1 at the cell points, 0 far from them; tiles."""
    r = np.random.default_rng(seed)
    pts = r.random((freq, freq, freq, 3)).astype(np.float32)
    g = (np.arange(n, dtype=np.float32) + 0.5) * freq / n
    c = np.floor(g).astype(int)
    f = g - c
    best = np.full((n, n, n), 9.0, np.float32)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                p = pts[np.ix_((c + dx) % freq, (c + dy) % freq, (c + dz) % freq)]
                d = ((p[..., 0] + dx - f[:, None, None]) ** 2 + (p[..., 1] + dy - f[None, :, None]) ** 2
                     + (p[..., 2] + dz - f[None, None, :]) ** 2)
                np.minimum(best, d, out=best)
    return np.clip(1 - np.sqrt(best), 0, 1)


def _smooth(power: float, low: float, seed: int, n: int = TILE) -> np.ndarray:
    """Tiling cloud-like noise from its spectrum, 0..1 by rank-free scaling."""
    r = np.random.default_rng(seed)
    k = np.fft.fftfreq(n) * n
    kz = np.fft.rfftfreq(n) * n
    kk = np.sqrt(k[:, None, None] ** 2 + k[None, :, None] ** 2 + kz[None, None] ** 2)
    amp = np.where(kk >= low, np.maximum(kk, 1e-6) ** -power, 0)
    f = np.fft.rfftn(r.standard_normal((n, n, n))) * amp
    v = np.fft.irfftn(f, (n, n, n), axes=(0, 1, 2))
    return np.clip(0.5 + v / v.std() * 0.18, 0, 1).astype(np.float32)


@lru_cache(maxsize=2)
def tiles(seed: int = 3) -> tuple:
    """(body, puffs): the large shapes and the small cauliflower ones, (TILE, TILE, TILE) each."""
    puffs = 0.6 * _worley(6, seed + 1) + 0.28 * _worley(12, seed + 2) + 0.12 * _worley(24, seed + 3)
    body = 0.62 * _smooth(2.7, 2, seed) + 0.38 * _worley(4, seed + 4)
    return body.astype(np.float32), puffs.astype(np.float32)


@lru_cache(maxsize=2)
def _flat(seed: int = 3) -> tuple:
    return tuple(t.ravel() for t in tiles(seed))


def read(flat: np.ndarray, x, y, z, n: int = TILE) -> np.ndarray:
    """Trilinear read of a tiling cube at positions in tiles (1 = once through)."""
    cx, cy, cz = (np.asarray(c, np.float32) * n for c in (x, y, z))
    ix, iy, iz = (np.floor(c).astype(np.int32) for c in (cx, cy, cz))
    fx, fy, fz = cx - ix, cy - iy, cz - iz
    x0, y0, z0 = ix % n * (n * n), iy % n * n, iz % n
    x1, y1, z1 = (ix + 1) % n * (n * n), (iy + 1) % n * n, (iz + 1) % n
    a, b = x0 + y0, x0 + y1
    c, d = x1 + y0, x1 + y1
    gz = 1 - fz
    out = ((flat[a + z0] * gz + flat[a + z1] * fz) * (1 - fy) + (flat[b + z0] * gz + flat[b + z1] * fz) * fy) * (1 - fx)
    return out + ((flat[c + z0] * gz + flat[c + z1] * fz) * (1 - fy) + (flat[d + z0] * gz + flat[d + z1] * fz) * fy) * fx


class Air:
    """A layer of cloud. cover(az, el) -> 0..1 says how much of the sky may be cloud there (a composition on the
    screen); drift moves the noise sideways, in tiles."""

    def __init__(self, cover, base=1.0, thick=0.8, scale=0.16, thin=10.0, drift=0.0, seed=3, wide=0.62):
        self.cover, self.base, self.thick, self.scale = cover, base, thick, scale
        self.thin, self.drift, self.seed, self.wide = thin, drift, seed, wide

    def density(self, x, y, z, fine=True):
        body, puffs = _flat(self.seed)
        h = (y - self.base) / self.thick
        z_ = np.maximum(z, 0.1)
        cov = self.cover(x / z_, y / z_)
        s = self.scale
        b = read(body, x * s * self.wide + self.drift, y * s * 1.1, z * s)
        prof = np.clip(h / 0.16, 0, 1) * np.clip((1 - h) / 0.62, 0, 1)
        d = b * 1.05 + 0.34 * prof - 1.34 + cov * 0.86                          # cover 0: none, 1: closed
        if fine:
            p = read(puffs, x * s * 2.3 + self.drift * 3, y * s * 2.6, z * s * 2.3)
            d = d - (1 - p) * 0.26 + 0.13
        return np.clip(d, 0, 0.34) * (prof > 0)


def march(air: Air, az, el, sun, lit, above, below, haze, steps=34, light_steps=5, reach=1.5, far=20.0, jitter=None):
    """Clouds along the rays (az, el), 1D arrays. sun: a point (x, y, z), low and far; lit: colour of its light,
    one or one per ray.
    above / below: light of the open sky on tops and undersides. haze(az, el) -> colour the distance fades into.
    Returns (colour already multiplied by its cover, how much of the sky behind still shows)."""
    az, el = np.asarray(az, np.float32), np.maximum(np.asarray(el, np.float32), 1e-3)
    z0, z1 = np.minimum(air.base / el, far), np.minimum((air.base + air.thick) / el, far * 1.25)
    dz = (z1 - z0) / steps
    length = np.sqrt(1 + az ** 2 + el ** 2)
    out, trans = np.zeros(az.shape + (3,), np.float32), np.ones(az.shape, np.float32)
    dist = np.zeros_like(trans)
    off = np.full(az.shape, 0.5, np.float32) if jitter is None else jitter
    sun, lit, above, below = (np.asarray(v, np.float32) for v in (sun, lit, above, below))
    for i in range(steps):
        z = z0 + (i + off) * dz
        live = np.nonzero((trans > 0.02) & (dz > 0))[0]
        if not len(live):
            break
        zz = z[live]
        x, y = az[live] * zz, el[live] * zz
        d = air.density(x, y, zz)
        on = d > 1e-3
        if not on.any():
            continue
        k, d, x, y, zz = live[on], d[on], x[on], y[on], zz[on]
        to = sun - np.stack([x, y, zz], -1)
        to /= np.linalg.norm(to, axis=-1, keepdims=True)
        tau = np.zeros_like(d)
        prev = 0.0
        for j in range(light_steps):                                            # longer and longer steps to the sun
            s = reach * ((j + 1) / light_steps) ** 1.7
            m = (s + prev) / 2
            tau += air.density(x + to[:, 0] * m, y + to[:, 1] * m, zz + to[:, 2] * m, fine=j < 2) * (s - prev)
            prev = s
        tau *= air.thin
        ray = np.stack([az[k], el[k], np.ones_like(d)], -1) / length[k][:, None]
        mu = (ray * to).sum(-1)
        g = 0.72
        ahead = (1 - g * g) / (1 + g * g - 2 * g * mu) ** 1.5 * 0.16               # looking into the light
        phase = 0.62 + np.minimum(ahead, 2.2)
        beam = np.exp(-tau) * 0.80 + np.exp(-tau * 0.22) * 0.20                    # light that found its way around
        silver = np.exp(-tau * 2.4)                                                # thin sun-facing edges glow
        powder = 1 - 0.45 * np.exp(-d * air.thin * 0.9)
        h = np.clip((y - air.base) / air.thick, 0, 1)[:, None]
        col = (lit[k] if lit.ndim == 2 else lit) * ((beam + 0.85 * silver) * phase * powder)[:, None] + below * (1 - h) + above * h
        a = 1 - np.exp(-d * air.thin * dz[k] * length[k])
        w = trans[k] * a
        out[k] += w[:, None] * col
        dist[k] += w * zz
        trans[k] *= 1 - a
    solid = 1 - trans
    mean = dist / np.maximum(solid, 1e-4)
    fog = 1 - np.exp(-np.maximum(mean - 2.0, 0) / (far * 0.55))
    return out * (1 - fog)[..., None] + haze(az, el) * (solid * fog)[..., None], trans


QUANTILES = np.array([-1.65, -0.95, -0.45, 0.0, 0.45, 0.95, 1.65], np.float32)      # a wave tips both ways


def wave_set(count=22, longest=2.6, shortest=0.10, steep=0.030, spread=0.42, seed=5):
    """(kx, kz, slope, phase, speed) per wave; z runs away from us. steep: slope of each wave."""
    r = np.random.default_rng(seed)
    lam = np.geomspace(longest, shortest, count) * r.uniform(0.88, 1.12, count)
    k = 2 * np.pi / lam
    a = r.normal(0, spread, count)                                       # 0: straight toward us
    return k * np.sin(a), k * np.cos(a), steep * r.uniform(0.7, 1.2, count), r.uniform(0, 2 * np.pi, count), np.sqrt(k)


@dataclass
class Sea:
    width: int
    rows: int
    focal: float                      # px per unit of slope, the same as the sky's
    centre: float                     # column straight ahead
    loop: float
    eye: float = 0.36                 # eye height, in the unit of the wave lengths
    pace: float = 1.1
    side: float = 0.9                 # how much a wave pushes the mirror picture sideways
    waves: tuple = field(default_factory=wave_set)

    def __post_init__(self):
        v, u = np.mgrid[0:self.rows, 0:self.width].astype(np.float32) + 0.5
        self.v, self.u = v, u
        self.down = v / self.focal
        z = self.eye / self.down
        x = (u - self.centre) / self.focal * z
        step_z = z * z / (self.eye * self.focal)                          # world size of one pixel, away and across
        step_x = z / self.focal
        self.parts, rough = [], np.zeros_like(v)
        for kx, kz, s, p, w in zip(*self.waves):
            seen = np.abs(kz) * step_z + np.abs(kx) * step_x               # radians of this wave in a pixel
            keep = np.exp(-(seen / 1.5) ** 2).astype(np.float32)
            rough += s * s * 0.5 * (1 - keep ** 2)
            turns = max(1, round(w * self.pace * self.loop / (2 * np.pi)))
            self.parts.append((kx / np.hypot(kx, kz), kz / np.hypot(kx, kz), s * keep,
                               (kx * x + kz * z + p).astype(np.float32), 2 * np.pi * turns / self.loop))
        self.rough = np.sqrt(rough)

    def slopes(self, t: float):
        """How the water tips at every pixel: (sideways, away)."""
        sx, sz = np.zeros_like(self.v), np.zeros_like(self.v)
        for ax, az, s, phase, w in self.parts:
            c = np.sin(phase + np.float32(w * t % (2 * np.pi)))
            c = c + 0.35 * np.cos(2 * phase + np.float32(2 * w * t % (4 * np.pi)))     # sharper crests
            sx += ax * s * c
            sz += az * s * c
        return sx, sz

    def mirror(self, layers, t: float, deep, clear=0.55, far_haze=None):
        """layers from back to front; a fourth value in a layer (1: as the rest) says how much of the blur of small waves
        it gets, so a shape can stay readable in the water. deep: colour of the water itself; clear: how much of it shows at our feet."""
        sx, sz = self.slopes(t)
        lift = 1 + 0.6 * np.clip(self.v / self.rows, 0, 1)
        out = 0
        col = self.u + self.side * self.focal * sx * np.minimum(self.down * 7, 1) * lift
        for q in QUANTILES:
            acc, up = None, {}
            for pic, cover, line, *blur in layers:
                b = blur[0] if blur else 1.0
                if b not in up:
                    el = self.down * 0.92 + 1.55 * sz + q * b * (self.rough * 1.35 + 0.004)
                    floor = 0.45 * self.down                                # no wave shows what is behind the horizon
                    up[b] = (floor + 0.5 * ((el - floor) + np.sqrt((el - floor) ** 2 + (0.35 * self.down) ** 2 + 1e-5))) * self.focal
                el = up[b]
                h, w = pic.shape[:2]
                y = np.clip(line - 1 - el, 0, h - 1.001)
                x = np.clip(col, 0, w - 1.001)
                iy, ix = y.astype(np.int32), x.astype(np.int32)
                fy, fx = (y - iy)[..., None], (x - ix)[..., None]
                i = iy * w + ix
                f = pic.reshape(-1, pic.shape[2])
                c = (f[i] * (1 - fx) + f[i + 1] * fx) * (1 - fy) + (f[i + w] * (1 - fx) + f[i + w + 1] * fx) * fy
                if cover is None:
                    acc = c
                else:
                    g = cover.ravel()
                    a = ((g[i][..., None] * (1 - fx) + g[i + 1][..., None] * fx) * (1 - fy)
                         + (g[i + w][..., None] * (1 - fx) + g[i + w + 1][..., None] * fx) * fy)
                    acc = acc * (1 - a) + c * a
            out = out + acc / len(QUANTILES)
        face = np.clip(self.down * 1.1 - 2.2 * sz, 0.0, 1)                     # tipped toward us: we look into it
        through = clear * (1 - np.exp(-face * 5.0))
        img = out * (1 - through)[..., None] + np.asarray(deep, np.float32) * through[..., None]
        if far_haze is not None:
            h = np.exp(-self.v / 5.0)[..., None] * 0.6
            img = img * (1 - h) + far_haze * h
        return img


def _step(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def glitter(u, v, half: float, t: float, loop: float, reach: float, spread: float = 0.13, pitch: float = 2.6,
            grow: float = 0.030, sparse: float = 0.62, seed: int = 0) -> np.ndarray:
    """0..1 per pixel. u: px sideways from the sun, v: px below the horizon (arrays; may be pushed about by waves).
    half: half the width of the sun where the sea cuts it; reach: how far down the path goes, px.
    pitch / grow: height of a row of strokes at the horizon and how fast rows grow; spread: how fast the path widens;
    sparse: how much of the light is missing at the far end of its reach."""
    out = np.zeros(np.broadcast(u, v).shape, np.float32)
    q = np.log1p(grow * np.maximum(v, 0)) / (grow * pitch)
    for k, off in enumerate((0.0, 0.5)):                                     # two sets of rows, half a row apart
        j = np.floor(q + off).astype(int)
        f = q + off - j - 0.5
        vj = np.maximum(np.expm1((j + 0.5 - off) * grow * pitch) / grow, 0)     # everything about a row is fixed in it
        far = np.clip(vj / max(reach, 1e-6), 0, 1.5)
        long = 9.0 + 0.30 * vj
        wide = 0.80 * half + spread * vj
        h = lambda i, n: hash01(i + 5000, j + 5000 * k, seed + n)
        zcol = np.zeros_like(j)
        x = u / long + h(zcol, 1) + 0.12 * np.sin(2 * np.pi * (t / loop * (1 + k) + h(zcol, 2)))
        i = np.floor(x).astype(int)
        fx = x - i - 0.5
        middle = (i + 0.5 - (x - u / long)) * long
        turns = 3 + np.floor(6 * h(i, 3))
        beat = 0.5 + 0.5 * np.sin(2 * np.pi * (turns * t / loop + h(i, 4)))
        want = (1 - sparse * _step(far / 0.7)) * np.exp(-(np.abs(middle) / np.maximum(wide, 1e-3)) ** 3) * (1 - _step((far - 0.75) / 0.35))
        on = _step((want - 0.75 * h(i, 5) - 0.30 * beat + 0.12) / 0.22) * _step(want / 0.08)
        size = 0.36 + 0.26 * h(i, 6)                                         # half length, in stroke places
        lens = np.clip(1 - (fx / np.minimum(size, 0.5)) ** 2, 0, 1)
        row = pitch * (1 + grow * np.maximum(v, 0))                           # px per row here
        ink = np.clip(((0.20 + 0.16 * h(i, 7)) * lens - np.abs(f)) * row + 0.35, 0, 1) * (lens > 0)
        out = np.maximum(out, (ink * on).astype(np.float32))
    return out


def soft(a: np.ndarray, r: int) -> np.ndarray:
    return gaussianish(np.pad(np.asarray(a, np.float32), 3 * r, mode="edge")[..., None], r)[3 * r:-3 * r, 3 * r:-3 * r, 0]


@lru_cache(maxsize=8)
def _grid_yx(h: int, w: int, offset: float = 0.0):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return (y + offset, x + offset) if offset else (y, x)


def edge_light(cover: np.ndarray, sun_xy, reach: float, width: int = 2, wrap: float = 0.25) -> np.ndarray:
    """0..1 per pixel: a band `width` px wide just inside the outline, on the side that faces the sun, fading with
    the distance to it (`reach` px). wrap: how far round the shape the light goes (0: only edges square to the sun)."""
    s = soft(cover, width)
    gy, gx = np.gradient(s)
    n = np.hypot(gx, gy)
    y, x = _grid_yx(cover.shape[0], cover.shape[1])
    dx, dy = sun_xy[0] - x, sun_xy[1] - y
    d = np.hypot(dx, dy)
    face = -(gx * dx + gy * dy) / np.maximum(n * d, 1e-6)
    face = np.clip((face + wrap) / (1 + wrap), 0, 1)
    band = np.clip(1.15 - (s - 0.5) / 0.42, 0, 1)                    # 1 at the outline, 0 well inside
    return cover * band * face * np.clip(n * width * 3.2, 0, 1) * np.exp(-d / reach)


def shafts(light: np.ndarray, sun_xy, steps: int = 28, length: float = 0.85) -> np.ndarray:
    """Streaks of light through gaps: every pixel averages `light` (2D) along the way to the sun."""
    h, w = light.shape
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    out, total = np.zeros_like(light), 0.0
    for i in range(steps):
        f = length * (i + 0.5) / steps
        yy = np.clip(y + (sun_xy[1] - y) * f, 0, h - 1).astype(int)
        xx = np.clip(x + (sun_xy[0] - x) * f, 0, w - 1).astype(int)
        k = 0.965 ** i
        out += light[yy, xx] * k
        total += k
    return out / total


# ====================================================================================================================
# 5. THE YEAR, THE PEOPLE, THE HILL, THE BIRDS
# ====================================================================================================================
WIDTH, WEIGHT = 0.66, 0.185
HALF_PEN = WEIGHT / 2
BOWL = WIDTH / 2 - HALF_PEN


def _arc(cx, cy, r, a0, a1, n=40, ry=None):
    a = np.radians(np.linspace(a0, a1, n))
    return np.stack([cx + r * np.cos(a), cy + (ry or r) * np.sin(a)], -1)


def _tangent(p, c, r, side):
    """Angle on the circle (c, r) where the line from p touches it."""
    d = np.subtract(p, c)
    return np.degrees(np.arctan2(d[1], d[0]) + side * np.arccos(r / np.hypot(*d)))


def _join(*parts):
    return np.concatenate([np.asarray(p, float).reshape(-1, 2) for p in parts])


def centre_line(ch: str) -> list:
    """The strokes of one digit, each an (n, 2) line."""
    m, top = WIDTH / 2, 1 - HALF_PEN
    ring = (m, HALF_PEN + BOWL)
    if ch == "0":
        return [_join(_arc(m, HALF_PEN + BOWL, BOWL, -180, 0), _arc(m, top - BOWL, BOWL, 0, 180), [(HALF_PEN, HALF_PEN + BOWL)])]
    if ch == "1":
        return [_join([(0.10, 0.80), (0.33, top), (0.33, -0.2)])]
    if ch == "2":
        c, foot = (m, top - BOWL), (HALF_PEN * 1.25, HALF_PEN)
        a = _tangent(foot, c, BOWL, +1)
        return [_join(_arc(*c, BOWL, 172, a), [foot, (WIDTH + 0.2, HALF_PEN)])]
    if ch == "3":
        r = BOWL * 0.90
        return [_join(_arc(m - 0.01, top - r, r, 160, -80)), _join(_arc(m, HALF_PEN + BOWL * 0.98, BOWL, 82, -160, ry=BOWL * 0.98))]
    if ch == "4":
        return [_join([(0.44, 1.2), (0.44, 1.0), (HALF_PEN, 0.30), (WIDTH + 0.2, 0.30)]), _join([(0.46, 0.62), (0.46, -0.2)])]
    if ch == "5":
        return [_join([(WIDTH - 0.06, top), (0.15, top), (0.115, 0.53)], _arc(m - 0.01, HALF_PEN + BOWL, BOWL, 128, -158))]
    if ch in "69":
        tip = (0.50, 1.10)
        a = _tangent(tip, ring, BOWL, +1)
        line = _join([tip], _arc(*ring, BOWL, a, a + 360, 80))
        return [line if ch == "6" else np.array([WIDTH, 1.0]) - line]
    if ch == "7":
        return [_join([(-0.2, top), (WIDTH - HALF_PEN * 1.15, top), (0.17, -0.12)])]
    if ch == "8":
        r = BOWL * 0.86
        return [_join(_arc(m, top - r, r, -90, 270, 60)), _join(_arc(m, HALF_PEN + BOWL * 0.98, BOWL, 90, 450, 60))]
    raise ValueError(f"not a digit: {ch!r}")


def digit(what, height: float, weight: float = WEIGHT) -> np.ndarray:
    """Cover 0..1 of a digit (a character or strokes) `height` px high; the box is WIDTH wide."""
    lines = centre_line(what) if isinstance(what, str) else what
    h, w = int(np.ceil(height)), int(np.ceil(height * WIDTH))
    y, x = np.mgrid[0:h, 0:w]
    p = np.stack([(x + 0.5) / height, 1 - (y + 0.5) / height], -1).astype(np.float32)
    d = np.full((h, w), 9.0, np.float32)
    for ln in lines:
        a, ab = ln[:-1].astype(np.float32), np.diff(ln, axis=0).astype(np.float32)
        ll = np.maximum((ab ** 2).sum(-1), 1e-9)
        for i in range(len(a)):
            q = p - a[i]
            t = np.clip((q @ ab[i]) / ll[i], 0, 1)
            np.minimum(d, np.hypot(q[..., 0] - t * ab[i, 0], q[..., 1] - t * ab[i, 1]), out=d)
    return np.clip((weight / 2 - d) * height + 0.5, 0, 1)


OUTER = [(-.054, .800), (-.062, .748), (-.104, .712), (-.166, .680), (-.212, .624), (-.240, .545), (-.264, .455),
         (-.276, .375), (-.262, .312), (-.232, .262), (-.222, .200), (-.226, .110), (-.228, .030), (-.228, -.06), (-.228, -.20)]
INNER = [(-.054, .800), (-.062, .748), (-.104, .712), (-.156, .676), (-.190, .612), (-.196, .520), (-.196, .420),
         (-.200, .330), (-.206, .240), (-.216, .150), (-.222, .060), (-.222, -.06), (-.222, -.20)]


def _curve(points, n=8, closed=True):
    p = np.asarray(points, float)
    a, b, c, d = (np.roll(p, k, 0) for k in (1, 0, -1, -2))
    u = np.linspace(0, 1, n, endpoint=False)[None, :, None]
    q = 0.5 * (2 * b[:, None] + (c - a)[:, None] * u + (2 * a - 5 * b + 4 * c - d)[:, None] * u ** 2
               + (3 * b - a - 3 * c + d)[:, None] * u ** 3)
    return q.reshape(-1, 2)


def _bend(p, tilt, neck):
    """The seat stays; the back leans (degrees, + to the right) more and more upward, the head on top of that."""
    p = np.asarray(p, float)
    h = np.clip(p[:, 1] / 0.72, 0, 1)
    a = np.radians(tilt) * h ** 1.4 * 0.5                                  # chord angle of an even bend
    x = p[:, 0] * np.cos(2 * a) + p[:, 1] * np.sin(a)
    y = p[:, 1] * np.cos(a) - p[:, 0] * np.sin(2 * a)
    top = np.radians(tilt)
    nx, ny = 0.74 * np.sin(top / 2), 0.74 * np.cos(top / 2)                # where the neck begins
    k = np.clip((p[:, 1] - 0.70) / 0.12, 0, 1)
    b = np.radians(neck)
    dx, dy = x - nx, y - ny
    return np.stack([x + k * (dx * np.cos(b) + dy * np.sin(b) - dx), y + k * (dy * np.cos(b) - dx * np.sin(b) - dy)], -1)


def _head(wide=.104, tall=.122, at=.872, part=0.0):
    """Hair and head in one soft shape: fullest at the ears, gathered at the nape. part: hair falling to one side."""
    a = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    x, y = np.sin(a), np.cos(a)
    nape = 1 - 0.30 * np.clip(-y - 0.15, 0, 1) ** 1.2
    tuft = 1 + 0.030 * np.sin(5 * a + 0.6) * (y > -0.2) + part * np.sin(a) * np.clip(y, 0, 1)
    return np.stack([wide * x * nape * tuft, at + tall * y * tuft], -1)


def person(kind: str, tilt: float, neck: float) -> list:
    """Outlines (n, 2) of one seated person seen from behind."""
    mirror = np.array([-1, 1])
    if kind == "left":
        side, other, head = np.array(OUTER), np.array(INNER) * mirror, _head()
    else:
        side, other, head = np.array(INNER), np.array(OUTER) * mirror, _head(.112, .128, .862, 0.04)
    body = np.concatenate([side, other[::-1]])
    return [_bend(_curve(body), tilt, 0), _bend(head, tilt, neck)]


def draw_fine(shapes, x, y, height, width, rows, ss) -> np.ndarray:
    im = Image.new("L", (width * ss, rows * ss), 0)
    d = ImageDraw.Draw(im)
    for s in shapes:
        d.polygon([((x + px * height) * ss, (y - py * height) * ss) for px, py in s], fill=255)
    return np.asarray(im)


def draw(shapes, x, y, height, width, rows, ss=4) -> np.ndarray:
    im = Image.fromarray(draw_fine(shapes, x, y, height, width, rows, ss))
    return np.asarray(im.resize((width, rows), Image.BOX), np.float32) / 255


def pair(x, y, height, lean, width, rows, slit=0.0) -> np.ndarray:
    """Two people side by side round x, sitting at y. lean 0..1: the right one's head goes to the other's shoulder.
    slit: px of light left open between them while they lean, along the right one's outline."""
    gap = (0.202 - 0.010 * lean) * height
    a = draw(person("left", 1.5, -3.0 * lean), x - gap, y, height, width, rows)
    right, tall_b = person("right", -1.5 - 17.0 * lean, -26.0 * lean), height * (0.925 - 0.090 * lean)
    b = draw(right, x + gap, y, tall_b, width, rows)
    both = np.maximum(a, b)
    if lean <= 0:
        return both
    im = Image.fromarray(np.round(both * 255).astype(np.uint8))                # leaning, no pinhole of light between them
    shut = np.asarray(im.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)), np.float32) / 255
    low = np.clip((np.arange(rows) - (y - 0.70 * height)) / 3, 0, 1)[:, None]    # from the shoulders down; the heads stay two
    both = np.maximum(both, shut * low * min(1.0, lean / 0.6))
    if slit <= 0:
        return both
    ss = 4                                                                     # a line of even width needs a finer picture
    fine = draw_fine(right, x + gap, y, tall_b, width, rows, ss)
    x0, x1, y0 = int(x - height), int(x + height), int(y - 1.1 * height)
    part = Image.fromarray(fine[y0 * ss:int(y) * ss, x0 * ss:x1 * ss])
    wide = np.asarray(part.filter(ImageFilter.GaussianBlur(slit * ss * 0.5)), np.float32) / 255
    line = np.clip((wide - 0.022) / 0.04, 0, 1) * (1 - np.asarray(part, np.float32) / 255)
    line = np.asarray(Image.fromarray(line).resize((x1 - x0, int(y) - y0), Image.BOX))
    up = (y - (np.arange(y0, int(y)) + 0.5)) / height                          # from the seat to the shoulder: the head still rests on it
    line = line * (np.clip((up - 0.06) / 0.10, 0, 1) * np.clip((0.66 - 0.08 * lean - up) / 0.10, 0, 1) * np.clip(lean / 0.35, 0, 1))[:, None]
    line = line * (np.arange(x0, x1) < x + gap)[None]                          # only between them
    both[y0:int(y), x0:x1] *= 1 - line
    return both


def hill_top(x: np.ndarray, width: float) -> np.ndarray:
    """Height 0..1 of the hill's edge over the frame: a wide back with its crown under the two."""
    u = x / width
    return (0.98 * np.exp(-((u - 0.40) / 0.34) ** 2) + 0.10 * np.sin(u * 9 + 1.0) * np.exp(-((u - 0.95) / 0.3) ** 2)
            + 0.035 * np.sin(u * 31) + 0.02 * np.sin(u * 67 + 2))


@lru_cache(maxsize=4)
def _hill_blades(width: int, base: float, rise: float, calm_x: float, calm_w: float) -> tuple:
    """Precomputed grass blades along the hill crown: (gx, y0, tall, lean, w)."""
    r = rng(0, "grass")
    n = int(width * 1.5)
    gx = r.uniform(-4, width + 4, n)
    short = 1 - 0.55 * np.exp(-((gx - calm_x) / calm_w) ** 4)
    clump = 0.45 + 0.55 * np.sin(gx * 0.11 + 1.7 * np.sin(gx * 0.031)) ** 2
    tall = r.gamma(3.0, 1.55, n) * short * clump + 1.0
    lean = r.normal(0.12, 0.28, n) * tall
    y0 = base - rise * hill_top(gx, width) + 1.5
    w = r.uniform(0.35, 0.75, n)
    return gx, y0, tall, lean, w


@lru_cache(maxsize=4)
def _hill_body(width: int, rows: int, base: float, rise: float, ss: int = 4) -> np.ndarray:
    """Solid hill silhouette without grass, cached."""
    im = Image.new("L", (width * ss, rows * ss), 0)
    d = ImageDraw.Draw(im)
    x = np.arange(width * ss) / ss
    y = base - rise * hill_top(x, width)
    d.polygon([(0, rows * ss)] + list(zip(x * ss, y * ss)) + [(width * ss, rows * ss)], fill=255)
    return np.asarray(im, np.uint8)


@lru_cache(maxsize=8)
def hill_cover(width, rows, base, rise, calm_x, calm_w, sway_step: int = 0, sway_steps: int = 36, sway_amp: float = 0.0, ss=4) -> np.ndarray:
    """Cover of the hill with grass on its edge; the grass is short where the people sit and can sway in a seamless loop."""
    im = Image.fromarray(_hill_body(width, rows, base, rise, ss).copy())
    d = ImageDraw.Draw(im)
    gx, y0, tall, lean, w = _hill_blades(width, base, rise, calm_x, calm_w)
    if sway_amp > 0:
        ph = 2 * np.pi * sway_step / sway_steps
        breeze = sway_amp * (0.28 * np.sin(ph + gx * 0.028) + 0.14 * np.sin(2 * ph + gx * 0.067 + 1.3))
        breeze = breeze * np.clip(tall / 5.0, 0.25, 1.4)
    else:
        breeze = np.zeros_like(gx)
    for gxi, y0i, ti, li, wi, bi in zip(gx, y0, tall, lean, w, breeze):
        tip_lean = li + bi * ti * 0.45
        mid = (gxi + tip_lean * 0.35, y0i - ti * 0.6)
        d.polygon([((gxi - wi) * ss, y0i * ss), ((mid[0] - wi * .6) * ss, mid[1] * ss), ((gxi + tip_lean) * ss, (y0i - ti) * ss),
                   ((mid[0] + wi * .6) * ss, mid[1] * ss), ((gxi + wi) * ss, y0i * ss)], fill=255)
    return np.asarray(im.resize((width, rows), Image.BOX), np.float32) / 255


FLOCK = ((0, 0, 1.0, .0), (31, 9, .92, .31), (58, -7, .84, .57), (80, 13, .9, .12), (112, 2, .78, .8))   # x, y, size, beat


def birds(s: float, width, rows, y, size, beats, ss=4) -> np.ndarray:
    """A few birds that cross the whole sky from right to left, s = 0..1: they beat and glide in turns."""
    im = Image.new("L", (width * ss, rows * ss), 0)
    d = ImageDraw.Draw(im)
    for dx, dy, k, ph in FLOCK:
        cx = width + size + dx - (width + 2 * size + FLOCK[-1][0]) * s
        cy = y - 14 * s + dy + 1.6 * np.sin(6.28 * (1.3 * s + ph))
        beat = np.sin(2 * np.pi * (beats * s + ph)) * (0.35 + 0.65 * np.clip(np.sin(2 * np.pi * (3 * s + ph)) * 2 + 0.6, 0, 1))
        w = size * k
        up = 0.30 + 0.42 * beat
        for side in (-1, 1):
            u = np.linspace(0, 1, 9)
            x = cx + side * w * u * (1 - 0.12 * abs(beat))
            yy = cy - w * up * np.sin(np.pi * 0.62 * u) + w * 0.22 * u ** 2
            t = w * 0.15 * (1 - u) ** 0.7 + 0.25
            top, low = np.stack([x, yy - t], -1), np.stack([x, yy + t], -1)
            d.polygon([(float(a) * ss, float(b) * ss) for a, b in np.concatenate([top, low[::-1]])], fill=255)
    return np.asarray(im.resize((width, rows), Image.BOX), np.float32) / 255


# ====================================================================================================================
# 6. THE SCENE IN COLOUR
# ====================================================================================================================
PX = 2                                             # px of the film per px of the scene
PW, PH = W // PX, 690                              # the scene
HORIZON = 403                                      # its row of the horizon
FOCAL = 575.0                                      # px per unit of slope
SKY, WATER, DIGIT, HILL, PEOPLE, TEXT = 0, 1, 2, 3, 4, 5
def places(look: Look):
    """Left edge of every digit and the sun's (centre x, radius), picture px."""
    h = look.size / PX
    gap, x, out = 0.13 * h, look.left * PW, []
    k = zero(look.year_to)
    for i in range(len(look.year_to)):
        out.append(x)
        x += (h if i == k else WIDTH * h) + gap
    return out, out[k] + h / 2, h / 2


@lru_cache(maxsize=64)
def _digit(ch, height):
    return digit(ch, height)


def _put(canvas, m, x, y):
    """Paste cover m with its top left at (x, y); whole px across, y to a fraction."""
    xi, yi = round(x), int(np.floor(y))
    f = y - yi
    m = np.pad(m, ((0, 1), (0, 0))) * (1 - f) + np.pad(m, ((1, 0), (0, 0))) * f
    a, b = max(yi, 0), min(yi + m.shape[0], canvas.shape[0])
    if b > a:
        canvas[a:b, xi:xi + m.shape[1]] = np.maximum(canvas[a:b, xi:xi + m.shape[1]], m[a - yi:b - yi])


BIRDS = 4.9, 8.6                                    # they pass between these times (full flock framed at ~6s)
FOOT = 3                                           # the digits stand a little nearer than the horizon, px


def year_cover(t: float, look: Look) -> np.ndarray:
    """Cover of the digits above the water, (HORIZON + FOOT, PW)."""
    out = np.zeros((HORIZON + FOOT, PW), np.float32)
    xs, _, _ = places(look)
    h = look.size / PX + FOOT
    k = zero(look.year_to)
    for i, (a, b) in enumerate(zip(look.year_from, look.year_to)):
        top = HORIZON + FOOT - h
        if i == k:
            continue
        if a == b:
            _put(out, _digit(a, h), xs[i], top)
        else:
            down = float(np.clip((t - look.sink[0]) / (look.sink[1] - look.sink[0]), 0, 1)) ** 2.6     # slow, then quickly under
            up = (1 - np.clip((t - look.rise[0]) / (look.rise[1] - look.rise[0]), 0, 1)) ** 3       # fast, then a soft stop
            if t < look.sink[1]:
                _put(out, _digit(a, h), xs[i], top + down * (h + 1))
            else:
                _put(out, _digit(b, h), xs[i], top + up * (h + 1))
    return out


@lru_cache(maxsize=1)
def _rays(q=2):
    y, x = np.mgrid[0:(HORIZON + 1) // q, 0:PW // q].astype(np.float32)
    jit = rng(0, "rays").random(x.shape).astype(np.float32) * 0.5 + 0.25
    return (x + 0.5) * q, (y + 0.5) * q, jit


def cloud_map(much, shift=0.0):
    """Where the sky may be cloudy: open round the sun and behind the words, heavy to both sides. shift: how far the
    heavy parts have moved to the left; the opening round the sun stays."""
    def cover(az, el):
        c = 0.47 - 0.42 * np.exp(-(az / 0.17) ** 2 - ((el - 0.10) / 0.13) ** 2)
        c = c + 0.26 * np.exp(-((az + shift - 0.36) / 0.24) ** 2 - ((el - 0.42) / 0.13) ** 2)
        c = c + 0.22 * np.exp(-((az + shift + 0.30) / 0.20) ** 2 - ((el - 0.52) / 0.12) ** 2)
        c = c + 0.10 * np.exp(-((el - 0.13) / 0.05) ** 2)
        c = c - 0.16 * np.exp(-((az - 0.12) / 0.30) ** 2 - ((el - 0.29) / 0.05) ** 2)
        return c * much - 0.35 * (1 - much)
    return cover


def _up(img, w, h):
    return np.stack([np.asarray(Image.fromarray(img[..., k].astype(np.float32), "F").resize((w, h), Image.BICUBIC))
                     for k in range(img.shape[2])], -1)


@lru_cache(maxsize=1)
def star_places():
    r = rng(4, "stars")
    n = 420
    return r.uniform(0, PW, n), HORIZON * r.uniform(0, 1, n) ** 1.25 * 0.97, r.pareto(1.6, n) * 0.38 + 0.17, r.uniform(0, 7, n)


def sky(t: float, look: Look):
    """(open sky with stars and glow, the sun's disc on top, clouds in front), linear, (HORIZON, PW, 3)."""
    hours = look.hours
    _, sx, R = places(look)
    s = float(sun_up(t))
    sy = HORIZON - (2 * s - 1) * R
    y, x = _grid_yx(HORIZON, PW, 0.5)
    up = (HORIZON - y) / HORIZON
    w = [evening(t, up[:, :1]), night(t, up[:, :1]), morning(t, up[:, :1])]
    flat = [float(f(t, 0.35)) for f in (evening, night, morning)]
    low = [float(f(t, 0.0)) for f in (evening, night, morning)]
    mix = lambda u, ww: sum(k[..., None] * sky_colour(h, u) ** (1 / 2.2) for k, h in zip(ww, hours)) ** 2.2
    img = mix(up, w)

    out_ = float(ease(s, -0.22, 0.55))                       # how much sun there is above the water
    ember = float(ease(s, -0.25, 0.1))                       # light still on the clouds after it is gone
    glow = tint("glow", hours, low) * tint("glow_k", hours, low)
    gy = min(sy, HORIZON + 0.25 * R)
    tight, wide = halo(x - sx, y - gy, R, 0.9, 3.6)
    img = img + glow * ((0.50 * tight + 0.34 * wide * np.exp(-(up / 0.75) ** 2)) * (0.15 + 0.85 * out_))[..., None]
    band = np.exp(-(up / 0.10)) * np.exp(-((x - sx) / (3.6 * R)) ** 2)
    img = img + glow * (0.60 * band * ember)[..., None]
    wash = np.exp(-(up / 0.24)) * (0.22 + 0.78 * np.exp(-((x - sx) / (7.5 * R)) ** 2))
    img = img + tint("ember", hours, low) * (0.15 * wash * ember * (0.25 + 0.75 * out_))[..., None]
    if look.sun_halo > 0 and out_ > 0:
        dd = np.maximum(np.hypot(x - sx, y - sy) / R - 0.85, 0)
        corona = 0.70 * np.exp(-dd / 0.85) + 0.30 * np.exp(-dd / 2.6)
        img = img + tint("sun_top", hours, low) * (look.sun_halo * out_ * corona)[..., None]

    stars = tint("stars", hours, flat)
    if stars > 0.02:
        v_up, u_ac = (HORIZON - y) / HORIZON, x / PW - 0.5
        diag = v_up - (0.42 + 0.55 * u_ac)                                         # a faint galactic river across the dark
        dust = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(x * 0.043 + 2.2 * np.sin(y * 0.027 + 0.8) + 1.1)) ** 2
        mw = np.exp(-(diag / 0.13) ** 2) * dust * np.clip(v_up / 0.18, 0, 1)
        mw_col = np.array([0.20, 0.26, 0.62], np.float32) * 0.55 + np.array([0.55, 0.46, 0.72], np.float32) * 0.45
        img = img + mw_col * (mw * stars * 0.14)[..., None]
        px, py, m, ph = star_places()
        tw = 0.8 + 0.2 * np.sin(ph + 2 * np.pi * np.round(6 + ph) * t / LOOP)
        k = m * tw * night(t, 1 - py / HORIZON) ** 2 * np.clip((HORIZON - py) / 60, 0, 1)
        iy, ix = py.astype(int), px.astype(int)
        big = k > 0.40
        for dy, dx, g in ((0, 0, 1.0), (0, 1, 0.5), (1, 0, 0.5), (0, -1, 0.35), (-1, 0, 0.35)):
            sel = np.ones(len(k), bool) if (dy, dx) == (0, 0) else big
            np.add.at(img, (np.clip(iy + dy, 0, HORIZON - 1)[sel], np.clip(ix + dx, 0, PW - 1)[sel]),
                      (np.minimum(k, 1.6) * g)[sel][:, None] * np.array([0.85, 0.92, 1.0], np.float32))

    d = np.hypot(x - sx, y - sy)
    disc = np.clip(R - d + 0.5, 0, 1)
    v = np.clip((y - sy) / R * 0.5 + 0.5, 0, 1)[..., None] ** 1.1
    hot = (tint("sun_top", hours, low) * (1 - v) * 1.08 + tint("sun_low", hours, low) * v * 1.05)

    fade = 1 - float(ease(t, 0.7, 2.1)) + float(ease(t, 2.45, 3.9))      # they dissolve in the dark, not shrink
    much = tint("cover", hours, flat) * (0.62 + 0.38 * fade)
    if fade < 0.01:
        return img, disc, hot, np.zeros_like(img), np.ones_like(d), sy
    qx, qy, jit = _rays()
    az, el = (qx - sx) / FOCAL, (HORIZON - qy) / FOCAL
    since = t if t > 2.2 else t + LOOP                       # the clouds start anew in the dark, when none are seen
    drift = look.wind * since
    air = Air(cloud_map(much, 2.2 * look.wind * (since - 6.0)), scale=0.34, thick=1.05, thin=24.0, drift=drift)
    red = linear((look.sunset if t < 2.3 or t > 9 else look.morning).ember)
    lit = tint("lit", hours, flat)
    sinking = (1 - out_) * (0.6 if t < 2.3 or t > 9 else 0.35)
    lit = (lit * (1 - sinking) + red * sinking * 0.8) * 1.95 * tint("lit_k", hours, flat) * (0.06 + 0.94 * ember)
    high = np.clip(el.ravel() / 0.62, 0, 1)[:, None]
    lit = lit * (1 - high) + lit * high * tint("high", hours, flat)
    haze = lambda a, e: mix(e * FOCAL / HORIZON, [np.full(e.shape, k, np.float32) for k in flat])
    climb = 3.2 * float(ease(t, 4.0, 9.0) - ease(t, 9.0, 10.9))      # the light goes on climbing after the sun stands
    sun = (0.0, float((HORIZON - sy) / FOCAL * 14) + climb, 14.0)
    c, tr = march(air, az.ravel(), el.ravel(), sun, lit, tint("above", hours, flat) * 0.95, tint("below", hours, flat) * 0.95,
                  haze, steps=40, jitter=jit.ravel())
    both = np.concatenate([c.reshape(qx.shape + (3,)), tr.reshape(qx.shape + (1,))], -1)
    both = 0.35 * both + 0.65 * gaussianish(both, 1)                                  # the grain of the ray starts
    both = np.clip(_up(both, PW, both.shape[0] * 2)[:HORIZON], 0, None)
    both = np.pad(both, ((0, HORIZON - both.shape[0]), (0, 0), (0, 0)), mode="edge")
    c, tr = both[..., :3], np.clip(both[..., 3], 0, 1)
    tr = 1 - (1 - tr) * fade
    return img, disc, hot, c * fade, tr, sy


@lru_cache(maxsize=2)
def _sea():
    return Sea(PW, PH - HORIZON, FOCAL, 0.36 * PW, LOOP)


def land(t, look):
    """(cover of the hill, cover of the people), whole picture."""
    _, sx, _ = places(look)
    tall = look.tall * H / PX
    sway_steps = 36
    step = int(round((t % LOOP) / LOOP * sway_steps)) % sway_steps if look.wind_sway > 0 else 0
    hill = hill_cover(PW, PH, 640.0, 27.0, float(sx), tall * 0.75, step, sway_steps, float(look.wind_sway))
    if not look.people:
        return hill, np.zeros_like(hill)
    seat = 640.0 - 27.0 * hill_top(np.array([sx]), PW)[0] + 5
    return hill, pair(float(sx) + 2, seat, tall, float(lean(t)), PW, PH, look.slit)


def _near(x, y, reach):
    d = np.hypot((np.arange(PW) - x)[None], (np.arange(HORIZON) - y)[:, None])
    return np.exp(-(d / reach) ** 1.5)[..., None].astype(np.float32)


def flock(t, look):
    """Cover of the birds, (HORIZON, PW): between the words and the year, where the sky is bright."""
    s = (t - BIRDS[0]) / (BIRDS[1] - BIRDS[0])
    if not (look.birds and 0 < s < 1):
        return np.zeros((HORIZON, PW), np.float32)
    return birds(s, PW, HORIZON, 262, 17.6, 8)


def scene(t: float, look: Look = LOOK):
    """(the whole scene in linear light, which part every px belongs to)."""
    hours = look.hours
    low = [float(f(t, 0.0)) for f in (evening, night, morning)]
    _, sx, R = places(look)
    s = float(sun_up(t))
    here = float(ease(s, -0.05, 0.45))
    img, disc, hot, c, tr, sy = sky(t, look)
    clear = tr + (1 - tr) * 0.80 * disc                            # the 0 stays whole: cloud is thin in front of it
    keep = (1 - clear) / np.maximum(1 - tr, 1e-4)
    if here > 0:
        gap = tr * np.exp(-np.hypot((np.arange(PW) - sx)[None], (np.arange(HORIZON) - sy)[:, None]) / (3.2 * R))
        ray = shafts(gap[::2, ::2], (sx / 2, sy / 2), 26)
        ray = _up(np.repeat(np.repeat(ray, 2, 0), 2, 1)[:HORIZON, :PW, None], PW, HORIZON)
        img = img + tint("glow", hours, low) * ray * 0.74 * here * _near(sx, sy, 3.8 * R)
    above = (img * (1 - disc[..., None]) + hot * disc[..., None]) * clear[..., None] + c * keep[..., None]

    b = flock(t, look)[..., None]
    above = above * (1 - b) + tint("shape", hours, low) * 1.2 * b

    # the digits, dark against all that light: a cool top settling into warm horizon bounce
    dg = year_cover(t, look)
    body = tint("shape", hours, low)
    h = np.arange(HORIZON + FOOT)[:, None] / (HORIZON + FOOT)
    grad = 0.82 + 0.26 * np.clip((h - 0.66) / 0.36, 0, 1) ** 1.25
    dc = np.broadcast_to(body, (HORIZON + FOOT, PW, 3)) * grad[..., None]
    glow = tint("glow", hours, low)
    dc = dc + glow * (0.018 * np.clip((h - 0.78) / 0.24, 0, 1) ** 2.0 * (0.3 + 0.7 * here))[..., None]
    rim = edge_light(dg, (sx, min(sy, HORIZON)), 3.2 * R, 2) * here
    dc = dc + (glow * 3.8 * rim[..., None])
    seen = above
    above = np.concatenate([above, np.repeat(above[-1:], FOOT, 0)])
    # water
    deep = tint("deep", hours, low)
    path = tint("path", hours, low)
    sun_ = (disc * clear)[..., None]
    bright = seen - hot * sun_ + img * sun_                        # the sea mirrors a sky without the sun: its path is laid on after
    sea = _sea()
    hz = bright[HORIZON - 1][None]
    water = sea.mirror([(bright, None, HORIZON), (dc, dg, HORIZON + FOOT, look.calm)], t, deep, clear=0.72, far_haze=hz)
    water = _sun_path(water, sea, t, sx, R, s, path, tint("sun_top", hours, low), look.glitter_bloom)
    line = np.exp(-(np.arange(PH - HORIZON) / 1.3) ** 2)[:, None] * np.exp(-((np.arange(PW) - sx) / (2.6 * R)) ** 2)[None]
    water = water * (1 - 0.42 * line * here)[..., None]            # the horizon stays a line, also under the sun
    full = np.concatenate([seen, water])
    k = dg[..., None]
    lum = np.minimum(np.concatenate([seen * 0.7 + hot * (disc * clear)[..., None] * 1.2, water * 0.55]), 1.5)
    full[:HORIZON + FOOT] = full[:HORIZON + FOOT] * (1 - k) + dc * k
    near, far = _veil(lum)                                         # the light in the air lies over everything near the sun
    veil = near * 0.11 + far * 0.08
    thin = np.ones((PH, PW, 1), np.float32)
    thin[:HORIZON + FOOT] -= 0.93 * k                                  # but the digits stay dark
    full = full * (1 - 0.10 * thin) + veil * thin
    if look.mist > 0:                                              # subtle atmospheric mist separating horizon & foreground
        y_all = np.arange(PH, dtype=np.float32)[:, None]
        h_mist = np.exp(-((y_all - HORIZON) / 26.0) ** 2) * (0.35 + 0.65 * np.exp(-((np.arange(PW) - sx) / (4.5 * R)) ** 2)[None])
        mcol = tint("glow", hours, low) * 0.7 + tint("sun_top", hours, low) * 0.3
        full = full + mcol * (look.mist * 0.28 * here * h_mist)[..., None]
    # the near shore
    hill, folk = land(t, look)
    y = np.arange(PH)[:, None]
    earth = np.array(body) * 0.62
    shade = np.clip((y - 610) / 85, 0, 1)
    shade = shade * shade * (3 - 2 * shade)
    ground = np.broadcast_to(earth, (PH, PW, 3)) * (1.22 - 1.02 * shade)[..., None]
    r_h = edge_light(hill, (sx, HORIZON), 4.2 * R, 2, 0.12) * (0.25 + 0.75 * here)
    r_p = edge_light(folk, (sx, HORIZON + 60), 3.6 * R, 2, 0.40) * (0.12 + 0.88 * here)
    skin = np.broadcast_to(np.array(body) * 0.70, full.shape)
    full = full * (1 - folk[..., None]) + (skin + glow * 3.10 * r_p[..., None]) * folk[..., None]
    full = full * (1 - hill[..., None]) + (ground + glow * 1.15 * (r_h * (1 - folk))[..., None]) * hill[..., None]
    own = np.zeros((PH, PW), np.int8)
    own[HORIZON:] = WATER
    own[:HORIZON + FOOT][dg > 0.5] = DIGIT
    own[folk > 0.5] = PEOPLE
    own[hill > 0.5] = HILL
    full = np.maximum(full, 0)
    if look.bloom > 0:                                             # soft halation around the sun, bright cloud and glitter
        q = 8
        hh, ww = (PH // q) * q, (PW // q) * q
        small = full[:hh, :ww].reshape(hh // q, q, ww // q, q, 3).mean((1, 3))
        hi = np.maximum(small - 1.05, 0)
        if float(hi.max()) > 1e-4:
            pad = np.pad(hi, ((8, 8), (8, 8), (0, 0)), mode="edge")
            halo = 0.55 * gaussianish(pad, 2) + 0.45 * gaussianish(pad, 6)
            halo = halo[8:-8, 8:-8]
            full = full + _up(halo, PW, PH) * look.bloom
    return shoulder(full), own


def _sun_path(water, sea, t, sx, R, s, deep, pale, bloom: float = 0.0):
    """The sun's light on the water, laid over it in strokes. s: how much of the sun is up; deep: colour of the light
    while the sea still cuts the sun, on its way to `pale` when the sun is free."""
    if s <= 0:
        return water
    half = R * np.sqrt(max(1 - (2 * min(s, 1) - 1) ** 2, 0)) if s < 0.5 else R              # as wide as the sun at its widest above
    sway, tip = sea.slopes(t)
    u = sea.u - sx
    g = glitter(u + sway * 90, sea.v + tip * 40 * np.minimum(sea.v / 60, 1), half, t, LOOP, path_reach(t) * 250)
    on = float(ease(s, 0.0, 0.22))
    under = np.exp(-(np.abs(u) / (1.05 * half + 0.20 * sea.v)) ** 3) * np.exp(-(sea.v / 190) ** 2)
    water = water * (1 - 0.34 * on * under)[..., None]                                       # between the strokes the sea is dark
    core = 0.15 + 0.38 * float(ease(s, 0.55, 1.0)) * np.exp(-(u / (0.75 * half + 0.1 * sea.v)) ** 2)[..., None]
    light = deep * (1 - core) + pale * core
    out = water * (1 - on * g[..., None]) + light * 1.05 * on * g[..., None]
    if bloom > 0:
        glow_g = soft(g * on, 3)[..., None]
        out = out + light * glow_g * bloom
    return out


def _veil(lum):
    q = 6
    small = lum[:lum.shape[0] // q * q].reshape(-1, q, PW // q, q, 3).mean((1, 3))
    pad = np.pad(small, ((30, 30), (30, 30), (0, 0)), mode="edge")
    near, far = (gaussianish(pad, r)[30:-30, 30:-30] for r in (3, 11))
    return (np.maximum(_up(v, PW, lum.shape[0]), 0) for v in (near, far))


# ====================================================================================================================
# 7. THE LETTERS OVER THE COLOURS
# ====================================================================================================================
def deepen(ground, light, tint, by: float = 0.3, at=(0.35, 0.95)) -> np.ndarray:
    """ground, tint: linear colours. light: brightness of the picture, same rows and columns with one channel.
    From at[0] to at[1] the ground sinks by up to `by`. What has a colour keeps it and gets a little stronger; what has
    none (a white cloud) takes the hue of `tint`, so it does not turn grey."""
    x = np.clip((light - at[0]) / (at[1] - at[0]), 0, 1)
    x = x * x * (3 - 2 * x)
    top = np.maximum(ground.max(-1, keepdims=True), 1e-6)
    hue = ground / top
    pale = np.clip(hue.min(-1, keepdims=True) * 1.25 - 0.25, 0, 1)                    # 1: no colour of its own
    tint = np.asarray(tint, np.float32)
    want = hue ** 1.25 * (1 - pale) + (tint / tint.max()) * pale
    want = want * (hue @ LUMA)[..., None] / np.maximum(want @ LUMA, 1e-6)[..., None]      # the hue changes, not the brightness
    return (ground * (1 - x) + want * top * (1 - by) * x).astype(np.float32)


def riding_words(word: str, cell, centre, radius: float, width: int, height: int, margin: float = 1.5, fine: int = 4) -> np.ndarray:
    """(height, width) 0..1: `word` written over and over inside a disc, its rows and columns fixed to the disc's centre.
    cell: (width, height) of a letter, px. Only letters that are whole inside the disc are there. Moved in steps of
    1/fine px and averaged down, so a slow disc carries its letters along without trembling."""
    cw, ch = round(cell[0] * fine), round(cell[1] * fine)
    glyphs = " " + "".join(sorted(set(word) - {" "}))
    n, m = int(np.ceil(radius / cell[1])) + 1, int(np.ceil(radius / cell[0])) + 1
    r, c = np.mgrid[-n:n, -m:m]
    far = np.hypot((np.abs(c + 0.5) + 0.5) * cell[0], (np.abs(r + 0.5) + 0.5) * cell[1])
    text = np.array([glyphs.index(k) for k in word])
    idx = np.where(far < radius - margin, text[(c + (r % 2) * (len(word) // 2)) % len(word)], 0)
    big = glyph_masks(glyphs, cw, ch)[idx].transpose(0, 2, 1, 3).reshape(2 * n * ch, 2 * m * cw)
    x0, y0 = (centre[0]) * fine - m * cw, (centre[1]) * fine - n * ch
    x0, y0 = round(x0), round(y0)
    px, py = x0 // fine, y0 // fine
    big = np.pad(big, ((y0 - py * fine, 0), (x0 - px * fine, 0)))
    big = np.pad(big, ((0, -big.shape[0] % fine), (0, -big.shape[1] % fine)))
    small = np.asarray(Image.fromarray(big.astype(np.float32), "F").resize((big.shape[1] // fine, big.shape[0] // fine), Image.BOX))
    out = np.zeros((height, width), np.float32)
    a, b = max(py, 0), min(py + small.shape[0], height)
    e, f = max(px, 0), min(px + small.shape[1], width)
    if b > a and f > e:
        out[a:b, e:f] = small[a - py:b - py, e - px:f - px]
    return out


def write_over(img, cover, tint) -> np.ndarray:
    """Letters as a shade of what is below them: linear picture x tint (a colour; under 1 darker, over 1 lighter)."""
    k = cover[..., None]
    return img * (1 - k) + img * np.asarray(tint, np.float32) * k


@dataclass
class Page:
    """The scene as cells: a letter each, over a ground that keeps the finer picture."""
    glyphs: str
    chars: np.ndarray      # (rows, cols) which glyph, 0: none
    fg: np.ndarray         # (rows, cols, 3) colour of the letters, linear
    bg: np.ndarray         # (H / 2, PW, 3) the ground


def letters(own, t, look, rows, cols):
    """(rows, cols) characters: every part written in its own word, fixed on the screen so nothing crawls."""
    c = np.arange(cols)[None]
    push = (hash01(np.arange(rows), np.zeros(rows, int), 11) * 40).astype(int)[:, None]
    def fill(word):
        a = np.array(list(word + " "))
        return a[(c + push) % len(a)]
    out = np.full((rows, cols), " ", "<U1")
    horizon = HORIZON / (H / PX) * rows
    up = np.clip(1 - np.arange(rows) / horizon, 0, 1)
    turn = hash01(np.arange(rows), np.ones(rows, int), 7) * 0.5 + 0.25                      # rows change at different times
    if t > 9:
        turn = (turn - 0.25) * 1.8 + 0.05                                                   # back to the sunset without a rush
    now = np.where(evening(t, up) > turn, 0, np.where((morning(t, up) > turn) | (t > 9), 2, 1))
    skies = [fill(w) for w in look.words[:3]]
    for i in range(3):
        out = np.where((now == i)[:, None], skies[i], out)
    out = np.where(own == WATER, fill(look.words[3]), out)
    out = np.where(own == DIGIT, fill((look.year_from if t < look.sink[1] else look.year_to)), out)
    out = np.where(own == HILL, fill(look.words[4]), out)
    _, sx, _ = places(look)
    out = np.where(own == PEOPLE, np.where(c < sx * PX / W * cols, fill(look.words[5]), fill(look.words[6])), out)
    out = np.where(own == TEXT, fill(look.message), out)
    out[own < 0] = " "
    return out


WORDS_Y = 0.224                                    # the line the headline stands on


def _words_span(look: Look) -> tuple:
    """Horizontal span of the headline matched dynamically to the rendered year."""
    xs, _, _ = places(look)
    h = look.size / PX
    k = zero(look.year_to)
    last_w = h if len(look.year_to) - 1 == k else WIDTH * h
    return (xs[0] / PW, (xs[-1] + last_w) / PW)


@lru_cache(maxsize=4)
def _message(text, biggest, span, ss=8):
    """Cover of the words at the picture's own fineness, (PH, PW)."""
    x0, x1 = (v * PW * ss for v in span)
    font = type_face(True, 100)
    size = min(100 * (x1 - x0) / font.getlength(text), biggest / PX * ss)
    font = type_face(True, size)
    x0 = (x0 + x1 - font.getlength(text)) / 2
    im = Image.new("L", (PW * ss, PH * ss), 0)
    ImageDraw.Draw(im).text((x0, WORDS_Y * H / PX * ss), text, font=font, fill=255, anchor="ls")
    return np.asarray(im.resize((PW, PH), Image.BOX), np.float32) / 255


def write_message(pic, t, look):
    """The words in the sky, dark on the light, each letter coming in its turn. Returns (picture, their cover)."""
    span = _words_span(look)
    m = _message(look.message, look.biggest, span)
    k = np.clip(((np.arange(PW) + 0.5) / PW - span[0]) / max(span[1] - span[0], 1e-4) * 14, 0, 13)       # left to right, any length
    reveal = np.clip(message(t, np.floor(k)), 0, 1)[None]
    on = reveal * m
    # very faint warm sky-lift behind the letters keeps them airy and legible over drifting clouds
    halo_m = soft(on, 4)[..., None] * 0.16
    pic = pic + (linear("#fff4df") - pic) * np.clip(halo_m, 0, 0.22) * (1 - on[..., None])
    return pic * (1 - on[..., None]) + linear(look.ink) * on[..., None], on


def _grow(cells, shape):
    """Cell values repeated over the finer picture."""
    r, c = cells.shape[:2]
    return cells[((np.arange(shape[0]) + 0.5) * r / shape[0]).astype(int)][:, ((np.arange(shape[1]) + 0.5) * c / shape[1]).astype(int)]


def _shares(big, part, rows, cols):
    """How much of every cell belongs to the part that owns it. Sky and water count as one."""
    join = lambda a: np.where(a == WATER, SKY, a)
    same = (join(big) == _grow(join(part), big.shape)).astype(np.float32)
    return np.asarray(Image.fromarray(same, "F").resize((cols, rows), Image.BOX))


SIGN = "kimseenam"
PALE = 0.035                                       # and a little toward white: a strong red has no other way up
INK = 1.32                                         # letters against the mean colour of their cell


def cells(t: float, look: Look = LOOK, words_at: float | None = None) -> Page:
    """words_at: the moment the message is drawn at, if not t (no words before the colour is there)."""
    pic, own = scene(t, look)
    pic, words = write_message(pic, t if words_at is None else words_at, look)
    own = np.where(words > 0.5, TEXT, own)
    cols = look.cols
    rows = round(cols * H / (W * 16 / 9))
    full = np.zeros((H // PX, PW, 3), np.float32)
    full[:PH] = pic
    mean = np.maximum(np.stack([np.asarray(Image.fromarray(full[..., k], "F").resize((cols, rows), Image.BOX)) for k in range(3)], -1), 0)
    big = np.full((H // PX, PW), -1, np.int8)
    big[:PH] = own
    yy = np.minimum(((np.arange(rows) + 0.5) * (H // PX) / rows).astype(int), H // PX - 1)
    xx = np.minimum(((np.arange(cols) + 0.5) * PW / cols).astype(int), PW - 1)
    part = big[yy][:, xx].astype(int)
    ch = letters(part, t, look, rows, cols)
    sr, sc = round(0.668 * rows), round(0.60 * cols)
    mark = list(" " + SIGN + " ")
    if 0 <= sr < rows and 0 <= sc - 1 and sc - 1 + len(mark) <= cols:
        ch[sr, sc - 1:sc - 1 + len(mark)] = mark
    glyphs = " " + "".join(sorted(set("".join(look.words) + "0123456789" + SIGN + look.message) - {" "}))
    index = {g: i for i, g in enumerate(glyphs)}
    idx = np.fromiter((index.get(g, 0) for g in ch.ravel()), np.int16, count=ch.size).reshape(rows, cols)
    # a cell that an outline runs through keeps only the picture behind it: no letter, so the edge stays fine
    whole = _shares(big, part, rows, cols) > 0.88
    fly = np.zeros((H // PX, PW), np.float32)
    fly[:HORIZON] = flock(t, look)
    whole &= np.asarray(Image.fromarray(fly, "F").resize((cols, rows), Image.BOX)) < 0.02      # nor one a bird is in
    idx = np.where(whole, idx, 0).astype(np.int16)
    quick_ = float(ease(t, 0.4, 1.0) - ease(t, 1.8, 2.4))      # while the light goes fast the letters step back: less to compress
    fg = mean * (INK - look.hush * quick_)
    lum = fg @ LUMA
    fg[lum > 2.4] *= (2.4 / lum[lum > 2.4])[:, None]
    fg[idx == 0] = 0
    ff = Page(glyphs, idx, fg, full)
    # a letter can not be brighter than white: where it runs out of room the colour behind it makes up for it
    ff.fg = ff.fg + PALE * ff.fg.max(-1, keepdims=True)
    ff.fg = np.where(ff.chars[..., None] > 0, ff.fg * np.minimum(1, 1.05 / np.maximum(ff.fg.max(-1, keepdims=True), 1e-6)), 0)
    light = _grow((mean @ LUMA)[..., None], ff.bg.shape[:2])
    behind = look.fill + (0.90 - look.fill) * ease(light, 0.35, 0.95)
    return _bright(ff, idx, whole, light, behind, mean, big, t, look)


def sun_place(t, look):
    """Centre and radius of the sun, picture px."""
    _, sx, R = places(look)
    return sx, HORIZON - (2 * float(sun_up(t)) - 1) * R, R


def _plain(pic, big, under, rows, cols):
    """Cells of open sky: nothing else in them or next to them, no star, no bird."""
    lum = Image.fromarray((pic @ LUMA).astype(np.float32), "F")
    other = np.asarray(Image.fromarray(((big != SKY) * 255).astype(np.uint8)).resize((cols, rows), Image.BOX)) > 0
    top = np.asarray(lum.resize((cols, rows), Image.BOX))
    fine = _grow(top[..., None], big.shape)[..., 0]
    spot = np.asarray(Image.fromarray((np.abs(pic @ LUMA - fine) > 0.12 + 0.25 * fine).astype(np.float32), "F").resize((cols, rows), Image.BOX)) > 0
    near = np.pad(other | under | spot, 1, mode="edge")
    return ~np.any([near[1 + a:rows + 1 + a, 1 + b:cols + 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)


def _bright(ff, idx, whole, light, behind, mean, big, t, look):
    """The ground under the letters where the picture is bright. The sun's own word is laid on in paint()."""
    rows, cols = idx.shape
    shape = ff.bg.shape[:2]
    sx, sy, R = sun_place(t, look)
    y, x = _grid_yx(shape[0], PW, 0.5)
    disc = (np.clip(R - np.hypot(x - sx, y - sy) + 0.5, 0, 1) * (y < HORIZON))[..., None]
    under = np.asarray(Image.fromarray(disc[..., 0], "F").resize((cols, rows), Image.BOX)) > 0.02
    ff.chars = np.where(under, 0, ff.chars).astype(np.int16)              # the sky's words end at the sun
    ff.fg[under] = 0
    air = _grow(_plain(ff.bg, big, under, rows, cols)[..., None], shape)
    pic = np.where(air, _grow(mean, shape), ff.bg)                        # one colour for every cell of sky and of sun
    cw, ch = PW / cols, shape[0] / rows
    gy = np.clip(sy + (np.floor((y - sy) / ch) + 0.5) * ch, 0, HORIZON - 1).astype(int)
    gx = np.clip(sx + (np.floor((x - sx) / cw) + 0.5) * cw, 0, PW - 1).astype(int)
    far = np.hypot(np.abs(gx + 0.5 - sx) + cw / 2, np.abs(gy + 0.5 - sy) + ch / 2)
    pic = np.where(((far < R - 1) & (y < HORIZON))[..., None], ff.bg[gy, gx], pic)
    on = _grow((ff.chars > 0)[..., None], shape)
    k = np.where(on, behind, np.where(_grow(whole[..., None], shape), 0.72 * behind + 0.25, 0.5 * behind + 0.47))
    ground = pic * k
    sky_ = (big == SKY)[..., None]
    ground = np.where(sky_, deepen(ground, light, linear(look.cloud), look.cloud_by * np.where(on, 1.0, 0.7)), ground)
    ff.bg = (ground * (1 - disc) + pic * linear(look.sun_ground) * look.sun_k * disc).astype(np.float32)
    return ff


def sun_word(img, t, look):
    """Its word, written on the sun: it goes up and down with it and into the sea (linear 1080 x 1920 picture)."""
    sx, sy, R = sun_place(t, look)
    if sy - R >= HORIZON:
        return img
    rows = round(look.cols * H / (W * 16 / 9))
    cover = riding_words(look.words[7] + " ", (W / look.cols, H / rows), (sx * PX, sy * PX), R * PX, W, H)
    cover[HORIZON * PX:] = 0
    return write_over(img, cover, linear(look.sun_ink))


def _which(n_cells: int, n_px: int) -> np.ndarray:
    return np.minimum(((np.arange(n_px) + 0.5) * n_cells / n_px).astype(int), n_cells - 1)


@lru_cache(maxsize=4)
def _vignette_mask(h: int, w: int, shown: int, strength: float) -> np.ndarray:
    """Subtle radial edge vignette centered near the sun & couple."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (x - 0.44 * w) / (0.68 * w)
    ny = (y - 0.52 * shown) / (0.72 * shown)
    d2 = nx * nx + ny * ny
    return np.clip(1.0 - strength * np.clip(d2 - 0.35, 0, None) ** 1.25, 1.0 - strength * 1.4, 1.0)[..., None]


def paint(page: Page, t: float, look: Look = LOOK) -> np.ndarray:
    """Cells -> a finished picture, (H, W, 3) 0..255."""
    rows, cols = page.chars.shape
    cw, ch = max(3, round(3 * W / cols)), max(3, round(3 * H / rows))         # letters are drawn three times too large, then averaged
    a = glyph_masks(page.glyphs, cw, ch)[page.chars].transpose(0, 2, 1, 3).reshape(rows * ch, cols * cw)
    a = np.asarray(Image.fromarray(a, "F").resize((W, H), Image.BOX))[..., None]
    back = page.bg[_which(page.bg.shape[0], H)][:, _which(page.bg.shape[1], W)]
    img = back * (1 - a) + page.fg[_which(rows, H)][:, _which(cols, W)] * a
    out = sun_word(img, t, look)
    if look.vignette > 0:
        out = out * _vignette_mask(H, W, SHOWN, look.vignette)
    return tone(out, EXPOSURE, HUE_KEEP)


# ====================================================================================================================
# 8. THE WORLD OF SIGNS, AND THE COLOUR THAT RUNS THROUGH IT
# ====================================================================================================================
LEVEL = 804                                        # frame row of the horizon, on a line of cells
FLOOR = 1356                                       # the signs end at this row
FROM, EVERY = 270, 6                               # the signs are walked from this frame (all in colour); the light is read every 6 frames
SPAN = FRAMES - FROM + 132                         # as far as 4.4 s
WARM = linear("#ffe9cf")
FX, FY = 8, 4                                      # places a sign can take inside one pixel
_ready = {}                                        # what the main process has already worked out: the light, the walk of the signs


@dataclass
class Letters:
    x: np.ndarray          # left edge of every sign, px
    y: np.ndarray          # upper edge
    glyph: np.ndarray      # which of `glyphs`
    rgb: np.ndarray        # (n, 3) linear colour
    glyphs: str


@dataclass
class Layer:
    letters: Letters
    cell: tuple
    mask: np.ndarray | None = None                 # (H, W) 0..1, where these may show


@lru_cache(maxsize=8)
def _sprites(glyphs: str, cell) -> np.ndarray:
    """(glyph, FY, FX, h, w): every sign at every place inside a pixel."""
    s = 8
    m = glyph_masks(glyphs, round(cell[0] * s), round(cell[1] * s), True)
    h, w = int(np.ceil(cell[1])) + 1, int(np.ceil(cell[0])) + 1
    out = np.zeros((len(glyphs), FY, FX, h, w), np.float32)
    for i in range(FY):
        for j in range(FX):
            big = np.zeros((len(glyphs), h * s, w * s), np.float32)
            a, b = i * s // FY, j * s // FX
            big[:, a:a + m.shape[1], b:b + m.shape[2]] = m[:, :h * s - a, :w * s - b]
            out[:, i, j] = big.reshape(len(glyphs), h, s, w, s).mean((2, 4))
    return out


def lay(L: Letters, cell) -> np.ndarray:
    """Signs on black, (H, W, 3) linear."""
    if not len(L.x):
        return np.zeros((H, W, 3), np.float32)
    x, y = np.round(L.x * FX).astype(int), np.round(L.y * FY).astype(int)
    a = _sprites(L.glyphs, tuple(cell))[L.glyph, y % FY, x % FX]
    h, w = a.shape[1:]
    yy = (y // FY)[:, None, None] + np.arange(h)[None, :, None]
    xx = (x // FX)[:, None, None] + np.arange(w)[None, None]
    ok = (a > 0) & (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
    at = (yy * W + xx)[ok]
    a, who = a[ok], np.broadcast_to(np.arange(len(L.x))[:, None, None], ok.shape)[ok]
    over = np.maximum(np.bincount(at, a, H * W), 1.0)                          # two signs on one pixel share it
    out = np.zeros((H * W, 3), np.float32)
    for q in range(3):
        out[:, q] += np.bincount(at, a * L.rgb[who, q], H * W) / over
    return out.reshape(H, W, 3)


def marks(x, y, glyph, rgb, glyphs) -> Letters:
    return Letters(np.asarray(x, float), np.asarray(y, float), np.asarray(glyph, int), np.asarray(rgb, np.float32).reshape(len(x), 3), glyphs)


def held(levels, slack: float = 0.3) -> np.ndarray:
    out = []
    for v in levels:
        v = np.asarray(v, np.float32)
        near = np.floor(v + 0.5).astype(np.int16)
        out.append(near if not out else np.where(np.abs(v - out[-1]) <= 0.5 + slack, out[-1], near))
    return np.stack(out)


def grid(look):
    """(left edges, upper edges) of the cells; a line of cells ends on the horizon."""
    cw, ch = look.cell
    up = int(np.ceil(LEVEL / ch))
    down = int(np.floor((FLOOR - LEVEL) / ch))
    return np.arange(int(np.ceil(W / cw))) * cw, LEVEL + np.arange(-up, down) * ch


def _over(edges, size, n):
    """(cells, n) share of picture row or column k that lies in each cell."""
    k = np.arange(n) * PX
    a = np.asarray(edges)[:, None]
    return np.clip(np.minimum(a + size, k + PX) - np.maximum(a, k), 0, None).astype(np.float32)


def _mean(v, keep, wy, wx):
    """Mean of picture v over each cell, counting only `keep`; empty cells borrow from their neighbours."""
    k = wy @ keep.astype(np.float32) @ wx.T
    s = np.stack([wy @ (v[..., i] * keep) @ wx.T for i in range(v.shape[-1])], -1)
    k0, s0 = k, s
    for _ in range(24):
        if (k0 > 1e-3).all():
            break
        pad = lambda a: np.pad(a, [(1, 1), (1, 1)] + [(0, 0)] * (a.ndim - 2))
        p, q = pad(k0), pad(s0)
        near = lambda a: a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]
        hole = k0 <= 1e-3
        nk, ns = near(p), near(q)
        k0, s0 = np.where(hole, nk, k0), np.where(hole[..., None], ns, s0)
    return s0 / np.maximum(k0, 1e-6)[..., None]


@lru_cache(maxsize=64)
def cell_light(key: int, look):
    """(colour of the open sky and water in every cell at one of the fixed moments), linear, (rows, cols, 3)."""
    if _ready.get("lights"):
        return _ready["lights"][key]
    t = (FROM + key * EVERY) % FRAMES / FPS
    pic, own = scene(t, look)
    xs, ys = grid(look)
    cw, ch = look.cell
    wx, wy = _over(xs, cw, PW), _over(ys, ch, PH)
    sx, sy, R = sun_place(t, look)
    y, x = np.mgrid[0:PH, 0:PW] + 0.5
    air = (own == SKY) & (np.hypot(x - sx, y - sy) > R + 2)
    sea = own == WATER
    return np.where((ys < LEVEL)[:, None, None], _mean(pic, air, wy, wx), _mean(pic, sea, wy, wx)).astype(np.float32)


# how bright (0..1, as seen) a cell must be for the first sign and for the last one: evening, night, morning
AIR_ENDS = np.array([(.20, .74), (.21, .62), (.34, .98)])
SEA_ENDS = np.array([(.24, .76), (.10, .36), (.34, .92)])


def _hours(t, up):
    return np.stack([evening(t, up), night(t, up), morning(t, up)], -1)


def _level(c, t, look):
    """Which sign every cell asks for, as a fraction: 2.4 is a little past the middle of the third."""
    _, ys = grid(look)
    sky = ys < LEVEL
    up = np.clip((LEVEL - ys) / LEVEL, 0, 1)
    seen = np.maximum(c @ LUMA, 0) ** (1 / 2.2)
    ends = np.where(sky[:, None], _hours(t, up) @ AIR_ENDS, _hours(t, up * 0) @ SEA_ENDS)
    k = np.clip((seen - ends[:, :1]) / (ends[:, 1:] - ends[:, :1]), 0, 1)
    top = np.where(sky, len(look.sky_signs) - 1, len(look.sea_signs) - 1)[:, None]
    return k * (top + 0.49)


def _between(i, look):
    a, u = divmod(i, EVERY)
    c = cell_light(a, look)
    return c if u == 0 else c + (cell_light(a + 1, look) - c) * (u / EVERY)


@lru_cache(maxsize=2)
def sign_walk(look):
    """All signs of the sky and the sea, frame after frame from FROM: (SPAN, rows, cols)."""
    if _ready.get("walk") is not None:
        return _ready["walk"]
    return held((_level(_between(i, look), (FROM + i) % FRAMES / FPS, look) for i in range(SPAN)), look.hold)


def in_walk(n):
    """Place of frame n in the walk; None where the world is all in colour."""
    i = (n - FROM) % FRAMES
    return i if i < SPAN else None


def _big(cover):
    """A cover of the 540 px picture at frame size, its edge as narrow as before."""
    im = Image.fromarray(cover.astype(np.float32), "F").resize((cover.shape[1] * PX, cover.shape[0] * PX), Image.BICUBIC)
    return np.clip((np.asarray(im) - 0.5) * 1.8 + 0.5, 0, 1)


def _full(cover):
    out = np.zeros((H, W), np.float32)
    big = _big(cover)[:H]
    out[:len(big)] = big
    return out


def _summed(m):
    return np.pad(np.cumsum(np.cumsum(m, 0, dtype=np.float64), 1), ((1, 0), (1, 0)))


def _share(table, x, y, w, h):
    """Mean of a cover inside boxes, from its running sums."""
    x0, x1 = (np.clip(np.round(v), 0, W).astype(int) for v in (x, x + w))
    y0, y1 = (np.clip(np.round(v), 0, H).astype(int) for v in (y, y + h))
    return (table[y1, x1] - table[y0, x1] - table[y1, x0] + table[y0, x0]) / np.maximum((x1 - x0) * (y1 - y0), 1)


def _split(x, y, w, h):
    """Each box as four."""
    x, y = (np.concatenate([v + d for d in o]) for v, o in ((x, (0, w / 2, 0, w / 2)), (y, (0, 0, h / 2, h / 2))))
    return x, y


def vivid(c, k):
    """Colour of a sign: the hue of the place, stronger; how bright it is the sign's own ink says most of."""
    top = np.maximum(c.max(-1, keepdims=True), 1e-5)
    hue = (c / top) ** 1.35
    return hue * (0.48 + 0.82 * k)[..., None]


def _stars(X, Y, glyph, rgb, t, look):
    """At night a few cells of the sky hold a star; each breathes a little, none moves."""
    if float(night(t, 1.0)) < 0.02:
        return glyph, rgb
    up = np.clip((LEVEL - Y) / LEVEL, 0, 1)
    c, r = np.round(X / look.cell[0]).astype(int), np.round((Y - LEVEL) / look.cell[1]).astype(int) + 99
    pick = hash01(c, r, 21)
    here = (Y < LEVEL - 3 * look.cell[1]) & (pick < 0.020 + 0.044 * up)
    k = night(t, up) * (0.55 + 0.55 * hash01(c, r, 22)) * (0.72 + 0.28 * np.sin(6.283 * (hash01(c, r, 23) + np.round(6 + 9 * hash01(c, r, 24)) * t / LOOP)))
    here &= k > 0.10
    big = hash01(c, r, 25) < 0.42
    plus, dot = look.sky_signs.index("+"), look.sky_signs.index(".")
    return np.where(here, np.where(big, plus, dot), glyph), np.where(here[:, None], k[:, None] * linear("#d6e4ff") * 1.25, rgb)


def sun_cells(centre, R, cell):
    """Places of the sun's signs: full ones where they fit, half-size ones along the edge. Fixed to its centre."""
    cw, ch = cell
    n, m = int(np.ceil(R / ch)) + 1, int(np.ceil(R / cw)) + 1
    r, c = (v.ravel() for v in np.mgrid[-n:n, -m:m])
    x, y = c * cw, r * ch
    out = []
    for k in range(3):
        w, h = cw / 2 ** k, ch / 2 ** k
        far = np.hypot(np.abs(x + w / 2) + w / 2, np.abs(y + h / 2) + h / 2)
        fits = far < R + (0.06 * h if k < 2 else 0.35 * h)
        out.append((x[fits] + centre[0], y[fits] + centre[1], (w, h)))
        near = ~fits & (np.hypot(np.maximum(np.abs(x + w / 2) - w / 2, 0), np.maximum(np.abs(y + h / 2) - h / 2, 0)) < R)
        x, y = _split(x[near], y[near], w, h)
    return out


def signs(n, look=LOOK) -> list:
    """Every character of frame n as layers of one size each."""
    i, t = in_walk(n), n % FRAMES / FPS
    if i is None:
        return []
    xs, ys = grid(look)
    cw, ch = look.cell
    sx, sy, R = (v * PX for v in sun_place(t, look))
    dark = float(night(t, 0.3))
    yy, xx = _grid_yx(H, W, 0.5)
    disc = (np.hypot(xx - sx, yy - sy) < R + 5) & (yy < LEVEL)
    numerals = _full(year_cover(t, look))
    numerals[LEVEL + 8:] = 0
    hill, folk = land(t, look)
    near = np.maximum(_full(folk), _full(hill))
    moat = np.zeros_like(numerals)                               # a narrow dark line round the year
    a, b = int(LEVEL - look.size - 12), LEVEL + 24
    moat[a:b] = np.asarray(Image.fromarray(np.uint8(255 * numerals[a:b])).filter(ImageFilter.MaxFilter(7)), np.float32) / 255
    block, folks = _summed(np.maximum(np.maximum(disc, near), moat)), _summed(_full(folk))

    out = []
    # sky and sea
    g, c = sign_walk(look)[i], _between(i, look)
    X, Y = (v.ravel() for v in np.meshgrid(xs, ys))
    top = np.where(Y < LEVEL, len(look.sky_signs) - 1, len(look.sea_signs) - 1)
    q, rgb = g.ravel(), vivid(c, g / np.maximum(top.reshape(g.shape), 1)).reshape(-1, 3)
    glyphs = look.sky_signs + look.sea_signs[1:]
    glyph = np.where((Y >= LEVEL) & (q > 0), q + len(look.sky_signs) - 1, q)
    glyph, rgb = _stars(X, Y, glyph, rgb, t, look)
    w, h = cw, ch
    for k in range(3):                                          # whole cells, then halves and quarters where a shape cuts them
        s = _share(block, X, Y, w, h)
        close = _share(folks, X - w, Y - h, 3 * w, 3 * h) > 0
        free = s < (0.004 if k < 2 else 0.25)
        if k == 0:
            free &= ~close                                      # finer signs all round the two
        on = free & (glyph > 0)
        out.append(Layer(marks(X[on], Y[on], glyph[on], rgb[on], glyphs), (w, h)))
        cut = ~free & (s < 0.999) & ((k == 0) | close)
        if k < 2:
            X, Y = _split(X[cut], Y[cut], w, h)
            glyph, rgb = np.tile(glyph[cut], 4), np.tile(rgb[cut], (4, 1))
            w, h = w / 2, h / 2
    # the sun: the brightest thing there is
    if sy - R < LEVEL:
        above = (yy < LEVEL).astype(np.float32)
        hot = tint("sun_top", look.hours, _hours(t, 0.0)), tint("sun_low", look.hours, _hours(t, 0.0))
        for x, y, cell in sun_cells((sx, sy), R, (12.0, 16.5)):
            v = np.clip((y + cell[1] / 2 - sy) / R * 0.5 + 0.5, 0, 1)[:, None] ** 1.6
            out.append(Layer(marks(x, y, np.zeros(len(x)), (hot[0] * (1 - v) + hot[1] * v) * 3.2, look.sun_sign), cell, above))
    # the year, written small
    text = look.year_from if t < look.sink[1] else look.year_to
    dw, dh = 7.5, 12.0
    c_, r_ = (v.ravel() for v in np.meshgrid(np.arange(int(look.left * W / dw) - 1, int(0.86 * W / dw)), np.arange(-20, 1)))
    which = np.array([sorted(set(text)).index(k) for k in text])[c_ % len(text)]
    lit = WARM * (0.80 - 0.22 * dark)
    out.append(Layer(marks(c_ * dw, LEVEL + 8 + r_ * dh, which, np.broadcast_to(lit, (len(c_), 3)), "".join(sorted(set(text)))), (dw, dh), numerals))
    return out


def signs_picture(n, look=LOOK):
    """The signs of frame n on nothing at all."""
    img = np.zeros((H, W, 3), np.float32)
    for s in signs(n, look):
        img += lay(s.letters, s.cell) * (1 if s.mask is None else s.mask[..., None])
    return img


def ragged(distance, rough, seed: int = 0) -> np.ndarray:
    """rough: the largest delay, in the unit of distance; one number or one per cell."""
    r, c = np.indices(distance.shape)
    return distance + rough * hash01(c, r, seed)


def cell_steps(far, reach: float, width) -> np.ndarray:
    return np.clip((reach - far) / width, 0, 1) * 2


def cell_of(edges, size: int) -> np.ndarray:
    """Which cell every pixel's middle lies in. edges: left (or upper) edges in order."""
    return np.clip(np.searchsorted(np.asarray(edges), np.arange(size) + 0.5, side="right") - 1, 0, len(edges) - 1)


def cell_mean(img, iy, ix, rows: int, cols: int) -> np.ndarray:
    """(rows, cols, 3) mean colour of every cell of an 8-bit picture."""
    at = (iy[:, None] * cols + ix[None]).ravel()
    n = np.maximum(np.bincount(at, minlength=rows * cols), 1)
    return np.stack([np.bincount(at, img[..., k].ravel().astype(float), rows * cols) / n for k in range(3)], -1).reshape(rows, cols, 3)


def weave(before, after, step, xs, ys, direct=None, edge_rgb=None) -> np.ndarray:
    """before, after: uint8 pictures of one size (`before` with its flare already in it: see `flare`). step: from `steps`.
    direct: cells that skip the filling, for thin shapes whose mean colour would only be mud."""
    h, w = after.shape[:2]
    iy, ix = cell_of(ys, h), cell_of(xs, w)
    if direct is not None:
        step = np.where(direct & (step >= 1), 2.0, step)
    s = step[iy][:, ix][..., None]
    prog = np.clip(s - 1, 0, 1)
    flat = cell_mean(after, iy, ix, *step.shape)[iy][:, ix] * (prog ** 0.65)
    if edge_rgb is not None:
        # warm golden shimmer on the frontier band instead of harsh flat squares
        band = np.exp(-((s - 1.18) / 0.28) ** 2) * 0.42
        flat = flat + np.asarray(edge_rgb, np.float32) * band
    mid = np.clip(np.maximum(before, np.round(flat).astype(np.float32)), 0, 255).astype(np.uint8)
    return np.where(s >= 2, after, np.where(s > 1, mid, before)).astype(np.uint8)


def flare(step, much: float) -> np.ndarray:
    """Factor for the light of the signs in every cell: 1, up to 1 + much when the colour is about to come."""
    return 1 + much * np.clip(step, 0, 1)


def colour_reach(t, look):
    """0..1: how far the colour is on its way to the last corner."""
    a, (b, c) = look.color_from, look.color_back
    return float(np.clip(min((t - a) / (PLACE - a), (c - t) / (c - b)), 0, 1)) ** look.spread


def all_colour(t, look):
    return PLACE - 1e-9 <= t < look.color_back[0]


def words_clock(t, look):
    """The message's own clock: its letters come between `words_from` and the moment the sun stands."""
    if t >= PLACE:
        return t
    return 3.3 + (t - look.words_from) * (PLACE - 3.3) / (PLACE - look.words_from)


def front(t, look):
    """(step of every cell, cells of the year, left edges, upper edges)."""
    xs, ys = grid(look)
    cw, ch = look.cell
    x, y = np.meshgrid(xs + cw / 2, ys + ch / 2)
    sx, sy, R = (v * PX for v in sun_place(t, look))
    d = np.hypot(x - sx, (y - min(sy, LEVEL)) * 0.9)
    disc = (np.hypot(x - sx, y - sy) < R + ch / 2) & (y < LEVEL)
    d = np.where(disc, 0, np.maximum(d - R, 0) + 90)               # the sun first, and on the way back last
    digits = np.pad(year_cover(t, look), ((0, PH - HORIZON - FOOT), (0, 0)))
    table = _summed(_full(digits))
    year = _share(table, x - cw / 2, y - ch / 2, cw, ch) > 0.02
    far = ragged(d, np.where(disc | year, 0.4, 1.0) * look.rough, 5)
    last = np.hypot(max(sx, W - sx), max(LEVEL, PH * PX - LEVEL) * 0.9) - R + 90 + look.rough + look.edge
    return cell_steps(far, colour_reach(t, look) * last, np.where(year, 0.5, 1.0) * look.edge), year, xs, ys


def frame(n: int, look: Look = LOOK) -> Image.Image:
    """Frame n of the film, alone: signs, the finished picture, or the one arriving in the other."""
    n %= FRAMES
    t = n / FPS
    if all_colour(t, look):
        return Image.fromarray(paint(cells(t, look), t, look)[:SHOWN])
    step, year, xs, ys = front(t, look)
    light = signs_picture(n, look)
    if look.sun_halo > 0:
        sx, sy, R = (v * PX for v in sun_place(t, look))
        if sy - R < LEVEL:
            yy, xx = _grid_yx(min(H, LEVEL), W, 0.5)
            d = np.hypot(xx - sx, yy - sy)
            g = np.exp(-np.maximum(d / R - 0.85, 0) / 0.75) * (yy < LEVEL)
            hcol = tint("sun_top", look.hours, _hours(t, 0.0))
            light[:len(yy)] += hcol * (g * 0.14 * look.sun_halo / 0.24)[..., None]
    if step.max() > 0:
        f_px = flare(step, 1.35)[cell_of(ys, H)][:, cell_of(xs, W)][..., None]
        w_rgb = linear(look.wipe_tint)
        warm_mix = np.clip((f_px - 1.0) / 1.35, 0, 1) * 0.55
        light = light * f_px * (1 - warm_mix + warm_mix * (w_rgb / max(float(w_rgb.max()), 1e-4)))
    if look.vignette > 0:
        light = light * _vignette_mask(H, W, SHOWN, look.vignette * 0.65)
    img = tone(light, EXPOSURE, HUE_KEEP)
    if step.max() > 1:
        after = paint(cells(t, look, words_clock(t, look)), t, look)
        after[PH * PX:] = 0
        edge_rgb = np.array([int(look.wipe_tint[k:k + 2], 16) for k in (1, 3, 5)], np.float32)
        img = weave(img, after, step, xs, ys, year, edge_rgb)
    return Image.fromarray(img[:SHOWN])


# ====================================================================================================================
# 9. MAKING THE FILM
# ====================================================================================================================
def _start(walk, lights, look=None, shown=None):
    """Every helper process gets the finished walk, lights, and active Look/crop."""
    global LOOK, SHOWN
    _ready["walk"], _ready["lights"] = walk, lights
    if look is not None:
        LOOK = look
    if shown is not None:
        SHOWN = shown


def _light_job(k):
    return cell_light(k, LOOK)


def _frame_job(n):
    return n, np.asarray(frame(n, LOOK)).tobytes()


def _prepare(pool):
    """The light at the fixed moments, and from it every sign of the sky and the sea."""
    lights = []
    for k, c in enumerate(pool.imap(_light_job, range(SPAN // EVERY + 1))):
        lights.append(c)
        _say(f"reading the light {k + 1} of {SPAN // EVERY + 1}")
    _ready["lights"] = lights
    return sign_walk(LOOK), lights


def _say(text, end=""):
    print(f"\r{text:<60}", end=end, flush=True)


def _cores():
    return max(1, min(os.cpu_count() or 1, 8))


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        from shutil import which
        return which("ffmpeg") or sys.exit("Making the film needs ffmpeg. Install it with:  python3 -m pip install imageio-ffmpeg\n"
                                           "(--still and --sheet work without it)")


def _loop_noise(rng_gen, n: int, cut_lo: float, cut_hi: float, sr: int) -> np.ndarray:
    """Periodic band-filtered pink-ish noise that loops seamlessly over n samples."""
    spec = np.fft.rfft(rng_gen.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    pink = np.where(freqs > 0, 1.0 / np.maximum(freqs, 20.0) ** 0.5, 0.0)
    bp = np.clip((freqs - cut_lo) / max(cut_lo, 1.0), 0, 1) * np.exp(-((np.maximum(freqs - cut_hi, 0)) / max(cut_hi, 1.0)) ** 2)
    sig = np.fft.irfft(spec * pink * bp, n=n)
    return (sig / max(float(np.std(sig)), 1e-6)).astype(np.float32)


def render_audio(look: Look, out_wav: Path, duration: float, sr: int = 44100) -> Path:
    """Synthesize a seamless ambient stereo loop: surf, breeze, sunrise pad, wipe shimmer, and distant birds."""
    n = max(1, int(round(duration * sr)))
    t_abs = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    t_scene = t_abs * (LOOP / duration)                                   # map back to 0..11 s scene clock
    r = rng(2027, "audio")

    # 1. Gentle ocean surf (two slow overlapping swells, slightly offset L/R)
    surf_l = _loop_noise(r, n, 45.0, 420.0, sr)
    surf_r = _loop_noise(r, n, 45.0, 420.0, sr)
    sw_l = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * np.pi * 2.0 * t_abs / duration)) ** 1.6
    sw_r = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * np.pi * 2.0 * t_abs / duration + 0.65)) ** 1.6
    foam_l = _loop_noise(r, n, 500.0, 2200.0, sr) * (sw_l ** 2) * 0.08
    foam_r = _loop_noise(r, n, 500.0, 2200.0, sr) * (sw_r ** 2) * 0.08
    left = surf_l * sw_l * 0.085 + foam_l * 0.25
    right = surf_r * sw_r * 0.085 + foam_r * 0.25

    # 2. Whisper-quiet high breeze
    breeze = _loop_noise(r, n, 240.0, 1200.0, sr) * 0.018
    pan_b = 0.5 + 0.35 * np.sin(2 * np.pi * t_abs / duration)
    left += breeze * pan_b
    right += breeze * (1.0 - pan_b)

    # 3. Warm sunrise pad (C3, G3, B3, D4, E4) emerging with the morning sky
    dawn_env = np.clip(ease(t_scene, 2.15, 4.35) - ease(t_scene, 8.8, 10.85), 0, 1).astype(np.float32)
    chord = ((130.81, 0.24, -0.25), (196.00, 0.20, 0.20), (246.94, 0.14, -0.35), (293.66, 0.13, 0.35), (329.63, 0.11, 0.0))
    for freq, amp, pan in chord:
        # gentle detuned pair for warm stereo width
        vl = np.sin(2 * np.pi * (freq * 0.9985) * t_abs + pan) * 0.5 + np.sin(2 * np.pi * (freq * 1.0015) * t_abs) * 0.5
        vr = np.sin(2 * np.pi * (freq * 1.0015) * t_abs - pan) * 0.5 + np.sin(2 * np.pi * (freq * 0.9985) * t_abs) * 0.5
        gl = amp * (0.5 - 0.35 * pan) * 0.18 * dawn_env
        gr = amp * (0.5 + 0.35 * pan) * 0.18 * dawn_env
        left += vl.astype(np.float32) * gl
        right += vr.astype(np.float32) * gr

    # 4. Soft crystalline shimmer as colour expands from the sun
    wipe_env = (ease(t_scene, look.color_from, PLACE - 0.1) * (1.0 - ease(t_scene, PLACE - 0.05, PLACE + 1.3))).astype(np.float32)
    shim = _loop_noise(r, n, 1800.0, 5200.0, sr) * 0.028 * wipe_env
    chime = (np.sin(2 * np.pi * 523.25 * t_abs) * 0.5 + np.sin(2 * np.pi * 659.25 * t_abs) * 0.35 +
             np.sin(2 * np.pi * 783.99 * t_abs) * 0.25).astype(np.float32) * 0.025 * wipe_env
    left += shim + chime * 0.9
    right += np.roll(shim, int(sr * 0.03)) + chime * 1.1

    # 5. Distant soft bird calls during the flock crossing
    if look.birds:
        for idx, offset in enumerate((0.18, 0.34, 0.55, 0.72)):
            tc = BIRDS[0] + offset * (BIRDS[1] - BIRDS[0])
            dt = t_scene - tc
            win = np.exp(-((dt / 0.13) ** 2)).astype(np.float32)
            base_f = 1850.0 + 260.0 * (idx % 3)
            sweep = base_f - 480.0 * np.clip(dt / 0.28 + 0.5, 0, 1)
            phase = 2 * np.pi * np.cumsum(sweep) / sr
            call = np.sin(phase).astype(np.float32) * win * 0.014
            pan = 0.2 + 0.6 * offset                                       # right -> left matching flock motion
            left += call * pan
            right += call * (1.0 - pan)

    # Gentle soft-limiting and tiny seam cross-fade for click-free looping
    stereo = np.stack([left, right], axis=-1)
    fade = min(int(sr * 0.025), n // 10)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
        stereo[:fade] *= ramp
        stereo[-fade:] *= ramp[::-1]
    stereo = np.tanh(stereo * 1.15) * 0.88
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def film(draft=False, out_path: Path | None = None):
    """sunrise.mp4, or sunrise-draft.mp4 at half the size with standard output FPS."""
    exe, begin = _ffmpeg(), time.time()
    out = out_path or Path(__file__).resolve().with_name("sunrise-draft.mp4" if draft else "sunrise.mp4")
    rate = 15 if draft else FPS
    duration = LOOP / max(LOOK.pace, 0.1)
    total = max(1, round(duration * rate))
    which = [int(round((i / total) * FRAMES)) % FRAMES for i in range(total)]
    size = ["-vf", "scale=540:-2"] if draft else []
    with Pool(_cores(), _start, (None, None, LOOK, SHOWN)) as pool:
        walk, lights = _prepare(pool)
    tmp_wav = None
    cmd = [exe, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{SHOWN}", "-r", str(rate), "-i", "-"]
    if LOOK.audio:
        fd, wav_name = tempfile.mkstemp(prefix="sunrise_audio_", suffix=".wav")
        os.close(fd)
        tmp_wav = Path(wav_name)
        _say("synthesizing ambient audio")
        render_audio(LOOK, tmp_wav, duration)
        cmd += ["-i", str(tmp_wav)]
    cmd += [*size, "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p"]
    if tmp_wav is not None:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        with Pool(_cores(), _start, (walk, lights, LOOK, SHOWN)) as pool:
            for i, (_, raw) in enumerate(pool.imap(_frame_job, which), 1):
                enc.stdin.write(raw)
                _say(f"drawing {i} of {len(which)} frames")
        enc.stdin.close()
        if enc.wait():
            sys.exit("ffmpeg could not write the film")
    finally:
        if tmp_wav is not None and tmp_wav.exists():
            tmp_wav.unlink(missing_ok=True)
    _say(f"wrote {out} in {time.time() - begin:.0f} s", "\n")


def _stamp(im: Image.Image, label: str) -> Image.Image:
    """Subtle timestamp pill in the top-left corner of a contact-sheet tile."""
    ov = im.convert("RGBA")
    d = ImageDraw.Draw(ov)
    font = type_face(True, 20)
    bbox = d.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 10, 6
    d.rounded_rectangle([12, 12, 12 + tw + 2 * pad_x, 12 + th + 2 * pad_y], radius=8, fill=(10, 12, 24, 155))
    d.text((12 + pad_x, 12 + pad_y - bbox[1]), label, font=font, fill=(255, 244, 224, 240))
    return ov.convert("RGB")


def stills(seconds, name, out_path: Path | None = None):
    """One picture, or several side by side with timestamps."""
    secs = [float(s) for s in seconds]
    numbers = [round(s * FPS) % FRAMES for s in secs]
    walk = lights = None
    if any(not all_colour(n / FPS, LOOK) for n in numbers):                # only the world of signs needs the walk
        with Pool(_cores(), _start, (None, None, LOOK, SHOWN)) as pool:
            walk, lights = _prepare(pool)
        _ready["walk"], _ready["lights"] = walk, lights
    if len(numbers) == 1:
        ims = [frame(numbers[0], LOOK)]
    else:
        with Pool(min(_cores(), len(numbers)), _start, (walk, lights, LOOK, SHOWN)) as pool:
            ims = [Image.frombytes("RGB", (W, SHOWN), raw) for _, raw in pool.imap(_frame_job, numbers)]
    if len(ims) > 1:
        ims = [_stamp(im.resize((W // 2, SHOWN // 2), Image.LANCZOS), f"{s:g}s") for im, s in zip(ims, secs)]
    sheet = Image.new("RGB", (sum(im.width for im in ims), ims[0].height))
    for i, im in enumerate(ims):
        sheet.paste(im, (i * im.width, 0))
    out = out_path or Path(__file__).resolve().with_name(name)
    sheet.save(out)
    _say(f"wrote {out}", "\n")


def check(look):
    """Say what is wrong with the settings before minutes of drawing."""
    a, b = look.year_from, look.year_to
    if not (a.isdigit() and b.isdigit() and len(a) == len(b) and "0" in b and a.find("0") == b.find("0")):
        sys.exit(f'The sun needs a 0 in the same place of both years, "{a}" and "{b}" do not have that.')
    if len(look.words) != 8 or not all(look.words):
        sys.exit("words needs eight words: 3 skies, water, hill, the two people, the sun.")


def main(args):
    global LOOK, SHOWN
    ap = argparse.ArgumentParser(description="SUNRISE 2027 procedural ASCII & sunrise animation")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--still", type=float, metavar="SEC", help="render a single frame at second SEC")
    mode.add_argument("--sheet", action="store_true", help="render a 6-panel timestamped contact sheet")
    ap.add_argument("--draft", action="store_true", help="quick half-size 15 fps draft MP4")
    ap.add_argument("--palette", choices=sorted(PALETTES), help="colour mood preset")
    ap.add_argument("--from", dest="year_from", help="year that sets (same length and 0 position)")
    ap.add_argument("--to", dest="year_to", help="year that rises (same length and 0 position)")
    ap.add_argument("--message", help="headline text in the morning sky")
    ap.add_argument("--ratio", choices=("4:5", "9:16"), default="4:5", help="output aspect ratio")
    ap.add_argument("--pace", type=float, help="animation speed multiplier (e.g. 0.8 or 1.25)")
    ap.add_argument("--no-people", action="store_true", help="hide the silhouette couple on the hill")
    ap.add_argument("--no-birds", action="store_true", help="hide the flock of birds")
    ap.add_argument("--no-audio", action="store_true", help="omit the procedural ambient stereo soundtrack")
    ap.add_argument("--out", type=Path, help="custom output file path")
    opts = ap.parse_args(args)

    updates = {}
    if opts.palette:
        updates["sunset"], updates["night"], updates["morning"] = PALETTES[opts.palette]
    if opts.year_from:
        updates["year_from"] = opts.year_from
    if opts.year_to:
        updates["year_to"] = opts.year_to
    if opts.message is not None:
        updates["message"] = opts.message
    if opts.pace is not None:
        updates["pace"] = opts.pace
    if opts.no_people:
        updates["people"] = False
    if opts.no_birds:
        updates["birds"] = False
    if opts.no_audio:
        updates["audio"] = False
    if updates:
        LOOK = replace(LOOK, **updates)
    SHOWN = 1920 if opts.ratio == "9:16" else 1350

    check(LOOK)
    if opts.still is not None:
        stills([opts.still], f"sunrise-{opts.still:g}s.png", opts.out)
    elif opts.sheet:
        stills([0.5, 1.5, 2.3, 3.4, 6.0, 9.6], "sunrise-sheet.png", opts.out)
    else:
        film(opts.draft, opts.out)


# JetBrains Mono, Copyright 2020 The JetBrains Mono Project Authors (https://github.com/JetBrains/JetBrainsMono), only the
# characters this file may need. Licensed under the SIL Open Font License 1.1: https://openfontlicense.org
BOLD = (
    r"c-rK>2Y4IDwJ1EZ3+w_QSU>;-2#{!t!U9$_0&HNH#4buAsbaB7B-JTOvRo+3vMt+kjU9K#>4|F$O0q5IC5{s(x#_-%eH};6O`OE(%{OuEe7P3*&de@A03sFV"
    r"{_lI=|NTFu0cOw6&YW{*=FB-~&MXi{2x;I$hVr`FJ39Fb{NE7z^d5kYbPe<mwIAs@4A)<UYg^aQ#@2KHIQI@*zXjK2{X<o?9Y-#VB82aU>#@nb;|Cnt+&qMM"
    r"xMo$8M-JIaM)LFs72X8*AKiIidhbLPdksRWPa%|}o*th+0B|V(=_&YDOz*j3r{arE4<b~oM(Bnw%<LGS@^HVs4eBp~`@tCi$UeeshU*P*?VQ<r=xB~2@<X`("
    r"J3{hD_UxY=?>IEwgOI5jA?C+>$B!ORO={nV`$q}>`^NX~2yR{TdxSpm4Y+^hf&KG`mS&I-+HWWK4;<Wa;M8{?wjgAT!S!p1@P_Gq<$(_S;P%{xzoA_AHvmCD"
    r"{msrR$oH=||JUttP5f2nHuile%OM7dfAAdpe*9H<cqFb_`ZjYLttsUXPY?*+i_f8bs2O<AFdt^$ML?;1EJqFXU?gKkm@gnX)NzU#fk(Q<Z+sc5#Zg3>Qi^pQ"
    r"2X-S=9Zl4|t`$B$hHS2vMI6}ou@@kBlY5MtIZr4>9MrWLlJEhO8d5K$o>fveBvs1y$OlXVkk+h_dZl`LB|JY!vPda`(-n~RNZ*O1gA`n)%@2|c(zipxtq)SW"
    r"luu3J6;fqJ`d8W|eUKxiA_<Sw)Sr<eA21b5_;#<7x*+)>)k=7Det<;E)m)-qVOA`C^Acm}Qfa-EHbF9HBwqTiTJDFXKc@6apY;9D@Gq9Wg%sWpK8&X%6Qq_E"
    r"(ppG&uP}eQ|Apj)lqV(U3aKw6JqGD1i6=<HnT*LHNX?MyrPKr|0I5y-Ch0CncR;!xc=i5rLN7ylLHd3kk`L1BQksV}CEa@hl1-wqK}w&M%5*>)m7c#5(ydaG"
    r"#sDo#>evWr1EiOvYds{RRL5_nvPj}hi8Pnmq;X#_wJ{})i^Mo-lE&?n^xdA)ZlY}|zx1w{kR6f+Qk^t6Dx^f@E*VFEL?{kxS^NZ~5Ts*}90)CKgl~<MT#yDJ"
    r"l}KqHq-~Ih9NH`K`ZY+$A$^t97e5gX#gD}uu#RZr?)X5w1paNKf}E@-EF>L#V)`v(-lfvp1}g?aRVa*(;Tn96O=l~#726y(w_}a#CfD7rZ@XSzTB0SZQ3QPq"
    r"`)yjA(N>f!@u6gie-qb?pJn|_{WI>(Kfn3QpS=CXvu}LvjiYbOLz_0Z)quW=e}z{3!(~{FORyGK;zrzoOK|}<;C#SHfr~JYby$g2IEei?fOBv=)Tc(-NQ(@}"
    r"jvUB?%8(xgQ5|Z66|e&hp!H}74Wq4S4DCjHU|rmg=CKLuu^HE68{UR4M<>vA=w?_Y??d;akH8xDIC=`j(6i_{^aA=O`ZoFw`gin0^alDB`ZfA3`W^ZcHsWqv"
    r"h$FZhXJap}!WFn0_uwwP6|X^m!EPMJ#ds~=j@RK3W-yB{!wt9-=ixDo(O<C#%dre|IG3*NGNgj_Sc$SgW3eD3GNU5kZ#k+!mC!fsXdUWAYfv9ri)&FY+JVN="
    r"B$`48&>;E`bTvAPu7sufDs&CH7M(;NMz^C6p}Wv$&?nHR(5KNU^hNX%`V#sw^vGAR4}BfIiGGZJf_{pAkG=&Xk4FnI3a&s3bPVO7>yZZCi1N`*C>Py;^yn5;"
    r"fNn)rbPp;-cc5Ze>uu;>WI}f$CwdSG=mF$L4<i?P2$iCbq7w87=sb_18uVG@MV~~q=usF;A4dW7BnqL=p{HS7EuwmK2FA{5=>M~*5j}&V=p1TA{|mLC&!gv2"
    r"8~Ot3L0>~%=ta~GBe@@a18qRxMVrveXe0U_8bRMjThOa$GkOJ$q935`=sda%{RnMCucKY)muMRO98IAAM6>8Ev=jXd&7fbPz34Y+4*dZgM2FCy(Gm1t=rDR4"
    r"v@qymuPuf)j&zLLY~ANj&R}<p8`?Y)^P6KOqhmX5r#6nn7}xmo3SiIVq%dK&+hb@nhT4So(=h7V##$?4*c-Er?W~9~UcoNdD`KqIHg$&8=}~K2OxtD~8*5!;"
    r"bZxDRF19Vkv~4(Qi>U?3w2e>2WCKS}GYkXO#OynY>;!r`M~_>JY>*XNPiwIj?g=q8FtTIxbOB~)gEDW7EsyEjMo4?Hg0?oPfY~->i@i7ylessaF2UJt9g`g~"
    r"u4BX=V_l=`w~Rnx^QjSAY+wLDQ79d&Be}ZKQQM+e8ZasWkaT5>Rg?SGq~wbOBR1g1sc~COH83&;5F5FtBDo;R1;@-|qobo{;8slCHW@?fM`Ea(6t=^)xjSYd"
    r"IZOBWxjZyUN}Q9UiP6!i@zEGAA03q_7`06SJwoefMNICs0R}SHIMBqm4UEKip*5xuTA>Hvk+F&xN7)UWuuU!U6RkFKlaOl`(I=lV`B=wfOkQS(n{BpJwo}m7"
    r"Vzt}_92y)M8!(Tr9~}`!?W49>bZ7+bnF(JcR4QV;H>PYWKMm89a$NzJLaPA7MQ9z5F%vsucoGna@nsb;rPoHV%>lAxXu?Knh(*UnNs+O3iml3fTA72|I$F!@"
    r"$$^vQO&>^Vu@+noD6|3TW44Y{!Z_(v%4}pN9TKyd0m%fG(6z#NyVykbDv!sU@DwsHla~5Wj+YX2CR>fz4rs+J*hkA?5a)Uq8KxsPHQrtk%kx4}n=O{xwvJQ)"
    r"8R(%{9=Tc%S9!F*G*D3<Wr_`WFbOTkG;L$HQ)9N62G~{+%lCF~7+I7}wU0Vu**k=z6)~;1dvK(CNCcYg0M}Bu&bx^6+cu6Y=I6J?@OW!XQ%<HF46WA1T=J0z"
    r"A2D12eZjg0MivSCfZo<q(8JJdUYT8h#}aw7c%M81Gnqg}fs!u3zYC!0owZ6AE+V8AfM0Df)N~qSOnXc31yROyY#52<3$3<}SPl%oYypN`t8MH#qY;B3)uPtc"
    r"R>A=t+{5FGIz@TxmU6QL*i`^D>dPx)2Ja#!-$vj!`7ZP>vgF(3U6he;vv*NWzKgtz9QiKxF7o8t;$2jbZ>x7vNxsXyLW2J>ZVWgr*eYXq8<{N?F>lJvg5=FP"
    r"@n%KJO?UF<LGh-|i(<LutI`QXJtLAz=uD;04)oaoF9*;^z6GF<d^>?Y^6dip$hRBlBi|mNk9?N^edN0o=p)}{Kp*+8^x7KefUWXEv&JzS2t7R3M!OUyVI>)}"
    r")!tZDd8`WNV+~A&F54=-DU8<%M6h47gqcuZo9N=j9Ik_mxL8fuq8#fxMnEVMDt#&JS*?uUYYR}!15le-rsLu^VcM>U3xT78vs5W+ZxZSj{a8<E4FW%afR*uw"
    r"$ueG75es=M4Gk5sx_?#_2KFQr4?`EB0++4Q)<r}Duy*aKQ(ZzA$dD0O_(1Byid2WOUI!eGfb1%W8K9U9#HouGTU4XgSXNv4j#HI_&DL-V>a0&MW~&tIi*Z70"
    r"qO>hGMr2BKaO8~4CbyZ-$lP+%Xe*JlDiGQNeM0CQi*aq4({+qUJ8@N#wT(@|poB#gZp+%n&5$1>k}mU^aX<~^zt9PNEI<pLWW`do(N>_o6&evlnaY6>fzFV_"
    r"fRkTTE7VAka1kU}_>?5+a$7JE8WOy)0aWgmcp)?Zn;Mh1Vk&ySQ|Ka%l3r{|vXBrXayo`Kj8xhhU_mF?OF$dJOX`Xk=Yp%Xsk)2Ui7SnEska0&<eO74X-jn1"
    r"7*TLCNltWe6y!%G;bLdZ&^9t)hBejJFj~1-jdd_@Thi{XHxH!UZC&x%OFhx%jYY~Y)nL0fR$qP!a3f<3h+4HMbZBL)8lLE&B$M&!7CAo-3R<g3IvJn>OrJ`a"
    r"d1C#Y-bEFxHHk<5#Ub7Ge`*vHnur{05I|I=j2HW;gl88B;7ECbD{J7YzT7TIe37V0vS2N+Krc>v&_-Z}Yb#?xnC0tMfp<f7Sf`DJAm8JSh2g80aIpi}ZR>=E"
    r"H^HqwFB#CWUdZ-)Pb1U`nE}XPk{R@##uTz1G88gI%5*_y11Uo?8%Y_G*+j~a%&_+i$ig<rjX)05+^F{q7GawqC&IRna+u_{l5#Y+jg+Ig%Sbtz+fLf-fXo<a"
    r"lVrw8n<O(q+9a7tQf3Wgrbro**+I&X%uZ5<WTq)z?U0+Hc#+&J#f#*2QM^cQH^qzO_E5Y?ZZE})<n~d#NNzvyxFOkr2k2ES3fVa^+XC5xgz5CE6|UxCt(D3g"
    r"60@YtVOj=DWsbnZjmcUsr&sieqhgjkafO&A#jk{VqykroSyJF?F-r<8K-s2beaGk(Eq;xdCB=`6SyKF3cv32GLd=o^*NItD;Cd+AoUHE#dPR$$6tkrGjbfG*"
    r"zX_g{3fwGaNr6*hmK3<fdpe71wlU6pTE?&)U^Iak9BnO+DR#tI=fKg#VqJm20Q|;!P$%*2u-1uU^S~nFTc1U!rN%BtW#l5N?vr)Of(p07$jem{Xg#xzY2qq5"
    r"tDJ(=tuJU_)V!GeqVh#93Wj|az%;EdfT5fCM_|tr7fk!26W=rl^ZKR{ay`|)SVFGPDUb+2pcyZE2<Y>Q;|R;5H%)Fx+#r8Z^#HSmspCpGlU$xtb`CGy5R=^o"
    r"3wiq)`4orR+tI)Fw*de4qP@hI&$tm<>S5kmdY7qQdT*&G?cVv6yKga7m%7j9OV1C(zh2af>zA&=(WN7aYqkj=W7{y@_dp@A|NFtdpGNcO8nF6*gno%#_y~Rp"
    r"zl`5trkQ!>8s=H%0;^;P*kkM|_FncA?C03evtMU_!2U!g$a-Xt$R3wHEBlJ<d$PaF>*Ve7z49yMH^@IE|A_oC`7`n_bC}EKnz(h`mE1}0Q(TPu0{0E>Jg?;2"
    r"`NRCR{B8UL{2TnQ6{U)RqD9fG7**_0%qbQWe^JC$T2;5|deslJ3|T@}RaSl0y;+~g`kZ>LdZYS?`ZMa&>i4oe*}m-N?C$L0?8)r?*;i$MJ^KgQKgm($Y{(hQ"
    r"c_in%IX}wzWzK))7U!1c269_+&*gqK_uq4Woco*Hck)o)BYBVKJ*%12d^2B{Z_D@QKbQYf{>$2c_7Pp7?jGH5b$`=ieYU<(@6y-k8})1Tr}e)om@L>|a8<#L"
    r"1$P&GyWo|Aw+h}i6c`+aN<+lZX;^Q#%<!t=O~W6I2BToyU>q~f7(Z<MnDI&DIpenqapAVYPZmC1_~pXy7XHZOH$_dyO}CovH+{+!GkwAI4b!XUb>>axcZ;?b"
    r"y;NLUe7N}9;@gTJusAH0mWbsYE3$5~US&OFeb1(_P1x?TJz{&@_N?tIw(r@_+kR!Qv`6fn_Jj5>+P~@G9YIH{qtCI~anf;@;}OT>LaDGvcu@G6)9?JS^NY?U"
    r"SFdZq^)+{ad%gQ5kH%B)x!UuSl0zl0m43GLTcv*~t13HE_RVr@`KIzed$)P_c<=K5yrQpSrsBGaPgJ~ESy;KZ@~+C~DqpF5qw>9~{HmI&nX1oKeXZ)xRq^VY"
    r">Z$7e)u-scU(^iOyi{wi-Cg_X+AsTZd|}_P?}+c5?|Xja-{L>zzbjA|7z`e%`&#&Sk^IQk$oJ}J>mO)X*YNkog~k^ff83;K>S~&6x~u6-)0<8IXtp-DHy>_3"
    r"7u7}m(T&l=(Wj&5qF;`FEBZ?G$1R4I#+J=3m$!VZ<;yKUZ_RD(YyC{?S6Y997$m@~2*BLnQ6BO}OS7>I;U2O-hh@wRjQqM@Im=)i#(fAW6;O=VXf&L%u-vEh"
    r"X$6nKYkeNK+rx3ZaPH&JA20bzN%M!jS$Qm*m&KgF;9gwBhOgH2=jZoVqopOWHTGGUg~Y$h<0)nWtpuMTp6V6gJJaCLC*k9(l%Hh!Qs56K;k)S$BT&Co!n6SO"
    r"dSpS7XvmB?pgtd#x^BcF8Rld&P>5yNNy-Ucp5TO`03Oln?JkW*p)`xU;5ognz~|Eo4tKyG%H&LGmd|Wx*<RniK9fZ%uRXtTQ>3EFm%^+h&c93IJex-2=acYV"
    r"5-n=@hypFSVBj}L8wlbGhMk7>f|Dt@X(dpFwo^KgOeWv1;u*O-EC*t=`I<a<Dpw=^Whsk+AiG}B`)INU2q_vteH;GllXu_!Wc)WLY*q7q=KSuj?0aR;GtXcR"
    r"zKr<od!c<Nw68%Xz%d*RDlqV?2k?-~82L0}+2!W(b`DFd6zs)jlTnus&*j;9rJ>xX@zoaSbsVp^F!03*tgkj0@Vf;;lgRYGIlIsiDvdfLyVlH2)kMOzQ@cXV"
    r"&7ob)`JI~@HYpi-O>brMWj_2=pt2%x;oW+luNk=21FJ$2^A@tA`e+?uSQy#z<A5D2mmLH2@Hpr_O$0qO&H-<mQ6EM{=0Zb$UQV`3fvnidD+|iy4!1j?@dtx|"
    r"W`SM+d>ou!16>cu`2b(+@0tmRXSzCPBF92LUtOKg7djT1Q3b|ZaZ~Gf0KR>pkT3of@(I_ZPbp?}+-6JjVj8UkpJukv-S!?Bw}g^vbXQcR#Js!|W1i{hj_C(R"
    r"qCUjRI2p?wN1R;7$&VonvlbtO`HMk&m<0Nmal|k{sa(#FBc5;O`^-`QicgWv_DeiA8r1+k)u>9F?{a8Mbas`}Qf>%H{S>-1qXeFIu<)H8V{v`JG_WO;Y2oR1"
    r"Wl>Yvn)=tHhHSm5C2!w`6**{T_3mOJumZn!5`HD&=aTRV%0~uu!-oOJY!*ysPt=(*Mi~ZgmnFuiUYnzaGAg?~F+K}`5TL+AXwi@%+5Mw+dm9?|uG_jb7>x$E"
    r"GUvlPJK}%tm<}Ik4q{E9nY5;oTFXVnC=~U>6aWUxFlZHWIkO#_q;rGauD~oCW})5UBD0AMKX@X?uF)uo*wqMul`$aGwY#My9goeM@!DY=$w1~?!@v_tJLQ#D"
    r"8e5_q`F|0XFw)76We)A3s;HO9G#Qa;>7tCok|cvtSyYDcL?~<Q`ozBx{A~Pd*ckr}u4m5gdtujW`^c!EbyE%)q**tMR)Ws}*(<@PSAp+LgFl~ykEg-UCE*jR"
    r")HBI!Oo2a~gzqNh32#6O<O6R^WbI1whC@8ZPiC-4sYpnBC~YF^7WpHyHI+>nYgh``YNX|>W4*+`<yDJdG5{DB047RQ8g*aXOL8oeg=M61B~ogr0%2NiSTlgX"
    r"9)AYc#J|s+KlIX}`1eVTYhcD2LBa{BDOwM*nqwIvnh=pq(;32=PY7$PrMM_5t_3V8{)xB_z$hh446eRdWMBP{Oqm_@#lKAM4et3OfS_L}j<mlVX<ADrd}k7#"
    r"M`%jI_b^*i%AZTZC+JMXbVbdgW1q+-n1n2rO*5Eql#?^k?8_MQ;y(fY^)7sMVd1OH`S|O&<boTw#J`l7-F;9e*_DP>kSKRq9DvFERv`tiQcTM*nd53D!}DRD"
    r"Dm!`|l-Ft!f7wc_IKzQ^H0cG}qQ(~xdfVEdUGnkOuQJ)gN8oSx!e2@2`1BT_mC{6c<5}hn&_-h1;*?exK`aPfNz{PgL95R20Ko!=t;VO{eD~e>Q+MAzhyOk|"
    r"7gx+dOSDGXQdyd=nF&wyS|)sF8vOYrd^`<)E(xDlrJjTiD#9O5!gnVqUn-%Ln~*<RBhB867;uUCo5F;Q`780{v&p%e;Lh^oP2%<WBwo8Dyev!aQoM3ed9(y!"
    r"(1I~@9A+L}9MQNeG3nG<3eX!+F3y#U(+w7PI=f&T>NuRU|JsGdV4!K?TGf>^!RDqQ!(O;Ba|PiDw7}dzIpvo){wGnpfiV(>mer^tTE=5ohI>{W{c5Dv<fo2)"
    r"t&i0Ttf1*x*mTQ{pL+6^J2%1<cnz1uKNUZL+u~oO+CUzuAKDE{^H8K1Y<<QH?aGlgS|rL&=!P+%8;X<0<Vdd3$dpFfl3jnr0uF)(e;*lbd&sktmO62?;Xlz{"
    r"m+DNy*8}e;9B@d5?*ZN>$~Pw9u=4WgEY>3BBF5*iHWnx+c<P``E#R3=EH;%=!OLJ4D=;zKRzNx%W$X1K(tIEUqa>u~LF`_$d-uYfcj6!x8s{5v`}^zX*Z*UV"
    r")DAph98^M7M$2>6Ea*f~F-r}h<CyXv6#7K%AQuXt14M!D(-K302-^@Vuw?NMescZLrw;QfZhCrBnF~GfbsPa<<ZHh18h`vlcxT6#_QbzS<vp~TN392E)UIZM"
    r"OSngD42VlKra>A_fksXh44<}=Awx`HL5tL^dEnbDCqMYWHyKU_U2@tsyjj4TFSwb$;`N)H@rQ_%B`we%YEF{}negcpX`M%VLWFOYM#-9`9*U`nXe7Cu95{`8"
    r"SSmAt^I;HhNH$JZyhfQgT?-2|Mmu4Us2Edxg(Ut&J$kpvTl*GZeo&+$ytD1><<;d(wTL@#O-1QpF4Q+{_ATT5`6O-$8<4Cdd9Z3`BQu#h%j={Zr_9;h9E=Kd"
    r"Ip$omf<xIjo0H}(bR03g040y4u8B(}_Rd~))htOqzuyN*b#xal+jaElZ2UiV9o-l5;iiN>F0E!FKReR-oB>Z=EmPq;)8Nl1;p3~6PsmpSFHM2(NGtzv5-!SJ"
    r"78#aa2iyNop!pYpmT@?$Rbm-(*o_9YTrSfAzvL_!R7NnUia8?vPEuWijLD{69@Zmj4K*`hI@w`V;2Tm3q0BO)QJtk2G-bgem<x&Pz@6__z%Vw1B(57mKAv)3"
    r"aCmsFMoU<)B^nA_VCXSlHM=QNJkzPaYIdN`)%GQG#24D-3!O8U+)&+un<fvJ)LvB)j(>Ubu+YNz<A28kj!@hc^1T!PqIsDEpHFfiF<Kl;|6p2Sv=pOq9P5r5"
    r"fK*i$W^o}#9MfYKi3f;s8DfzjOcLTrfhYiyxZvS}xPoc4O;kWKB<E!EX(c9OlEGw9W+@ns1NBYC&|zs7QTV4tTWL{(TScNMQYsTA(WM?D=$EHGgrsMr)%M~?"
    r"2z|jzJ%W}W=*_|kMat7)ieLIcemmIFVd*i@!N^mh1Kn!1VB~gM%B|%_qJR-6O>Ry$OxR*vtcD3|NKV)SgD;TguE}9SY4i8F&i?*RXH_91$HqtRxZ~0IZ{$p2"
    r"mE7)j+aYl?TkzDDnc`C2!0xZ?`HwvtbY(@ms><+GSygpu{Nb`H7%9Edilc_HOSA!45<nf8CWAep;Y%`Fug%RSi?SOeo-tu76B$R;!-V_huWO0*xAw@9KvPrT"
    r"2y?z}M|=B@I<PZNMt#00wAYu?9<lo{==~VDC<9ACMtmbg2}szVi6)(P&;sbvpcg$zU~MMb>{~cFbHx=iCod1y*9R|W&fj)meEh%@xFA?vO%^=V4pQ9)b3qTX"
    r"pe`EFVZ;(Ys7&fL(iolB&6Lzerq57-kfo?VFbHHmdun(fSMG5LY32q@Xx_l43)2UtSr!b9@N6gf^k4CgKNPO54TsJ?9-L^!k=BVIe8<1uI%xviE9}D&UnJs-"
    r"f87_B`k?~&k^|biFIug{j4bJ`CHA@08(h+5YtU=JDn~gQgI(f{*dILAk(PVpS8I1StZBUC=Hpv-1sWRtyO{IA@z%9_4e{?_NBk%F&WO*~AZhOvRK^aa$@WZm"
    r"Vh!zuHMD}Rp+jkFXc#1t6}VkSJ#jKQhVDHMV+weC49H-|VU{$BdS=oSXDKoj7U-0`T!zYUS<(|HDVu(`#{*aXG&4_EU@(Zo4_B?*-*{D9U9h>-J<-4Q%AFn4"
    r"byr5Jt3n=O$Kba5Ju3frTTLWf?F^|3b^Cg@?XTU^SmyVYI=pawbf{&F*n1RfO671G^_lSLB$XwU%6iF5$NJN}baIXXMfNx`ZW;C>FCE9p#$o(XfsyK^Tj{A3"
    r"FWpLyiC(&T6e)6O%N@EEymTLoi3x|@zfp%>;l|0;8M>=0)pHlk-M8t|+?8B-D{(VnAy&c|E2BFV_Nax}0eCx1O=2J=Yyoj|LN58Ah)MLvFX8vU#LUjkUAQl$"
    r"hFl_3<QT)y0^U)3m)%Y+8wHkZ-V}ehlK8`^wJRjVtmcn5+(2r+;RdXq{r%kB?`Pw`2h3^x6!WcV<De480cp38_%ak&&fy*&8t*1c11FaqhY8He*vS-{;5HZL"
    r"2p)x~P-idEkbQ=tBw12F2+1y_bY>Sfmana!>?WO4Bogfs*-AU1L-ML5wQOQ!ipJbT(wHNj6PREctVtMiL`6+8=e)bGIOead2^>4BI=q8XU3kwQiTD}ig?D!x"
    r"PSefCR?+>&R?+>&R?+>&R?+>&R?+>&R?+>&(roTE&?AHo4!XKPhk$7}Df&H#{xAWZ(2Ri{cB@{e$t4ypa$tufb6|di_=`Bh^PFUS<2{iMkCmUj>X;Ayj`=D|"
    r"3JXleme(T{#yTTDJjtjpyhHS5^4+-IY}b`&z#30t`@1BzvuRX(J_%1)=!v~MHJK3{UN)JQjXzixjiSZM`m~@afMo^-@*C%_-LK4*$#RvuuQ><ig;N+b8V8;D"
    r"jSFs4Zw}PE4(hcKzmqAKqZS|o^^2xoV!Bz7MPoFIrXQ_cPitRpMqtJLFLra!OeLt(JR9BJz$#fRXDX%#PSt?~V>lM9-8f?!EGil_;rMb6Y&TRqWHt{K#|aN8"
    r"PPB*jq)7#^)0qaq)qvblL7UCPLb#IUXh4R1V?GrPTGnR}Q4A4RfwV`*7k%r6Teqt6WNe;l+f6Tg>(*(NMkdQs&EO+=>N%ZDrE=+>i+?nJ<F~Y)tSq<gThO)v"
    r"+HRq%u@JRE)9gw;0E@3NUo^i{8`k{swd?1y^I4fDd;f{oK*j$41xq9^FJie6uZq7%D5kYjiub3@rA&BY&WP~mlkjngL;V0(Qs1mMTFPN+S)-(+K}7Z~i%=y}"
    r"=4(Vg1+X224Yuq1u`B*_{Am0<t~rGNHg_nVHAmW`^-?_M)9}lLCv*W3el7{0kgSjhjP5L^8YG<)UH^;$b3B&pF3>X>qGy6;fOrn`(|{~p-CBB;m}uQ{g=9Iv"
    r"Bwn>B=o4Y7yh0RnqfxWjgpti+a+;k5dg3q60=)ti;zE_AS;G?O3;1FA<AtDT6bk{4n#BQeP5kqQ@qJ?_$Gv{`sO<3M?4c|9O~s+;@zQFaYJ2a%cF&N*x^C;l"
    r"X#AGxK*P>pMN6gARYABwsbw|5h07@y2Be+7O!!7==PDCElm^dF!h2UK-_Hy!!<oM&;Um%xSOg?tD{#LA`Owpn#plKfrCze;vd9JQ(PJKWkBaxJQh2RYU?nJ?"
    r"h?8@Z%PdbZgPKJ%=$}22VFuAovX+%%R8>*xEAzRWHcPQN*-<69M7?T9`M5ME=s)Q<#!&>ac`VYg-nm*2T1xXIZ|RDC*_Y($rnElLC*i}C*DNXqcpdP%0tHbE"
    r"dMv8agUBeSmU4GYEAHG9J{?2~5J-xHDvYx+r@-877ABk`PNkOKTs6b<XhNBj;BFwvU3iRB@W(&UbE8pDT?nJb`cO+<i@&z2vee^pI&5SEMXSlpQLBK@6}TcV"
    r"jn7me6sUe^5ZMh1QF2EY7!IOTn<&RFbNzJd(B?G_#f62I>Hg-LHo3g5s%8Ca#f7Hg*};~IcAo3FW^b{{X!&TNwcc#CsV?j8zHE&H%-@cUHDzTrqg@}~30KyR"
    r"O|_+^wRrs+yT@aXzu>X&tSa$T6T1jFs{t98k8Ei7vr3i$lOo}~5p8YBsAvJzin?*Q1o!M2_o)w0EW{;7qCuy{$Xuwk>1^3qJg96aALmP(OCIWZ=Ou24t}}@N"
    r"KsdfE(wBSXf-J8;JUB6VO?4np4M`R8Pci2oJm!xa9KUDm;2wYQ_Mkr!xIPep3DQlY6sl42C888sGNKgBCS!pnH(RYz5cfdRHVTM#s6lWi@PVER!34p9uGvUr"
    r"wrhHUy^5``Bo<~>1hNZc$Lmz<cwqO|@~V*U7GGUe`PSWJOjE3=T)9q?Tf5Op@D0p3U3I!?ghDl{N<=7>{Ob`4E&sC!g_esW6sk~Ve!k0*zfy$4s!S3R_Rcqm"
    r"O6@P~-MkXVrm+h2?lldfrPHd}J9H8Mmg5sLxiv(%m4xRf;eC{g4C<m%J29^FR4a{ZX+VfWmc4jfCk6~G@s}9axjETt&~l}5O=i4k1{yqce~HT&*Z&xpoEQxE"
    r"=gAhX%<aoc4C{kq_lzHm_>Vn!!9C@V?4cu?j%`AVf9ZY3$@~f^@uHsS+CpOi@o9n9gnJB_U56M9*1!C?<m=f*?XhKi!>G?;$Ed_@_d2|Kof_5wWW%=P4zJXS"
    r"KG5bod?4iU8A5tqvRgf3XH!Xpz1{np{M(wUJF=D7?utAz-Fchqk?CkK(6qlh)YcZNYi*T9W;$A@Le&N?Slt)hUUr$Ud3)*by4zaT?QPiA9<FO|uM4+>Jg<e`"
    r"nTFocAtQ35YoFDqm}TX~sU-g2?UGT!^HMjcs3O896_=8gi_zXvr7JB~Q=wi@Y?4B^$*ni)jfMirC8)!?tn^;<iQOiEI1c%EoYr^$(LFNK9cbrS+2w~AzWuG7"
    r"-39TO$LsZ!R#mC?U-q%f_BREtgD#v6G%?j@&&ESx-#ujC`yO97vBxk1R2QK#bltOsDu(C>BF!#2W;t@K7?c`urJsdKS$B~>P`XOF6}13MF-9(-xXe<P;Rr3l"
    r"Me2*FmUgAdjx?b@ebinUnwS`B>`}0?2Oe1H>${Rs^k}O6{_1L<Pc=6_I)1P*cwNPYjT<*yczHI|uqW*6^M&jDef~N^cPG%DPxVv>jY$AQh>@`%nGwuNAOxgp"
    r"vhPx2671F@v!OtjpPK{188l2qhH!>O!@ewYSba!D7guzWkc7^T>2UnXNWc@4U!8sBzx}u_5UNuJC)-Z6O$LMGEmQ8gu-VkL5l?8bHr&)qWC_KS%9z_ENiFK-"
    r"nedI0UY-fxunK%A4W6Hb_pSo(Tcw_U$z~V%`L`r|B)Nx0Z1ZZEQB`Pdv=hl$vh*ECJYwZMiEmMoH_uEVg(4yCB`+<t*ekuIB`$#kB<Xc|IiSP1v0Ig}+e5-d"
    r"jQ7<Nw)2UNbDZS=-bhEgymPv)ZW{U^6p!uOm~*wFMsU@Fx)}fK>w#b>2o}B154~`zWt?=zq~~zBq*-UDo9j$9)D>=QB5Pp{kY%Jhsuj^P83s9rI1+D>+zD8A"
    r"_mD6PtzB4l_xPyhrKba!jOuUPci&k5#~(2kzw!#+H8;Ly(>}9d`&|59k#jxNk}`ode^S!rb)f0+&?McNfeTi=kW_h_0?UcO#j`McnQ>yZw$KgCF<#ujG)JAw"
    r"MOe1JmzG1B#YUt0A~T8QG?x^WkS$NG%WYRCw>$$OjwpwTX&NB@5`j&dn)g5Ct!6ac!3~p>8-m@ME9WQGbXD>D&(2hp*f&-B=EirA9rRU=T=@C$4jc{p#(d#W"
    r"%}h;5^pNyOR?q#?*xra%f)Ay^4<zBEY4H3cypO=8NStgc>1hu#Y+|cDsgI>>iR+L~&^i-a;tAD|?2C(g0KE&Ws;^;id?8R#6=2Sv-RW=Gvn75X-s}t2`Qwiw"
    r"`ko5f9>bx(5xkbZNv_$i0bU=WQ2|5v96E~>ix|hw#scLerU6P+Qp`UtVZJLFOHm0>r5HmbMwQg}vg8F=+gFau5(7#A^PVp}id~P*;r6+B_gu0KO|p#v=8za&"
    r"nE~HO+Fk)Zlm=hMwRe^B{mj@hoJxw1OOj$2l@ufj7V1G+$ce7$j%CAuE(0;4;1!c(`Jg=$C4D5@4l<&i?%Z(Ovy=>-ZDtbHqN1UVv(i(m6@^tut;R_0R8u>2"
    r"c@+Zrl7+L#Duf-9-y9SUoaA6eKn`wld%bQ*@!wF^el5!<8K2AvkDVAbcF%=l62ns>?2^3ECwVZO;Mr0SewFg_38~*dCq)SN;D4j>uCAzKx!;K$O5Ht;tQZ@j"
    r"2602&J>o>AXv5qb{7`jW9A9;G=h?Y%4ZeNuLVW6w)Ed)4d*}(NN5$6G19tV)6Im0jOpn+}gwxhvGHOS3#R>ZL3nSOv^2x_;KM5K}{Lt(1cjIrp^%iM){Zbxj"
    r"0a|`)c_#_rn`qR#8)nKo6cdm_OcjldDT%sJGKz{u_R2&(5;{^vjks)_O}yN8;>)Fk(-q)`^^?!wTEX)1i2?lF+=Vx+E;9CMz0|7}le}GZw0)_)Bz!&7Bf<gS"
    r"RQP6Q4~6qk{x-l5;D4a;J;1EY_?`p}dg8IulK>xvcw;X1+abzNyGNsy!Nd&(LUfCQ#P=izU0`YtP;<u}K+ogrCx12H^n<zo9-LqQEKoHuaFDcC1+A6Bs$oZ)"
    r"o>hTLgA&?Y0Y|lO>iDhiRq%3_HfN5S$Zk?Exhw9pw=CZrjpo5kJF*M;AOoG!<_Rcd!4#i?Bnp?mt7cfX*6s2uWj;@B>%Kxm#gw6-nsE=5)K-<0RP{H-x8VoP"
    r")<}G(^tCLLt6|CPd4{DTSwve)^)KRvtxrm2bJRd_zF1z5Mzh6bSI`Pck$sWGzA{B%yQlq)nev+ALg&SEsb0OMKT>#s2#3DjjPGO*i@nVrCcVAFvl}EY64^Ti"
    r"`jYU(-f17qK{fRcY=1@rN_2wmBA|;MCv&@=j1C%zBp)Y{lZ|p<fK6P!F-~~gGK-8xbKtTV6*)Cpmz~T^NhU~45R%;}#&o~a=&kivR{9r+8r?WJ7T!UlmT*&T"
    r"kg$bu&jtyfo^06cOH!#%QZp?1A3K-c11+#BGh(SFC1R;{^@t@&<X-G{@$S0%>Rlw&hC;QFl$Y-~zVpbDoyT`vzBlB*$seL0R11Ai(oSE<(3aET%i3}}d?*c`"
    r"pM>|WQhr(ceUB+kfe)sZr)%8{DOxe{9sV5TUmwT>D`<CzqWNkiOjVDmkWC3zQc=GE2}VkUA+<<hNF3P;Sv6RxB{NvbZbQgcVlOE+X9Oz+mV=e_Vz5%ETBi?D"
    r"z8h#4c=&?iKH;j_HG$IELHAX&-63b_@j^!+vOf^PpEFtZ`PZGAJX{o+5BA(LdD!av1H=DUcDVL$;o4Iw#ou$6d8SYDU|8aT02V`l`l^FqTir<_jTG2P-W=H@"
    r"h7OexV?icA2<i+gSF+P8FeMWrO3gDs?F5&VFha|dmc>6WJsPzWXLMtIU8tt2G*}k2TZ@ZKMzT2w1F{5{WM@X?G%=~(QR+?t+ruN|FzK;%p@g^eY-@jitGm|3"
    r"a*V0g)7t-<rO;T+Ow0NkJ+&r=V@<V2Q*p7$WU)NAzt~)8QElkNT<3;DXI`GOa6{+AyDUPnskKkM9(7nTXLSgc_&+Sd-}_09dP#d24V9R7H1n(`-AgK$Cxj-^"
    r">BX@?!(JL$I%=r+O!GFSmw{2E*CAA7(%JQPB2e9ehK`zqJe5X_+hfpc(<W>0mAQS9z+lD1V5C1+wnK6zon_AN@YnmdH{Y}UP($#<gSa5YOUj_`rA<t(<Qd!Z"
    r"tVSl$QUkQuMU~?cxDt9+yDf&$P<nJ)Bzec6nS7TsNzbykm(Zh0C#QQsmfIg*KQTEN?#rE#sCk^dKI!g__~U=U>NIM)B+E_gnLH+=XA+}QbcfL>q!dc1UYFqq"
    r"Of7R!&uCpPLWw*O5;E<wbfXO4F2i|!#B)7B+}J-)bj^bcz62>#7u>i&boBY}^7}!!K--Lq(y}>iT{e-}Ef{mhQ`cwF05L}`$(tF=v{>L0tF&H_@YRf8sp@au"
    r"aM^;ty4KIQcL$sIjQcBV0}Y}0(?qIJyr{(ejwI=ipq1boBu&i(>#vKhzao4y{vus}TR=J)V8tp&_lmnVf*8Pb5P=xR2U2ztNMr?v6M=+8KslF-riMCYlm*3g"
    r"<&dcKa-*YBEk@QNQ=vhpBq8|a$*?FI(32j~lW=jTh4ctmKXLG?sxogyjYGJ(wQFXga_a%+YV37YmXuj7*Y@=8omGzZ*c=Y9d*u1b4Q+ix8#+x^dr_g0%~y_g"
    r"50H~&lp~ab|DLvnX2Lf}8cYk=ZG?l3=(}QER4`?4pjM1<I(X@@sFq}WQ!Affu5YC$FAj}LfAj-KRHZ#ODsC$@q6Twqetqp~Ayprw2NIhM-=jfQ#*O3uq&s+J"
    r"QB(O^DX^-MAMU(V=M*J(9y0r4Na~BVF#1bqBwi@$S7TO;CnTQDS-K?9P-b!(a-8Q9L4{Db%xQPpE1aU2D&bEfXLb|Oo(WbYGh~LYjm&hk?TkeIjXm|dI{g*C"
    r"Xj4s%yD}1~tcozomdQ}faJYUri&5`vZ`|hJ*Hly6I8j$w5pJ%%@E+iLx8#M%qUSS`r^}XOEwWIST@Yg}l3p{--MdGhjXBB~+r}Mx%N-ZqOhnG;m@k7w3BZ5@"
    r"Rp<seJ#j<a@YKhJ#`uJ>n4g!e&LTz_F&VX3t5`M}6Ru{_aGdPja{v9u-gv`o{N!j4&YOGap}F{9jn=u8_RQ3COxlAvoTXxT1>&dEnpP;3V@RnCD+xVjWHuHE"
    r"iDOr4r4?*E-?EFFre#a7XFqNJi6;PoCwsTNHL;(duz#Wfa2V}rPMjUrv33{*Kcx1^dZrY0iGHLmVvb;XBA#ICLfz3dFavlC#tN`$WvuK5L?#5C8Y-+r%1Mp}"
    r"&dEiKgXb070sF9mAnrm=4aHlpvu6R?^0Xtt8H`KJ0F3AqumqbDZ2V|;%2@Bt8EQ)5subFWq#e_2peY&ER{t+Ywap%dWuq#vaHZ<-4!kM;1c_?H8{?1Ds5V+Z"
    r"ojY%&$+t{+!bZr152eBLlknbE$|r1uZW`6L3?ED_Pi=%ZQfvfq&z11OmKoJnpB~j_E!JttZn2UhTWBd!ZB!W`9P!mAgW8s3+8j<03P%^FrWPv7%4@}lwnASK"
    r"K0Jv>;*aj$O+M?l7P-oV{K8GkboC|i+>}PIJ_#R|@OQ%Kgq1rpo~{0$#<TtB^VjWC<+8GD<?Qw67<c@%rLmx(u^9JXI8W-$gL>CMy%)!`)n786&9GWL+s;js"
    r"H8K!~9M>=t;drpV<h5fX*ZSoO2CHO2z~E`?8l!QI6%Rsgt<ks^au?3yp`x`0!`h<wQ-li?E84riPLs$9E?gYZR{yU>v^ifqbK6Em4zNYB@%A%cx_!GMS0>9*"
    r"jNu}zx>0RWDlO_8iG%GvwN<IKs!4>b6ZB9&^%^>&Rvt6yUC@{~PbLPm8A2&s!k_MY`TAYTd>N}zPFx><=j;y{Mf}%=^@Z>s7hZ4^ifQeX;@_psqfB^WzKHPr"
    r"B)m7_0RaxFs89Rih_?C<64BO&t?}RCN8>-i6?3?2-(388dLEqCOY!(q8h)AZ#15GV&ribpq#dls@K^BTu%?=k8{P4YQHp4*1QlgDOiet=Fq;ThQ(_JwZge@U"
    r"jYET}aZ_>*adNcMWAfx<3bHRYI2tt<7h&YE6}gMuhJs`)j~Sa)SxG;&WOXKjru563rP4OJ+8b){^%WZnikWu4r6$zc!e&)v+dO?bLlOQ;wZ~Is&ev&j+!ZyY"
    r"FNKP1)mBr1PMco<)IWt^#7{6kryiY}XeFQuM6k1RGT)fdq+5qUgBN*qB>YzQ>V!Kx!z7t)HZvsrVzjo&*WB!Ds*Q$ig-wN4D}30<7?J$KtDPY&61~ypbZ<0o"
    r"7M+y|Z}g^xkz==g?D0EJjxg?5UnO(pXFn5v*@EgJ#pEp~DjLttkZo+}8pM)ADkMGy`Usn-U&Tz1?G~eAuwLlFT@`OB*CZEl-k0faBxkoDe2`_7J&nZaSXmiZ"
    r"U~0&=beHH-dj;F5kL@j{hWJ5YmgE4XMl|xQK8L|c|E-Y_THc#<3zqg0PhSOb1{O)T2r%IitV-M#9f3w<bZWrb;uU6M^DZx!f@C#%1cSbJ!CwWd=G81C_f=Na"
    r"fGh>GJ^rXK9QNUn3+Dmd#^7}i65mZb$b22l2@SG><wUd~xdJ4cTsFIWNRbMhM0ASXrp?F5<Fb|8%T307tJbPgkQH2c(V2dY6ylNMR7u^8@rq~r#ZP}zV<6Dj"
    r"<hMAT7D%e}BR3PlJq@)uQrpl_8~=K3!^?Jy#cH)!h|6q<>dEJkikwfE%g7Q!Mij2=C9Gt}mIaOqsWdwA6heR=xg|qt!wX+}^urI#;kR$S^@<Dk(Q~%sl^`bI"
    r"NFh1N1AT<M$y7m@B{p#4RV!peYI&Eg5EUAPe7Cquhl9)UcuD=6x9itoJ{qpBsb6T=)!8u<4m6&_zB%&p>6*r7fBVjGaJ;4NK*MtshkEHeKoRPUw&}4<UXVxR"
    r"OAi7&Kt|&=85yxZ$txtl9H`4Ul0&w^a<l32?;>2pryu_owf_(ixxDE7!LB{WjzxU6k+5&;qw!zh&pbM^;~Lf6cx5P58LA0QeSF`pkE{0%hsH(R;NyL&?N>)D"
    r"i2stMFB3wr9L|VaAnD8@ZwAO0Pa;E`0qn!%<pdghEdE8Db4&cE-#+%CXYhyP-R@7vx03psX#Bx>NheR7Z|4w;IhLHIqC0^S#mQ)n0&(Y0q!~o2Vg;JXdo2u-"
    r"0K+A_uUV+~`NDO+SMbN;ui=S3M;1hqYpQEP`0}~?5A3X-1e+BF03U(w`q;?{G!@JaN-%MY?4ksVhtT9AE`|b(ip>RfgFQD}sX%(H=a*xlh_+%#j*5!{pc-Aa"
    r"M{fUuEH~n4+)~@PznerfK~gpBU0c3C42$CnjNTZUYG1Rvepgq0LswTreHVGBC5+2zz)*n(&jLqqx9D*;isSYm8McXc7Dziqg{eb2?cQiqO@09hDH11ku%IWK"
    r"SNIW}_1gvf$M}29p38r^@4|=Sd66^ZoN6fwppIy30nd<EOM$$g@0LmtA&S%hxAHP_h_a@tEKnYB36@f8X<iPAk5r~GDv*pFOSNCw6ozTjn78&oQ*TqCCA_n("
    r"Z93c<fQtibt0Ivql0u!GAxNswc(iRQo5|W#9~r5w9f{O$%3`vo+M?qj{Cv2gG8_hzHoh432U=PJe)`i!V8&1ib)dTkqdrVeA3}Enm_@V8#}K7smIZp^&ePip"
    r"Y$VvgEs(Q^KCS3tPNjxTrQ_)*)HYkgWCZ$K905A1+p$NP9hoMbE%tx>XZSGbanke9e|O<y_${{SBFQ(9BKZbWC0|xyxprCd-F4fkxdZ#~u|Dh>9$g#1y^qYj"
    r"JD|?*v2C!(_@gyM_R-ZjP57-}p5KFXe#3%P;K=uISth7H6iiCLpd{#d-lxCs8LgqjW-T4Yo7+1_E8NF^fRAmyBhRI`x;@sG^#d)gw&ICig2DCp3j9N$%7o^h"
    r")9Z3s;`r!}DXEW+3crIHvTtBn_6><Xx|L;QdO7N%BO)V5O+|(Yn|MjfNuIeQQc{qlBuI?P?(M^sE@x$>vt-w6xMDWcdKtcAeXF&k+~Fu|>+c<0uUs4K*oc^="
    r"_kmSg>1i%6dUTPSYL9AEO7cDex0X@z9xPWTPO#SihM2hlltv}TA7qJ258C1kc{d!d098dPmn(;nQYqiAR%NkrrM%x9txbJKdHjPsG#V|+&qpZVo9`_z6}L#}"
    r"I~z0x^3oV{`67qf1x(C;VxQ3Q0hWUgdNZRld7gN8eR>%#c>55i%W7P^bL*L1an%n_))pBGEq!=hB+|8QO_p0TgYRkiccnpDyD1!hAImPd`@4$;gSp7)Yp$<u"
    r"sVz}4@)nfFt75d1@@k97E2ExKD4CuFv0yJGh~){fN(CVjNR}(OnKWW4rN#N;+pl0<_yCmJ1JKnzp1w3Eg|sbafi%4Dv16NV+}evj-16@Vqq26m4(O3za7VX3"
    r"_FUfJ%P`ZDG?>6tEyGT+$Mw0eV!IrSDvRmSfu1V~<<{j<Oq|l>M_iOy$3eqGWY23F6j;z$8MF&!sram6>D50oC@YH}%T?#Fd=@_-otJM*8R-Axs-o?g)8&6s"
    r"&FE;f)M_=GF|w9f%SuZ;Zl_?knJs2ZaZ&mtBgYm<A80S0Xg+D8u{ga$9%@|MYc&}y#YRiVy+0rD`q!Sv@1}OloslZ7u~4rsYzo!aH_L;iHTCfW<PDCAF2d;L"
    r"rFZeo=xHF$6g3bJ<v5ej9K=u|HtB3hXs2a9Ul}Boue8+fFD>;!EiWvM;S=aCvhs=3S52*3vIo?NLG)-4sd_j8L>MNXitdoI8dhm2H^A!uLg0>`kKx+*_h5CQ"
    r"STWUrl|hVOlVYQ&OPd)di%K)om#qd#rBNHQ4I-*sMpP4<hIV;vZFx$<H&?n{m6a}cWqdFBBv;V#^FYZdXgM1uha`#&sm&++hjb@PhZs3g!zPzYPyw0)W@3&e"
    r"2h=Ww9Lz*@3S!bZe-;SF4p&vRQ|GL%axDPu_@-*7vznv}uTwSvcYL5nxKNB*rlmxyq^~vw!&$~NU`LaFDlQ^MsnbzZT3niHnkp{}IIyQ(`O>cNZ%sCv$!xdB"
    r"XQj+1rEitJC~9^%zyh<clq0&p>r4NQkHaiyfoJ=~$!w6Nyu35fWvvX^_)xEQTa0>H<w2N8`EnUpzDk)!o<|1`2LmU>`dB`Vv+w5Il+$5#yR8<R%VYfoelM>4"
    r"jjOoWMH0oe2XHN?{hK<n>eIUR19hMl7n631tzhyE<?PA9pG~xL;nSp9Xl))i^A3%|bfE8voN<F`&vLAcD4)doo=pk);yC%Z0!-Rgd4f?Nq;!~;&ixnaj(Vhm"
    r"-0@47B=7am6Wy)Yq<0k9iSAZlchWf7kSAroMASifeR@}Xf$0as)OXJv>-IGGHaB$AUa`8|)?d63^i~882gX_(w*~M(YX3|@|NN5nj{_Z&s3O}tgeVrtIaWTy"
    r"r}P=eG20cQqYtPe1rdpGzjVpbXd#(1cB{FN1nB2DavfqfD=+S5Nk0t*d<Ib|C9dU-gb1<oMbh?5l%@`Wz<3L#PNbE1-(E&b_-1^LCGW^WWItjN;d59i#n3&0"
    r"{(zste@g5X0cbQKk1-ld700eLxfWitCJgBh^b-=IzX~_O)G>Qd2{K2GF1xL$(5P2~Vu00T`wSh?<YA~M<N>8L<o0+%h5`c#GbgVW<b$D*f#+bwF&KEsG5g$5"
    r"XO5r?l+ForCFPuAr-JvEK)y7f6LLC-x^fIkr6Fgcep2Vs$aBlKm*y53s!Ug0VX86|<(6(Q%av<fx=FZQVKh|gP|7=;&B%(b6k{Mta+C~Ks~8{>O_NByy53v`"
    r"L*^t;{9g6Fd0?Mpg|nca-2_5zg6y5S__0L6(WnK{7c7!pDN~_%79;seKn-~%AX!{#^6@n31)78qd4X_9=ymjLwr<+t7;)SVsb`CIc&B~DafiM7cI)jgY&^U1"
    r"1^5%cu=XtBd&AOQOcChlEHc320Dv3F5_lwarGquR0bh0^{)v6;lkabko-tqY896+IABcbQ1l}e-1cg4kbQAt1y9VVV?hKD`ZMj@LClJze)bnV-zr6o5pSgc@"
    r"dV2Jz@ZI~)-1{Bp)%rVjp4oYa9-f|urx&HCmE>tdAV_@yo`C51m?sZH1xFX8hpu*h=iW2-eHWhXSo#oN0(_mQCE8>F-N+20gE(Nw`4ZVI`DI)%b;*HQBp;<a"
    r"vUFPqMzCPlYxDE6l(0ZKu~RbsL!qFw=j!per7ci{p@0lPp6BRv`~1jGMXt>0J#oV8l;tXRj&%53B}}foxv8mHp39cHeEY`-?=LNzFDv;-|Mq#8<6&Q$LfPqm"
    r"*zP(+cs088Ax29vu8RhgM5iNO3K%@(gaCb&#WW&_jwXT&k$jN+crhUCvU`^U3kiZD_cF#5Ly9p$m=i{Qt}>a9YX}A#IGwD_<?DzHmvcJR@X3?IDjiq8seb<<"
    r"m;GU1mr~j4d)VQcFYgO{Wc~cm{lNh*!Sng0yYTk`Po72s0|bx+EfZG3;lvgJ!}h1WHpHM2-=p|EHa_$a437B=5%Q~$H$qJxP1ZzytC;i%31b;f#8acpnxqi$"
    r"8y|WI8~4pKU!SL=^H!XPzk{y_K3SsXi?q0uL8=9N@Kzkfd537+we%dr(cgu}s2ArkSs%2XUi<>Bhf2XbX5@oBr-A37BzcU?sUu9$(y!sBo7x<ge3EG026(yw"
    r"zj<nIj_Sl?_#X5jm>vI`Hk*rb4Rnr+w!X(Fc{pDVDzb{rCyeG?mG@&;=a=PLBKi6C#kxAf6!gtT{1}7iJ6^10H&}e93JLVXxDNH@<sp=3&9fQ}w0ffRVDY^j"
    r"Br=0cc#u`;*9;0NvMi=+3r)GI@~I%npD>zovdWqB>5XTg0=>2YKh4OPH<1V1mu_JCF^}yC);5$+Rw||+Rw@z*Of$fzm+)htr4!5xqXkJ8)uFx=USuMRZ%$!G"
    r"CPHM5ggWnG&a<Rt#H<z9NM<cvBN?PeB}|l2ke~e^K4=vW78<5oqqIj-cn6)rkqxRW4&)7a4Q4)Joy!AK-e9Mn`1z+}C(oXZU;lLM#<OQj-hTT}e<2B4F+wYC"
    r"|4&*WhdFsW{lwXer*C>X7C*Uo`o^bY(2Dp6l+NSNfu?gFxpC<!r~;QBA>;kG0Nqb@Y2Yc7)P-pfOLB^U()$<XNd*-3(w{I#-Ajj<BIYzKbOL#kzAZmX0T^3N"
    r"T1@s|iKhx=01X&IBwz?+U#1{{CDNcPl+z$PX(a)5pn!IqM-!y+puC=ip432x;`}Xp_H1e1vX{MzDHnut<|=mYmYY3-;JNjB<-skdwj5Mmf1P4xle2=0e}=1Y"
    r"ZkkbChc}l66nI1tC?yz|z__Yqu0}<W+ZDBuH=+SQ%>`-&tRh9c9Fu*+9$gND*TM3!wmW7gf$}oCC5Lt-!|lZ2erdx_ygMqRn=+)_;Ak}4QtWgTmsm=?4!P0@"
    r"1AvAAdqVUV4?+eS8*Jd|JT<sd{ic5!sjP3P+|;(gYTeW}QXOfm-q5<CI4@^7{@*pNtu?i6ZTpAKX1HI|*jP2(K4LD0`!x|u$S~a7UR&Ev67*OYddAA`1Z}ni"
    r"RgpalPoXwX#^5TqNeLvD+7-}6h=m0S6L}B%IE*S1)5WlOm~4cRF2b~n9LS+7(j~gc<Ac5kcqE^&*j0Xy-XM8}Nlyhhttg0a_QV`ss4UIjv~Aaxrfs|NLXUlT"
    r">-_jhm$2q!X=P>Ut=B8|jJRqPugVJ!4sP75fX>^!ab51Wlm&A`!*h!3m?s3k`drS1C9cNp3MwVfx`BBMm7~^ZGX{kgC%0gh-&2+H27VH3qr{15n{rfMpdr3d"
    r"jX``Pa1#^odtgniWHJu7>quy_UeHnd!mjT&)(XsATb@lHp6!~xT6PT+uCA#w33;EnxvZ%eAG|TAthO*Gdq!X86Y554_iZf+_)0D1rA0FemA9o#Ige7_f>T8H"
    r"QPecx6Rb=QlU0(~3|ZuaFe0y&rtc0;#5NV7BD0BTj>e4Grqp1DM39pZXjojl@yX>k<~(`h;^N}5J=>bM;ls%n=iCC9d-jNXM_ZX<rVb=dZ+EPSoMi#|FC(WI"
    r"iCQbY$G)D}Zf0`soEcue4L9ifrWxYS%*lA;bSNeG>Q86RTz%%u*0YDs!hfO{fecz=Oi-RX!x1eIW(3R$m=B=&KR$T;_~5nI4PJL*{k8M!kDq}2`s<FbKS6$6"
    r"2?=1;9)jm`L2iH+h)9Ps<Ww5NV^&Vyq%N1qsP-oVQ&J|E4Qlepc{GDQ&#W=4bJfX{Xvz$q4Nu(4E4iEgg75r>l*Qkvbi1mmT<*%}=jPr{I&WaYuSfSnKgIz^"
    r"o<<ZQ8O~IqsKcgTCWCvtjOXM@R{~Ky<dD|mv+*8$7T+>I|F`*h@kC-Bqh_`sHSkGA`4n&w!^!P&1?2i3?9h3#vP!h^pWqkk=1(fsETdN3c=(lt%x78htjiT}"
    r">E#?Xu;h$79>p)le<D_Z9d)lPyaF|3GmKh!lI-{aQ8p$5eBLA-nURtBT2Y-NMiFt^^JCIW;LKn*l1RPfGHJKPlTI10iOY!2Yx^7>BadG8%>3E2^Uquc>y#gD"
    r"V4Nf}0Y}g-&<G+3EzKegtjn=ol0vXFE7`D9=+pQe{1I3QJ0(95OJ(vL)#Qey2uO_j&18Io+H*4V#%MGv^|jTm01be-BK~`P=cjL&|2q`%qu(=5{2GkB8KT>X"
    r"?U>1;4D$i(5AqIHVmY%DBwzxw>&?+p`qSWyjQDOrn#$>(jZ|8mD2+&2aRR|&=oIpu0x$W+Lv%P=SYNGZBMXj7R&eO`{(+X#pioq#ckk+Nm2yk{jon2hrRMUr"
    r"$qXT^9dBTC^t_>mYNSO9EWZ94>^)ebMT3uobx^XYBbfeNkrWx#{?ySY4sTUtF|1m#9dE!V<5&Jl?@_5d`d^7BuV_RC!=ZO6_t4URGb7ATsh7)&DnPnCAcga&"
    r"u}lTRSw>HgDiyqPHW{s7*P8<Znw`kzvJ&U!{3{eseMtv-Q384I19^~}$i^JkO3t2^S5=Z=2;xNx`YY?J>Py_V3VVeZ6e0Q5sFN}mX1^9}z<`^|e96b1emY_G"
    r"_!_R@zV<$h``cRkasPQ7-yCNeO;(Eu5(ZdbTU&pBo5^Z56<V<s-?_G_rD-kw5S`%oKdt5#vz30tEz5WNtR@j`vQi5q{wg!VzQ3A%&VlKnv1^!-_^a}gf4ok9"
    r"d97h7PkMr<GLrmq0r7MQ$O9{174kuudejVSXcy{6{b&f3u`MwECqb6)M*Gn`x}5$B{dMR@bPKuz-Hq-;5225uPomGFC(zUA40;azFZ3n!68bmvZS*pF1^tl3"
    r"CE@^im#*{!2U0Tpe+0%9HC%YBA@TQrGt0i1gf$%fznVq+QpVo@&5`s|^b7QB^n3JY^jGvA`fs!ZGLy$yI2UWN0h?hi3D|?naTUzf5U$6~xD9vVZrqQD@G#zj"
    r"x8q4Xjd$bycphJlufo^h>+p^E7JLW38{dZ?!XL$-#Gl1a;HU8!{G2#$g^VP>1S~N&gp9G0_~xa2YFR@HECDxU)MZ~`>?L5nj5_5Xunj%~H+u?xsdXk`sY$*9"
    r"E-S(KRoczu)k^$Z=~?+Id`Z0)#5s9Z`iEzhvv0yjd@IerEoSJ)(FW{Y&c|OB3wudkEDWHx$wvd^VfMY9C=6xdwg&tuu}FhhNP75fxQ0RvVxHcnt<VO@gRj!e"
    r"OiI0Q0iS2dgRdr#k`PJaP05k+$s(kpH&c*3n#i0@lM(+v`9r8QDV-Wo3+g~?Q7;-q8^NmB2G;iu&=~fjIdm9ZffmrU=mvB%x($5@-Gd%LA3+~SpGJ?Nr_dsL"
    r"20f3yh`x-zhQ5iui@uNk1N{j7Cqf!YFa01XeWf4~bS&K9Q<D4=*9IxcrSHr#1g2l5tRdt6YVGMWV3%g?(Uku%5-+-VJMkI6KXD=5d|O&S(n=&BU#;5IOFB<3"
    r"@%N9{Wrw8f+5bb|umCK*i)xt(<`G!oj8Q#3?oIUhBN!=p@-sawM>oAvBgMcl9Jy_9@V1fBTL%YktxaS`0f?BC`mFyXqFa-PQK2Evs<DbqaVs<hIwx_X5T%nk"
    r"B+{B5U3a9t{m44{nTAGf0!luiDLd%s4a{3GZ$jjxk{R<X{goP?WBFMUP0z?VCM9x?z8s&tO0AK^1!7cNT^1@2mALIz@`GV21uDg*s+B^EQ_jaGj%tg?mNJgY"
    r"c5J?`tNqx>z<krT{=O}pjio^)Gtj$!>*VM@!7d1PNN2lFY{o;IPjoi!T@(Myz_u;DySq0zEM05+XSc_n+BUr%H&vAEF7?7kNd?fTS$dZ_05p2QO8ZEZo&@na"
    r"?G_nF4@(jQ)}K5!%gZ>hzmI49GMe~;+>73pTXV_BXc*hYugoniA#Y<X@t67qhs|m%&}s8>kOzBI%kN+dc~ZJM<@NEzK`eN9+V`Q5M`GDex9=Zl2fMv$C>R;8"
    r"nfD47w_0_s=lJcnT-U8F-db&`(iR=g@l@2PW=C3k#}pPzy}5c_S<Psq-0!yJ*s}jRcJ}!xV@c&qkx6){y0o>lns_bhU}Pw0q;?J}i+ZRhU3}F!CzG>u%Q_3J"
    r";;fvkoNP6TS#)Vg{G>r6b+q^kYVU5Go!vOmH*psK?y{bN-fiz6WN&}}p!mkz9gGEfC4$zVd!DV;F_?x9k`t)5^pn60@#CPK$saV3Cw{lYo^cF#g@RE><{99N"
    r"3yBAS-Gbd_G1CLU5geBG0m*KOc>L6paB5O#;L3+krJq_Av<1?6ReBE_Cl7Pi$e@PG;ON%=Ep1Kqh;wezy=_i$jjYn;_EtI^`vyn5>P=1FBeP6-u*BY6>T_8h"
    r"8d__zmf9ON`MFyg>N_|&U(!_8x23<cpvYx4yZHjmWsTtuAVX-a?catcl))N%Ew5Gtss*2%*nt&jA5%`x3J5Uvo)Y~Mguh|L@k*XM2)46Ad4R|vIVR^+Vb;s}"
    r"S)>5_no-DhWr>0*iwY(c6-?%6z4)y1I5oT#$NrV4N27wvNsc2lHbm-tHC2_~GH0`^xyY0+Xa(_DLbeoe=1PCVTteO@1s;)jp=BFf@Ta_Vl)OV1dwb@i(fOX<"
    r"gVE^0-iFP!wVNC0XG{H>HT97-y~ReO#bPuT_paI3uxHJ^YxXoqU$s@6!uN(ZR#$I?uT51OTSG@et*xQL;^M+1<RjFIkSvY2H86%JssCieOWqgUlf^TM!_b)c"
    r"pMg6vV3$leD@8y~Bgz}J%o?W?qez{<)>-4MsjjN5@VIOigI?r`dR3mdfD67fz8Dg}`fDHuZ<42n)7TOJeS#U}bHmZPHmf<>6RNB>n9YXj40gN?JXq$)Kk#Ms"
    r"HMVN?y*J<dRg=MB0@P1|&GbFs1c{0ZQ!ZR;Wm_paj?k9sZT;W9U0rMxRTMsR2ig#!vZbZ6C9t!_-JxyPmc~{C24SIL$x=$J6ljRu;#x|#+orpSHPV#Yn$%zn"
    r"ng(Mu##hRt!9RR4MB|H*q){Gy^1(`?iSp)*-#IhW-EG%)OQO5EKYQ;z-~E|$znQ&%Q@G6j$eA-o*aRCIf-u@#_u=;L?)JmoM<cs<sobsz4}aXZ-_ZtTy}~Lp"
    r"vb+c9{<ynhLFLIk#MmsLbb%Wm*S^+Xv!?$3fo<Sg)oRjySI$(cp%!TsQx?N&r<p@>6H(w9?cduYf0dw-=l|3&O(STU)}OF~_>nvD%rm4}lgK?Jxx3?fE3VvG"
    r"+WywOd%Ri>8<=fs+HTZ+rO#e#;g%X}F8k)7n!b9KUye8qg!GyaaKp34FT648ASf#cgu8-JPJ09+Ty*-g$i?#T495Iz@YRfUCpDH~U_fj3^D1P2zsd}!4$--a"
    r"!L2Iv39qZMd??Lzl%~vU<@H5IPs^w*H+qT!@D1GZ&17d@iN`qiSgaV5?(N!DfI|0ikt%aYd@?U;@;>8?%>XGDLp`j=)n)s2AZ?;%LE?9SDs4KCZ=8O}^GUME"
    r"*FC(=(}9*n2DRop5(%D0P4ueEC!(x(Q9Q+3ovOz^rFZ;C{oR`18;k8_Q)?KtFsdio%I68UM)wE&ykF7J`w}fvU9l(hYT8Ca&V7x?k!xl69QkwC(lvf;r9M^0"
    r"!|XEN?j2O*&1y<&_a$6TVmuoltvnBGt={6R*th|W#K+B+FZRob;z9O0XYgHlgYUoW4Et*~?>P2U#Pg^tRok{0exvyrxI4GQb;><!PpH4v&<CD0sx4DHrDl73"
    r"A)kh(oYY5<#MKlftkUhNth}e906;IVYrE0;-lRUVu)rlaYj3unwLdPs1nXJP&b}};{QI?QkWbmB-9=SYNv$H^@Ca*I++EKzP;5O<CHZ_+ay+8oEgoXf;+|Mw"
    r"rR2ndx@cA2IR&Sm&b`ZMNKI-B;IrIb|F_k&HU&NBUH(qUj|lljLOR`$2{o(TLtDE$`w?=-Hnp25d%4!*>@l{gbrU@OxoC648aTRSe%8&f5e$ce%%hIW{ES>f"
    r"`e!Aqsw~ROjG5zQy&k-LYxO(dA|LDZE+0cOU6Q27!;U0)7?O8IvYh`Ll*+-&`IiBie=Q#nuLH4+TVzEZUBaP^;BaU@!ixO4ggb%YaA!ylf;(@4J9n4No69(}"
    r"H&HK~sRs)<^8q;XSJATOHS=ZZT=^i{#$4GJ-Ea8)1{>iVJp``&0$iE=UwE=~j?_a%Ia1$;@_tZ)Ub@_<?-Op!G21F~1&qcslLxtS>o&lDTavM#--&eF^(#EL"
    r"-*f$&v>^TL`YWgvmo7@fG(uxEN(0nS=P648+CxoZ0@Q_&B;2F0v&d<b5=fV(48o2<G7S@;PJ|EB1*ADA@(1W5-17(<m6WF7W|2<@|2Ce$w;w2+;v)4?1X9B^"
    r"gwW-=6btk6-MwO|4#K49MXAAn#I#Ecm+v|FUV`ru<VK}_PKp%VbNJ0jNyr9JzBJq<QU#>ENs*3G9PV+{htuXG#|sb|5pq(bGYB7+w9Tk5n?PR43iI_!lc1NS"
    r"UMbjpusP<E+io1o`5vGX;?JU81It=D1601QBM8kP&y1i&<ht}D{x}fg4=Kf(CLcQqT_NX0gn|$B7I&>jC1#@=rr^_XZ8SPW9k4s`<&%SFV82Bl!v2VEz`jXe"
    r"!v2cBh5a4P!~Ti>K&NQb8eunSO^hzPO}Eny(hjx9yP)Okq&)Uw{v02I_9=<4NF}mqdTdE5`TPS#oMW~"
)
HEAVY = (
    r"c-rK>34B}Cl{kFvdy<|cud;Saww7l}wzYVXW!bSE%WD?fi4$kBO-Q_DaS}pE2!tgeghD8F3!&7|rchc)p>#nBVVh1fl$o|b>2zb-PM9vVw6vv5{-vcel*r$?"
    r"_q``eik-sz=QqFa_kB*Tbl-h<J?GxD-E*&i0Du8MR8YLEyQf#UAp8a3bAy;VylimwQ1><c2k`k(e0DDzTHpE1JJ0+XpI^Y|>eWLv^*!e<Tn9kz!{@QdE5`SF"
    r"jYY)(0zUKl$!o55R}~k(1Yo}%-#@x-@AfMuYWSM~^bZ3R=5HV0zZcUn|L2zDw|4vP>$a7?)Uy?!EFa*5x9`|GJ{8FS&4;mmC%$jofeEUIxfS@l4xcM_Tygcm"
    r"g6~JZg3td6pnhQYm6PM}Yw<0B(pmuSKdu-*xK}@EOyT>3wEug?uh`o3)4t~bK6?+ozi022`>&qc0a0wflD^-&Z|mMWzV*p+09z8De*hFV+`#w$y8f=7Ek&(="
    r"fg=9bm;yij^|tHi_Zy@C=OZa0^$Pa@|1LgifCK3d%kl4~Ucth{DPis(xCdBG8GmGgrjRShGq49b5cV8*5C1mcNY!J7`B)DD6*tVgL5+3X!3|@PKIxlmhI*0!"
    r"+LTVJ>j;7ypf;h@y|NQOo&&e<+fpC+cS#6SK1$zle(oF{DQK{+Q4IF?7;q%ei6OB_Xvd(>_#S+Zp%+8z0-;l`r}KT(Ws*aO9QI?_CVwk|zOP=S&G!<D<nMC1"
    r"Z@n4)%?vdQgvy-oe%iIm@X*U+D9Q<aIU)KUgL8qtXNK1QW`9GMz$?zBxv$Ewd%t0s99AwcN7eGTf4={7Z!9vVzXxmjE#{QjkP#>j>K6z!-!Tl1oRD}Q!6uJ|"
    r"hEn-CGvvbLq#RaetW(;LRTyFz8Ztr{L$iz@8ov|642GK!R&UP-_y&f@F}#4`F*)z|<S;GMj&I2AmdmiB<FCVTLSAch4X&5VAClXdk>@AKef)aHIG&ZCl{r0z"
    r";U{ulWn6xFEyd(KaSQ_(rZVVBZ^pcx%9y*I^4OHN<$BX&rg+bn#}Up5M=`uc13*fT;d%_!81`W>0L-nzZ$S<Y49Lq;ZaHkju#tXa`3bqMmoOZ}aF*7Wx;|B%"
    r"+LtmQ9}!Z{)bf-Y|7~Q1oN^N$g9$$g`&MypGwSU|jsZ{u&2X61k(=Bmx7}Ul_PYJv<-Xf}AN76H_wBhkma`U?z=Nd0ZFJk*&UB9B=^WpXc*bjaujRj{`Pm<T"
    r"_RF7~fAy(Xzx3+CSNCI^I09&ee<8nu1^-Aj$tRV>NFt<-^pGlIAy!g?J<<{<5r~QCh@Lc(1`;EMq#NtYhXOEy6+GaD08~Q*G(r<Bg?8wHL0Ahzun{)F80>=G"
    r"$QQ4K{iKwbiG#EdH@O_Hg`;o_d=R<hy>K7g4-dj)@I^?%Q}8sx@<sS2ybRxgAHu8fD|iEb1HXko5F6<ucCv&7NdXCw8WJY8q@OG!o5*tb6Y-N~QbtygEo3E$"
    r"6OQm?GifEgq?n8m0&kH3Q4<x>kRrz0RiH<Htb;t1Sjxc$4sarTgAj%Y;-(u`LN6?bRj`88!vJiBahQZD*b8gm-{3|#2-hR4z5#B6o8dON2R;JF;coaWd<Gtd"
    r"lW+%o1^yZS3BHOLd7eb!>+m!95BLfE6yAiF;P=Sk58*7h4zzF>3gH7_fMZYsw?h%!3TF5aSYQTR@G-E%olu6n-VL)*3U@&Td;&!HIQZd{;DZxT1)qXScmQRd"
    r"&p{nL0wH(^>fuqGOP_`qd;#L{C3qa?)hTF!CvfhZM*N?FHh2;e@C<aqmr+{z2Y42`;2)tMz6Q%s(&&SKfz|K=tb=dC2KY9thku1(_%2)qufQmLA4cGNum#S+"
    r"X83ow9DW2l;g_%-ehw4xW0;25VH>Wj9q<dd0)7ow!S7%nTn&GOYvBLD0XUCR7@|1jPQv=(o)NdZ?-?ju)0fl?jSeRp9LdU&v2E@<)(<B+-}tjy1kdE8IN|Vk"
    r"k}#5lF0uPG&bqF#&Tx{1lJ2o>;UpIlJ)$R^<U{VMCwP+?I=hm_F8A12=PAzA)p^RtcO|*5bqC$ad=VpE<5Nl1;K9=z$6+-|&sL|0rk*Y|lTN1_qhjZ2BQfGT"
    r"F$sgiTSrb?2*(;!g_3+QY3>@P?IkT;U2+D8d&-@BZZN6xkDjh11zkOpJxNW^uqVm;M%G?7jF}yG47-zqgP4@S+{q>yYZ@7GpOSK8k18=qesU*k>HAum^SQxc"
    r"H$vl%ad%QbI6Q_aZu(A7V~sS{IOZ4|85waPw37K<lSx=RoP<7_*@MrHzGOL#mG_N5Qw)<d$1`e}7#W!wA4!tn$cQ|G5%(01N9-I4C)FW0_CVzu$1w?AgTqNd"
    r">`ZFKPQ(Bf84D*h4BQ9__tYt2qSH-Z(&0L!?$ghtdaP$Msjl|m%P#jF?mMupQ?+UzLTJtK*q~#4?Z~h=;u&!#6GOxJ&OzZKcO{$@LP=d$@H8$@26Zhyik%`("
    r"7qN3Z$xUoal1c1HQm76mbs;zHZ6OXz1ru&sLozWoLbHr@v)<}Mr*(zU)zew+Nl%=-Q1(R1muewF>_Qg~eazi+hd54=%76_Hijbt+ft^%(iKrFFyQL-y7Ac;r"
    r"z*69tA6jOi!VnwK69xIe_h2gy(KAwwlej2!isO2cQ{&y?WN`?yy4}g5u9dU`j39=R#q?<{J{2>38L*;a1{62KU=mwS8oI{ZcZ|7{1_WC;SrY17H+)Jp)jd*?"
    r"EZ8a@3@44DzBR*rLsFu{gXu<=ZVH`(lCJf`r%Fn?l4QIyX$aCKhf}NbR1y6s#*ZYiATD^{;P5F5J{)i79f)CUwz%3OVlgG|klxcGxRPng2##bK_J0|sW+Q76"
    r"6rKVwiU_Z+BrH8m2w~VVhme$UJ?n;(C1R($Cs~NouRz2p*XbU6+GZn2NR80h*-0T_!gpl+lt~**ekkbhBDgF#MsqNnw1!R*`fWpa({Fp|6i>fPL#I^q+YvgY"
    r"rr*xcDGmKD3!M_^cX{ZPmVUcJr*!l?7!nouCpBXTY0(`?lFR982`57tFD>bpS4l6!887|mm;0ob?hqu4f{Tt52lb>hR65Sg@p*83ZtRyA$49?K93TCz!12*<"
    r"AC8ZH`*D2qJAmV(-<3E%`dx+Nqu<pyKKdOAxm($UtqEbXwlOynJu=qCP>PE%Lg#F4C|MIs*5G=q!=<pyy$CkN@g|WH_Dkk)(9zc`C_YuF>7g?&Syz2ZP0T&R"
    r"NEGQPqZ!~?EKfto9b-L@VQo^Lo{QVWWxHTsXgXNVFrlb>sn~R?ftcx78xbBjfQ9>yi)FkioQ#Je*4A*c>F;I5i9Lzgn-N7|@wp@JWt1c!Xjj~E$1-sl(vV?f"
    r"d`NYXBQ+6XHX($UAnmdwt(Z-P<kZKqoyv#KWL{Tr>m3o%?QXpT>ukx+=8j19B{gEFlG~jeqckP4X7~w}TkUo{q4KLsM>;8`)g#dsSqZUsEUD?rU9Mx4+DTkV"
    r")ipMSlM<OKzE*XOJ1{;*DP3-vaqJq>f3X*FEMg12lw;|;SSwiH0*#0gP1PU~L1d_L!l^H+6>FrO@X=22_$gD;`L=K(v?{Q0W2)LO!$NFDFtw#$CH3rmuegjh"
    r"O0l>!4MI8?3DQYeHym-dB15OWmlNHzUot9^8XrEb$dp|qBrY`DWo(Ib%C~3qq)S297!`1GhpeDDf%GFnq1c<Wb`1|Ykf*v^M<S<ci3!(jN7mc5j=`+AoeP$|"
    r"REe%oa!K$~4R(i;Ex|jmZ*-2~pcc)F2#q9bu|y9WGM%4(3G(A8pmj<^rxR4f<rBe`C)M8@I;BTmqZE0cQ+nC|)GVfBqI9fPL{gP8UpymnKbIi^UJ_KGvK*gU"
    r"f*w(Zi#(b%2v#5n%+j()X#`ieF_LV=RlahO^ggVPn2gCd#`{CbX8anUQ0zf)yL*xGD$rULq7ynffYH^V(*V5~8N>*oku{;ygr%&-2um5Fd6r>h9nC`{>uDYu"
    r"*+BEq$i~nUNDI3#HjFXCVk4m^h?F*pF)8gbnvc-fCYq1ME~oieY%|TrVq0jNJs26IZPLg%ZIebOXqz-LN%Jhn$P~>(BU@=68reqk(8zYyuWpR(VEv-8Y1S_q"
    r"+sXPxW4l<tXlys@7mZ!P`bA@VSiflON`!H18i9M+Q!;_ktE6ZLM)y&mv!_mc+K;?e&U3XCrFjmpJVefO4Hj-o*Lp2`VkHhrQCi|UDN3_nkM+nIZjhoh!;Mmu"
    r"W;ld-m!|7G%$`{Go1`eseng7W>^EacIm1yYN;BLdMQMf)VBYq0eYdhFmi;y<O0yr6qBQ&MSW?dLK`BZz+#yA2h7W~K=P}7Psd1cEaeNOdO-KeuI)h2=)+Aps"
    r"cu-;1VL%1&g|#S7l8+#-lgQ@YQy_Fc1<+CFQA0I-NaU|l^{N`ReyvSV>*b`i+)8e#CZchvSyF!IS>tnt=L(+FJ*P>aVxNa;hR(C7=qmqc+OyOI(|xLf+`b0a"
    r"_3gv-d8+$VC4GKI3sM50WPB<>lm0<_1c)ke`{X+11^r9p4|2=7CQYTLRIM(oeum85npAxl8F}{;>M0F$cf<Spo5g=e;V8A`bAEuie(v?Tx4GK6x99q^-kr;M"
    r"`}(Ed^LF|D1peCy8%fLD4J0vljq=PdC5QPg!uCBNj{5&<)bF>$ez*xW{#W4*;wRUUuaobQpK!;y`?=3?KjQ;@l)s*Tlt05i$G^<~h<}|w&%dkEs#dA4RlTJ8"
    r"f$Ha~Kd9bOSE#4dd(|ITpH!bxe?|SG`rp*AseiAj(X?m|X+EfVR`WH@FEoGD{7n!9yRcliSvW166<!j4ptWj6?H27W?X}ulw0CMxXdlr&p{v$4>VBj5=tuQm"
    r"(Em>VpLwdh;=ChyGkN#rAIQHs|1<gD%l}Ei(t<q&*B9JYaCgB21&<XxRq%YFzR*(WEnHRjslv|}{-(%QR8dr0)LOKo=<1>)MKi@>aZPbc@v`Ef;w{Cy3_e4h"
    r"p{+z$azn|FOMX-G7vtBA-!=Z&w952^x!L@jC1h!`bXx{3n=CslS6hx)W-NcQ`mGOHAGdzl`VH&%ZFx4Mt-@Ao+hCip?Xg{NyUljD?E$;l?y-mM!}clr$LycB"
    r"f6o3x`!DQ&wEwNNptPs-fzsDY&pS9rp`+Asz;UzV8;<Wge(HGB@mDABEOI)W$DQ|=HI_YCt}DNx{72=lm!B_x*R{uWz3VpjcK3ewi|#*oe4c5~^`7%ympAB*"
    r"d%L`=y_b2nd-r>v^?uF!UGD{PxwuZeTYOG@S^SasdPQ-Cv!b%1q2fC}qp!nvyYE$hi+{@h*+71vHSmeRuPc3(_f`I~s;FwJ>g&~;s=pHaNbpqf-$Rzr<)LKg"
    r"mtkl4w(wgKE>ame9QkhK%^FROucoW!{+d76+H05Aj@C}p9<Kd(?K8E1tc%t4*IiS0Yuz(-Z`QqCZ(#qn*S{L=iGC*fy9R$lXTw7c|Jv}oSYB)(HW~X^?CnNh"
    r"W4Q5^#@{!UEE#XPt>sHC|Jk~;&Dhq}_SVu*xBJ_t+iz_@)qXxvnrKOEN_;T!P~wHe?>lNc_IG@z<9w%~v##@K=Z8A)>Ab)5vz?E3{<f>QE8MlRYk${0T~BuX"
    r"xjWiD)BR}ozW@hzTovuOHUub!P@<}UsDSj-{W+rIcHqo!8c_2bA<bkJfKH3q1cSk#(b<DhW7H@HM8Oyh`27KmMzB9|_Q{WnUlLny5QQR@szA$~yWl^0l9VO="
    r"eP;7YKg`WZt?^IcDx~&ZflP4|uu%FAYN=izeOp%g*>w8&BKaq|RT=4@NvH2(JB&E`ITstf1zfNs5qA;|j^2o@t`9VzA{x~W%*1p2B!h&YRv=-sViAkQ<1-kv"
    r"I)?-cL1Q*qqEWNx^~V|-<GG+|HdWayJ-gd_YpZgBRN{9OS*F|STuUtr!t0OeeotqO^SN~TPI)}^qZ`Llgi3yUqLp@D%kkThXJ}Mf&2}A*47RYbfJ&v_q8B)|"
    r"x>=0_GL{&Mu~d;k`peUm1?!9+vuKX8;EB=E7{m{fFF*XD4?Udv>Gh?-={oM*q0im&#9{1nAz6*YzY|->L?{6VR6uj0QAZGB{n!h&ic@a~o}X`=Y|#)Im=)e~"
    r"r^9YGVmX6H&{=~~L$uyvF`G1kxtzl<jmSsq8)FTAQ8Xx#&No+F(bnBq)h@PQ)i*gDs;>_XZ?0=<s@u$+t6A5)bV$po>iTQix5UVqn#!th%GMBx#OO|S0(nCv"
    r"_c~&{CD8;NkMmo71bfJ<Rfn;QWE`cRrL>DMu0iOw!zu#UKWj;GVS!!?F5(h&mY~|}_s0wkjg73UB6i8EF&l6KVE>}nWzw)>Pg~ob6)Uf3o2?6n>u8v5yFwqI"
    r">?Dm{6Y=;&S11w*rCtiw)C4;x;}ol`XKeNs$g5*JER?>TyBwsExY$T);U`b(h@d9@eaZa6;Y2g=DvgTQ90845rBNRStw2D#4@(GSFMyutKsSX0<i>&HaHwjv"
    r"Fb;yyF069&CCymDk_9RdwB*QpsUgvFslsshlBH2{D8ZrCLXE*#;`16SO`bfRD`<_$XpdhS=z_rJi}=Ezy}T{%ST~W2fF;w*^sbJ`K>KUGwtTCjqj=xCi?Pu$"
    r"-o%x0=1P}uL9A?}&`+nIO{Y&VtZ+DC0I_lo^1uv%L`BA|=Qy%OrObM>u`nO==soKB8E>F-JwQiepmV(a_x)G3w_nx2abvi-IlPfOhuu&8t#@b3v8E7FhvKv~"
    r"z1&(6ltDbvfQt%&tRg6>sMXvSY?7@uev6jyd^3;jmN^}zbTVU!LXW|qqomv*#un}YUH<K{Sav@K21w5q(wNhk$G0F%*w`7YjPgvC=+gg-dWq9;5PMU?FjSKW"
    r"Q5vbDG%}ksYKTl3F;^a=i2^0`29H_!H%OjOeV62?{!D7Pb4MS(@u{P9R<ODm1gu$WI5&NVJd1MEw=a^uEi3(OI(>YR^od34ndF8t(m#_<-zC$OL8K`bgpGsp"
    r"!!&F(AZUci91!WW3irU=4$2GZpI%p<1*TlSm;ttWg(cQh%MeU+!Zs`Rr5F3?#J=dDD&fBvPimr4HLGazNKXt*EGeCD+R#gWkUC2$Q|GvIGoP7B{fv&T71wM9"
    r"QcMw+BAw!R4bM?J1(Z;2&msPTLi}CjWzIDD7m29-JLEqm#ypg3k=lz{z;41V#ss==`e&IBuwF8pd9$RU-1Kef^kO=yboy>?Q%3%?>GTP<8VTdm7B>GWeZqyv"
    r"6V-N(P?&1eoV)^a=DqY!#DAT$kIv3M%AHHSPMjC~B%XRvS>da&PP*HTe3c4~c^XWnYg~^kK(F1dB6OYS>o`GZ7O({?vUtpIG$?-sNb1=tk44Qam_^p2AsQ1q"
    r"o0_m)`tj(aT)~z-__yW4TeNj@b~TQbjfue~Fb^Aft!vp>aSriFd}VTj#0M5#<uTd|oVtdndGPpg^33t$$H>daj-?uo$ty?8TB^>HVRO?JtmUR}%Su0+P9I++"
    r"ePWS%6xmiv|4cf4mojo($y&CO8xnQ$3cd&cmsrCYK)7fPOF(&Se*G%&$y~tczCD-j+fKP}CY+gC#t&9WB8v?OkL+<Du0h5qVL~M>KS#n&U-5)Ha?!hyL=l1f"
    r"JS|EaP(+H<(z--RfGtCut|kpB+<$DgF%oH<y-j~;XCxkrkhv7uc?0&1_Tf$j&juMUe_(y<kTs%w2q&rqf(*NV(KV6}`G%6rHDZkNMv)f{9kadHf9Adi9zL`T"
    r"7s}5`dFqkWO{6*X4Q#gqS8F@7L^R5)Rf5TWY_}HMRf8+xl&CBsYYa!uHB(gM3$?+Z(%D!`9`pWL5<u<Yi*!zIqh;Axnxr{N{><ivTxU9cEvJ>zu@9N)yAird"
    r"{?$r4@@N6h5+mqN5%LT%CSyT{JIu2L`&mHsMZHcdsBo=o2~`^x=yU-Tn9WkBg;*TtQrs*cc|J5fJ$vX72@pqYCPt#aUOKb%r^jgRI8V3;(;*^>U|}AQ(i2w9"
    r"Gd1i8Vem&~LaDt3O3a7=iSS2_R7F9e9Op%zN(t3ZuUz@;2aWno2S@d0#KQ}u2?>^M&o>8B_mM3fFYZtMn(_ph%NU>{;mOBYhz&{&;lPxJ3}7%=3~DBZM2!)S"
    r"&MuKhY17d9_*ZzX`U8)Dna6o??!q^H<Ktcuy5Q$x?%`1}^&F+cv;~Hp_AH8#o4!4Ro;w*9r1VjFhP2N0v!0exxur;>Mkteho>5hVdh-BgQjJrt*v7bGDcCIr"
    r"n}-5N5};XsMXCR>C=;UIY4umXf<6C$G>W#}%g!9Htl;vcz9Y<nbUZI#Xm7o|A>HHW(mhl3PRePV$X5%H`s1pZ=cH=v9gNHCwWtthPf4M*$g0&q0V&YP3l>p^"
    r"Y?MlMfqHxpy%;5-Jx7o3p<#4%RDa`6;@x$_4ZBi5*?Hs9QPMa%ntEwe=5P`Od$J*$lb*>zGt;+arJqfwk1vv6p}91DNk;nCto)xzr%SXLsngt#xD`lWtWXX<"
    r"IFK+F=s6Wsh^2OwT4g~Psd?1hY)A;pG?d!i#v~9r3zrTE$fKC1)XpI_^x!-ow`OF5+&m)*liLO0^0|Fw4s6jHC<$nB;#%X1#A1y{1zCvp1_YzoNTnAem0WmB"
    r"QNOEY_lmVGrPuV@TXwDNZ}u*K#8w-r+Y+gJ&{p|@XcuWjDMbulU)!2`31j80T<z<`XOE=1Yl7cN{l=Jv!gFaTD6^z|?p>}MXGs|Z;djz-^?8IRb^;o%A9c@&"
    r"l%nJ0l=Op^>mM1BN{FBWwMM1ht|N4oafD8@JT0fupvb1@0GeTyTvbrX3Ob!4+3~#0|8k2Y8ZVU_=JO8Z5v_K<AgZh`S2+QHMS0K_v{9jk8dHi23viN`k+OW8"
    r"<ks{gw^*aGEVD`>7nju-Nq~I3dtjiuqQ=gtiTBgD-~Q>;Pt=^frr1$l?kIJ+RMVTu=;rCND%0ShM-M-Hc!ROJ>`*`?qhcT+ratSfL@0O4^f@2(&tRgG`cfkM"
    r"+)gKpA~(xa&1@_xpe)RfG{QD-b<v1a<WlS`|243`J+W_Ka<aC$xpoqD&>g)!(@RoslbI!<&=PE~H={kOPZ5-+2|`hY^0kU;Ka^!EdY#f_g$H>iBc^7$^igLQ"
    r"&FMCKXAkba{)Sx#w?uKaZsE=y+qZRU|4HJl35FsPwdv<VIFF3rfu=;PgaA)%mMR%*v@y0W+SyRsxK$`;g0s|wS^<?e1K6}Js18snu1N5>7z8WH!UVZ%`|_PF"
    r"t-F^m-`yH-xM2=zf{{?LCUoX85})jl<oC(W)Jq+cr7w_hBuE-%S)TQgVj+f5DZ~{RP1NcLr%KyZsn#pwLX$SGTFnO3b)nE;^~jKsZD35En8(L&SM6)>X}RN}"
    r"YkD`-$K&-IxO0tD-OKjcQ?C$H>UU(eK3vlv%fm57p@y<3V{W>_b2^dd#2C*R%HlaSxR$FB)|IfcFIj|(ssdDMqE_w0S%uI&j6>naah)t>l9^&Lb0mCHHfr{{"
    r"M81)PkwBTlZnKzlf?5TYq%v(>lf}3Oe<0weQYW1!vZ7_OTBVsvA~-wmZmF+}SBN7Uw%&vc<L>%Uu(oH@hOKQ^=^H1zs_JS2t~#yRw1047?^R>|V71s>Y&PCB"
    r"(lHUE<7VSy@Yt9Ir`+`IX?VC8Jer7$+T3`>=GKI?gVU(@QKgdO7cseMG^%l&r;M;<nB0n(&F-S|3s~G1sX(&Xu?kR-d;c|{E_{i?88*9xN{`4!yC#SmO1&jP"
    r"uW13J-FrZ$V!ZojX1psM*|7*-Z@x0qgqJ9~YU83f9y`FxhP(wZs%VInvfM3zCs9r%e6j_}2vv|2DPP+3P|G$bsuI2SET?^z8#;FE!WT1YD5CUFO^Aj;jp@7m"
    r"7N)gmiLCQx*w}TtGFjUd6_#Ll?a(1wGfKv~L*F`f>|2LYf5o0xrltE$S#z-x=OS&_4*Sm_zDS=m6$8KvC>-tsjas1gS2Zq0)l|mF<lZ<ab3m<7GSyx(>qw#)"
    r"TeO4S<nfhc^qs;&Mw^&MHv>)q!_gjwOQ!^>fP@N$wjRYAla{=xYMQOy5ug?qqzVRNP;@)0)MaRQp(}5mtqE4w&fcs)xPwz&xDctUi*Wpfceh`cCB2O;A{~w`"
    r"A{~w`A{~w`A{~w`A{~w`A{~xpY3i+rM+yfw<DY7rK5CeftR;#h-A<?>s?1nYT$rCHXuwU}GNGjUxTKGmqV*D31VJO~>tv#>x6-|QXY=gn=<Jf(T9XkK_Sf3#"
    r"?9EovG||CnFZ}1|DE(YI>GT&@6ck&g)BXHox}Vco{eLc<u4wc2w8o4pNJHiosChLIS-wruUHPaHrJ%;fII7D3`s9hN>LQgYUp;Z}6R2!NZ7WMlSK7(T7yPtd"
    r"#imq2Z8t85r9@CuZIHtjBsEZ3pcPPIC@q!LK&&4p<Wdgn$B30hP#=tNfkIB;S9M?O!*$K6)nv)OCJw0{6^^_ISA4P#xfL>J71xLzu@y$+7E3%@NPe9eNA2;K"
    r"hIp&h+8Q^c90(ECLx$<ySv18Y@55QapAd}&0y6!Dv`Q4tOKc^Kuo(HMRf0>Lnh@lTL&5YfPoM11E8@69{i;tt{Vykn^~EZ_FmIS#N5&ttRA{vomIqUxN*z06"
    r"@$2<|%NcCD2-{x4Bo8s+#-{m&@PUGctwd7GGaEL%_PzTz6`ECQW5LKLzeiN$2mj$&X|=BO{70%f^)8(QtadiyE3?*AZo0B|r1Z1t^l=$NeVAUrY`ds0;*2NQ"
    r"wLVDG9iXIho&qEDDKSWZiV+Wz9pW+fk^I!V<nh#7#Fk;5WA(Cr?9b|7Zn`4(Na<(O=@YW962-Z0;c8Kd_QCT^^LWyRN(t$A;5RPO{t=1oBC(}Yh;e!i5w>H;"
    r"8H?-~&=IOLsI{CV5lPxhrIcObte4D>lwi@UC`>iW`L(hjHIi^R9RxfshtKJ=T8xIG!hF4;hEh_hmo*UNy3rWpxq{dzY20E=gE}`gSyM)A`Q_TNYj*7pR{F!-"
    r"NBHY^Tygzz{rdcx_;h73tlu&)G$y*l^0GB!Q=_SmY^iHHSmSRBxLlP8MFuV2fKa@aL2*#t^~g<MFYij^rVnMM+tcX-i{xJ|?_x+;x{yvEmiOSINKscI_NpNU"
    r"KWC7Cs?x%N7SWf;tE8e$zlAbP8Htg3B<i$8hw?cxM9t(pz%x|7d0f_HAm}|6OGN)}2^6Um1yi5KtSb~GP*)R-g<=7}$5rl3W4D@A=P!=ks3zNN`}eTTc^!&9"
    r"H@Ya|U4a6{!n@EMSf9qlhAiAU(&-x+j(BiVE{Qk_LnCy+uM&DQ>PR?HfkTnni13XnSkWRO)b7(0Qb06XqM6Pk6kgQO)iF?%&j|ud=nB)Qp$KirD5}v4N8Vf6"
    r"L@bS;_frlr6ljVQXlsdgG<7u8*F>rUz6!6K?i!^r6(-^0i!g;EFvXNr!WYVb>8)(U7}9^El8>Lq+Uc&L&HZ7U*=)OZZAWdFTHRgKvF^L<c}+*nGJL*u)Mhr>"
    r"A2!>=_R>=Q=Dz+dy=7i+*|L$kV6bjv+3b}3R9#(1*0EQqZ+Oe5!oG?y(_Ce#tOVteqq3DoN7N{YfQs2<qz7ba{jy1>Ofr$k8eYc$vO8+M(kNi{<h*CbN-0xX"
    r"544(46Li>(Zj-wJ1ss(6N=S*k(-vTx5P}RPlQf4Vz#u@#&iJa5<Fl%gf%xFW#2r=Pa8)oI);Bjya_43bN8<-3W+o0CtqC3tMd~64BXw*CjQN1nLK#f=B@N7~"
    r"#2i8Pfm)?f?^UF(4z?3Gk)hNs>@Jd>k14f|Qk%t4RFJRNQX^1Wsf|en2dn5;x{nBt<3c5|6?<A+_pG?$sOoM$Ru!(T4OhkZyH!W&X5rDUiTIu^Vr3+BG*}a;"
    r"*s@2`*s1>krHQx5G<O#)l)jD|mv;S_w@58SNLiM*NL=#Qpz4BJv-gs|B8>A06KTEEz!cxy;){EV<d%Q`z9!i<ykB3FtkR0!8iBB(q{QbfS;*OBQGAKA+VfS("
    r")nxGUg>bhkQ&a6M**kO*A~XC<a`84q@s>`vr_)z4d`dQVOU^pg6E!JT)~WQsFR)JKNh>Wu{^E72OllOrF0oFF3JdbJ8fBeQ$|foH)&Sc&)M(;a>+}z+Cns0O"
    r"2TD}4$4gf6xI}}vRP}6i#-oR4FZd@Lnvb#-%AkWIl=SL1!Gk=aGtpjZw^GxpKzBWCgj*@^%I##mmW+OC!fdjlmq1m(8y3SBvkvuo;-L%B<7K7?*$mt04+Ml*"
    r"JP@_U&4O%B3P^}&be4ox9q5Q|Y89KR^cvy~#ZGMMdBpSZRBUNO;_AWr*4BCqEjyQWPR2`pC91}zo~CKfXm!hUMbF@eI|i<5JH&EeKwejgxVjQ?Wda-c;l4Ds"
    r"1hql2bW0D23<X;iI%?G4BI|*IAR|T3#6CVPCRQ$-jp0t8B_bwVrFOHK%7}J<so!if+pHGZPHiHlylfmsB_xW-gyK<wWMT4~eZ#|j^&MJXJ#&oLcKo*B26O5W"
    r"w<x+Rs;cx?jo&+VRa@gRMCf#58&`YgOlo<3_`}pe@5AAGdEO2qESxBveIgAB9g)oZ4&_16rXk@|BV6cdb(AV4!D$*-bkjxRRn;Q-77(fuuJSShKC!I2ygJ8b"
    r"?<CIri(nx;B~XV13X^OO^w!YS)KE*Gj#uAx*KB9!abDM_u8Kses&Rf_JvlgWpf!F>99_SD^uoVQ$6JvV^-_P2UN*-i8%Qnc&|cWnM~~D}(<y4UD&$4Lsnj?Y"
    r"<PK@1!i1o3BR|c@srVz8&Nz}_ICna%7E?)4Au=R8v1@Y}67p5gJaOaAacOiUyyA+MmMd1Q*wvDHyspk&tNLj1;V(a5Q&(5V_!3Tj{MzPhs5P0E50lLWTtT#H"
    r"$-J$AQnL@s+$q!cGM~Oa%eF9|zHX89p{#U!I(=Y~^i_-0vpU08<767dhh+^y+0k?{y!epztVr~Nnx`E92nfKd1?mx{!-We|pw%jzMc#j4mYPs?WuU@aO6}Ul"
    r"q5_Q?e8i_$>^0O}lLhu@Jq5a;I9U)1eG2>?ZM{9qcctM!wXE=?`WjD^I$fmx`utd3-D_=i4KWg*P!KUyJ{|VAS!$RQ1{W*hil&=zC4_K5Wz07Rb!`<vwt$K("
    r"Y@grV5|B<bYp9}4-EoW_k-9ZIW$PprSIumu)9HWq?z^YgfBKUq`-?A<b;s5ZTz=GU8a$Tzg0e3o>CBaIo4m43C<Y4HBwN||z)KJE%64msnr;}8X`H*<IJHl7"
    r"ux;!yLE6T4Br4{!@O;Yv%LlpHaE?120HViH>8zw1-$tL`qf2jm$KrIWGrgYK-nYnSt>NP*s>8&zGD??n!%EZf8+K~tC4A;!wa>gZRD1R0)Wm_h(9nfnkM1Dr"
    r"YJ#J55#xt6i~42#^gel3uZM-whqBW5rqf5V((UQ=RWx1p*s?MH!7#`Z#n~b)fMz&Fn7||&D-@>)MQ)~^5z^LH=d8M5b<^PZY`C&A%$++kS>Lkv^3?rg9UTy2"
    r"lHHTS+T%3v7uv76uhM7!YuK;*nP12d`3E=y+Eaui&m?0(EYZts)U@ZHmV3UN^_-<+s!sAXle~{w26%b_+m?kr_$0?8?0N4~pCL^T93!@4sqtg!HVo-D2Dxh("
    r")N<3;)3z5#AIeIf@9V%K`B%#{OB%z4bowwG8wb7A{?6MW52?gWk}zG31VSrlCn=v{m`P9^skR_>XkojNnk{)cj;%IoekXe720Ja6S}ZHFtNeTd`M!LgyS&UX"
    r"&#q9h%p-Y}T@kOctztr5LV;ke;}%I&)zwvDNd1_>_H2d+=Ar6}ifS4z+#-WK!<j1$9Y-1p8x^R{^^>15XntPC{AmgEnEnIi9qmha=P^%pe`eWh<0b!~d?Yy3"
    r"vL`K7)^S{&eGmF;-XV7#+;QeueI?m<EX8fRMsAH8VmSJ|j8mz#WwOOJAL<g3Y_BcF`MTwjo?DXHRWvV~?caa$<DY!=>OSsV>c;P+-b%gkqaV?hm(3N^7O>?n"
    r"&hL<7`bunh8Ry5f^5?WQT-y1qL{^^mw_|?bDoH*iP>`oZB^L@wp<0nlrI9lR@S!Ecb&r!CkK;t$@Dg&@u?v4Ft2m~d`;c~Tld^TQJAEER+PzK6eqQo9k@T)^"
    r"Qtq>aGkVM31K3AQ{~h!5A_W)uc`4(tP(LpVb@bw>geLiUWtwS$!PFBl7*)7@<FPo~(4u}`%G5*3J2iy^I(ig`^cW8AS2OjGAA7T7rsD(-49B=0+w)_4^~gP3"
    r"u;D2^$~8b_ml%tNsUXbk-!h;T)I4j@kthY4K;KG!ARY5Br41_=xV$A^V?~9$VTBT0V}`+nl0@okB!BsD;Q0DLMNG>#1nRnO_E%g};phD8t7Fls>iShnQ=7;~"
    r"Yim<iNT2gmxfYpb|C2o7(;YTaTr=;TmNZ><B&@8r7gOw!M1jP3MWdJ|+85F6<N2$b6_V|rs&CDu*sL#XT|Av>ft`DUrCX$Q#PcY*i$5S?nm<4>y+GM@vgMBY"
    r"1lSn$emcu1pcB`ijag5&JZT_=SH|tcaq;7HZMV>w!5q@m<J8BtO^pC>OAMS4#nzddWh7CEk7eMjFc^Ivx-w;&AOk^6BT#Z)db`zM9j>Yj%^v6V{VjvzviBMZ"
    r"N?_rr0)lXQO7dNkM(Ie8W}|E?RwQr(PL~YdwT^7xHDd{ZQd^13=t2S7Kn$9T1!z;QUO+-CcDJ<bUa=BoxLqr$cL;VYLvE&Dl3|KzyjfD}*+r!0vx`X0XBUx<"
    r"&n_Sx&*xvAwPQJ-z9ut2<9uf`q+=fG%Fn5*8S`iJr~TP{IsR<<%;rG-)f7*)4%t&pL-)WI^=Io?(4Wok_Fv@B7R&HwGpGI8;<7(m8z)%o{Z)v8o|u3C>JTDf"
    r"dEC=_r_ojuo2rR@%v`=ZK0uLRk6+cahDIDUWZ!i!3$>|tYO9ZuS9J3*bEILgQHFtt=`ox)0f<5i+(muWv_xda7il?EQ>8(r-iN{suh#L~^{9a=geqU)n8h$p"
    r"(OrXS4dd_U9!YqrDhV{Bnh*(9MysOka;KxzW;Pj$P=5`OKtZn0*-|dUz%1LB{Q<F%lN~OZ!&5xU)DH8Rj={kWU!8;3^7eXv$KZGDmdO6W4u8EJQyg`sNW@~d"
    r"KXo~N>W8{WVfR{_SX?aH)^<O*$L@@E4M~sVF;W<F+EahBJKq|_2(v8rvz2B-U3Ygv&!b>pLbx=%%BWkEOg5=pFHHbu*=gh1RAB@(%Y2oc2d9d~j1<IS_FBAD"
    r"4i1P0HdPdgs>~99z-l&Tt<}!sC9C4G!Eksm*0`!fH7uKv&v56a8kWSz5;N`N@#g4}SrW>$B-1f%NL$PICiE&)t_<>+>TpaRN%*)#pXs<3do4MMv2mG<Ae-H&"
    r")3dK4J+67PI31QDXH<$=d@#PM<Z^jTkMSQ!+r^t3Qg2bmy7Z9dwK(cscayBe72~it#jc1Cob)g<k2qzjO6Ef5e3vmmCivyp9W(Rb0JDAcj6NS7pgI;8b5*x&"
    r"y^S1E6XQT5vn{SFIsOOPu6SnlP`xt3$qRlG$}lV<#n~Xs8b-J=&AIhB5<B%-q}u=)3|!Jt<UPMqDTC_B0yz@p>6ba2Udk|X2~KYo<slh19M50VHne#*Qe7S4"
    r"{5xW8dne-IU`?zp^$ev(tmlkUznrB5<)*KbB|Q`J@Os9>rSwtq6~@Esk$U+#dYj`;+1$9WUth<2^y}-m*sss!q!wE}_3I0g>MXy$Okc35;tM9(U1e`Dk(j%;"
    r"HGj0)AF2vh_ztgF^@EzN2R|ARYs3oCeQ?d%tFO`r`=d@LZ9`S0yR7?>;gz=1QmeICRixiMux13u&c?`K@|`Shnw!2(mTT%!pQA8o{lD<->sY`w?|u39<yK&u"
    r"_wC#F-n{cV{;z!dIu`QnYlW5)M}5hX`o(<v-UC9#ti!qX;hmR4E}yw`(yG0z_Y#=S*h9(1?2zJNg{z~1dmXCj>C=3|OTM_&csk9P4s)WX=X1vejpC4tnX4;2"
    r"6`pW~WD8T|JbEl$@sn1-kdDw5+`4qn@@2c*64BPa_C3pMgTZ(_7<5-PG*nebIq2TDq<*xeWxb9onCfiX+;B7=48``;S60?HN9e`va18ruWhd5LOrn-Oh39>D"
    r"@*vM6O1?X3+nnLpfr)1y_f~NQo3A`t<-PD0t;xYowtN*SPApMRuQ9k)&CY+(y#i)QgE2u-NK1+f^7E*YN4H*$#Hf|j(%8J^TQ*Kkt{c1Op4lJ%&}un3w(iYi"
    r"Cr%vumBo21qcsORTS;3(Vvwij1T6^Lvl`ZFbz`8@HS6SKXEuwd90AP7$rWcVkxHxSmKhi5oo0=nJc-SpSvU3{`v++c2KS5Dhp}~)bPlk7@E)84KV%xuT5bs}"
    r"lWbMXsKSFiWwza~f)8%Pb&ktHUgr_IX8^i=I5ntQW*R|F^q`;8Fh@?cq}K?7b_<T6S&K`nh8EE3a4o&J63FIo#6GBSl^fWQ%_dL&MO%(J5LedCJ8a#!S~?Z*"
    r"KU|QpM*50Id(zmDJuQ{n4r~aEV#UX@CCA6IAfI_&7n9;lAInS^%R{pps=~8}^#^y5!PKcObrG^Um7Km-IRh_gj<04>*xYnQU&&1$%1XDV(+3vGujng@w7&9c"
    r"mcAm5_Ch*+SYH41rUVLw@(d5lNqIIRo1ReY_GJ!3abdn*r%^*WDNlP?vTFwxcCg&u*4ujpLTJNmq^ikemfR~FV&vc?S(p04=qUYc+FVv=5UJbD{Fv6K`?w)%"
    r"td4a0M!D}coX-hN&GD{m`Mchg-+ubUn2x#*YB%5iB<D|k)7e^D+Ug*U7tYaosSRid>vd84Tq#L=R<>k%R=U7tu-Vd{l}g?7jfgxd67=c?et2kq5IGH}5n}tI"
    r"f|lb{n(*FrvtgB<(`a~<Wm2#BH<XoaKw%7H8_UWzV(h{>(pWZFYN)R>re0DkQ<8n}jVuaYis?()Y4u!>%9i)%QCWKS)Fa*6LY1me+x<xLD~}9ni)efeDI>Z)"
    r"1#Z3GU9czh*VHeL7P|C$SK(2L0hEXn%#!I%xCFvwqo7SW=O{T;TH_h*l27)1`;#Mjvr1K>AG$yFUuV9}<(+r*x?H`E^B33+FRX4h-rr`epxkt2rAX=abozh{"
    r"pI&ySfq!9t%9i)yPuWX~Q}2+cQ|F1}DDfUWn)=C6+3H)u`tgUX{^h1C`*l*fJ)OQv-cLJ8o+n>I4(tFwy!fPzXc*O%PHD-$TGD}`Y1!RzT1PYhnvr?8NDZt("
    r"d8i(X)GI~Q8o;G`WPzgUbWtr~B{Q7w-g_zPR$1mG;B`CwW&RAeN(XW1^U_xL9LGEJ{2sCFOP~$K+Z%fACZmlT)OOc3^$hTN5sg#qEjHT7^R<<MT6<w}VV=LH"
    r"uIiuTPIugCF_jpKOfuY_U?(db)Uu6z#ZmCnYPwRnk+g}5gEjPYrNva}D00ZBE9L&l+X5H+O@-Q4u56>hUS4j;K%VbusB7%(Y^-bO>2+G`tPTf$IO*(?ZQP5U"
    r"iFQhsbw{>kU2sSySH-fva<*^RBX@uDvHdGK|BElC{*wCT52Rn5k@mLA=#4>oqES&ggp3t&13W!OMqPUlNu-pSg&gd#dKr|V7R8RM>xJ^5A<Z&{Xs+p$-dJ$g"
    r"U24fhILqvXT#)X@cSz>Je<wC(FZ?wZlx>?%9H|Y4pE4J6bf-;{!EJP)!GW}ivuc1^EyL8X>6Bm5M8&*Wqr8@knl`Xi7*OjIv<|AZ&mUqCWd%1NTFsrvL#iUP"
    r"vuaLL<MY*MIQ1FsT<Qz7cVyj#bJ$(#S3zx0%6VIAvkWqMORYtUs8&tSAH8LSN>Ru>Zfd{`_}oEHFw=~wyXY<pgKWl}KL{7k+*-;qY1YJIH8ruuh$|3qx&40W"
    r"UJJ>#$qt7et*s`F)wQ+Nsh6s2pA_A0kH_s65z4FN6Ek}1*{@d7L*8^ok){C(N`7pfQlT_uFiB@`V(bVxol=9({KMx@-hGUG`L@p<yzoVKZajuHdJrOZdfNfw"
    r"fM+ul>*c97uG}<4_t)k(9qnMZiY0z&(~&gJ`(&mCeZgbyAm-}2%BtvW`;{w}?QE@Y`Vw*9MvT=hRgF!d-s#r(WXF;#VxOfFaD(hQ>4a+&d1j(gTZ$=x=~oWU"
    r"q1vHh&cCQ=>}6M|pz<M~dC5?)=d-D(g1ulqreM=uz@h?n{ehD>h3xAOB()??iMt@#y-4NW56nh`q58V;)Pt!%kTaj&Fn){vs&QX1=vz`1zIx{9b$1o*9%>oC"
    r"ijF0HZ$@n*OwF}CyT}WW?e37aezIXn@6RZaPU2&eF%l*83J(L>mwKKQpG^Jm^z3clCAXx8e4k8hf(%%dQm>aH=Jg`q0HFb%Xn1-?lI?}c<IeDUQLclyWJc!o"
    r"VwSc^^BIUrNvSp$M54&9i;?Lgsos0rY%Cb6-SlH}CiUvNt8TcNfhSxUT}N&^c4+Um=+u4$LKyoVWd0N`dj3?8D~|z(+J1I2;LLlYVOPv1>M>_>nO#K%IxSVM"
    r"(zcKWCPT^FQKnq~v;9l`p4rcTRc&bV4R8P8HT5km^%(SRSN2z3-Aat9XL!5w;PyQ?A8KugwY9|>S`n_z@@ZTxtbGze!6}w4o3tAC(Z!%#03vUr*)tbP*1M5J"
    r"KK+?8&??8@h-jvJd*pUf{NgM}Qh(xx559Brg-0k&3L#WN>|V7X#GxnAY1MM{`ZuIQ?Ebe5(xlDwDGY}^ZUWJ|P&^!$2$Z3S-m<2f2U24^Ht)KZaW5R70WV_~"
    r"?E3e2h;4!TMC;C;-kq%-^_8t+$Nv7RXtb&_8m+8fy0pHoy&dUQBDAtW$LZF$w2ai(k1(}d*RV2_n2eKuidI(D*JJ+FKQ4*XG&k2o=xJx_A{}IBk6qB1h!S@8"
    r"7}1T%JWS6YLY5C%Q>&(gdusRdiS*=g)W|5lOjOx;_{@<!_^{Sowq)zl4_>o+ADsbS8S%uf*0${I-g7fffXV}{so#@Zmo_xCwl*{@r7P-Aa+tiqFTIGS4rb8Q"
    r"HJLOu&mJ_+)6_dZbo-Sz>>`JUNy*68m8tvaPp`oY*7-fY3)$D@PZA<AL$kcAqs%5sTG!5#gEf*RG>7(PXOIk`$P+Ezl7J?!6#EfxY|QeBXVf=pzUK*}rJ}5?"
    r"Vq$c~iqV>?{of>qCvPqEnVnv*vvX)|r*B!=+6}a)H<9bek8$*+u>WbZsfed0p1!1Rp6>3;p{IlM2FsyK(cSEPjP6pZGEY<lS<XryaiwHel*uj<m6}x(6CtlB"
    r"Sna8t`~hhik1ic2*RAbzcq?7*K<Dxe8~gRkqP@ew&ApAlnqcQ4!|>=S%~W^7px4n`J_1HgCsY!(j_#^CaZGjCL&DvPa;r`w?Bl62f&%Lfde5VvMPW&&R_iu`"
    r"PN&|Iug~MvI`wKtqCT^X?#O#7G?H+ZlmL{3OTwXQkE_gCYGXH{7_9WNCP(m;2D(K;?G;qB!g)l6JrYG^UW`j>=#HB8#Qdv$8cSYV-~NHmUzaNQ#+^Q^(Na1("
    r"(AKh|rhZ9YMZpyLSl>VD?7EtX#&_Pi;2#+@ml-WKQ+=YTMr<l|={TMq*~)-b8Ej*)x=ezV&CF?aT)#3{RCScW3UshKEgd8dS*_LV$QmpgX<3PM^PI(Gd=De_"
    r"#1Pd{fn8RmC#GM@BkTVHj*M(Nd3f?z-zd2!J)FN?@V8E#e4@DTTeu$6BPfM(s3syCL$L{^26GWg4L&c2{gMq+o%2(eN)GfFnRIzaP{0JbWw;%<0u-1z*a>-h"
    r"A#bC6-_{Pu%M-?m@(Xz(PZ&haNyM7Ea)gloR#l1a+_m!GsRnhcDwoUQAmFNYRaaF8{1u|d?I?GYmpQXn7(F;c5n#M{l||)M#*=JpoLJgFT52)d?WXdjAANJ6"
    r"x_;#^$Xl6Mxob&HvC&deV(F~wSlX&-sH|&C?WLEorZGg|8*^`y<M14gtu$e!me_Glv6@MaSA6;it|A?Wo0`HH^z0J@*7Eq=82J#~jr1@kX%hKNEvMUMZ3GFA"
    r"0ch15l|&%8?DTAhnK$q{YtV`k!s88(4n9cgQ~!z_=mqT6U0f~p$|`vS%ARJ-aL<iX#?#KND#%AVWyrS{Sf#FNa(u-2>~6>7;fz3TtgobwVwLr&>y;R`{1}de"
    r"wp@TqL)MC{nawLUPqyiY%Bz}6YLoLh82KzjHMP)Ch;o@$jcRIsM#tovKzJN5@dl#NfQf$0;MmEH(EyDHq8DCgU_j_FDGbgq&A5t6sqCU+)ZA49hl)JKQ<;-0"
    r"#T8y>RasT0YAlNu8LF`->nWP`M1JF}sBo57RHU}akq6~(eMMPoS;e9s)b8=UxxbOyaFz22vrwW+m2m^Ff-Mvi)GE}Qbt;3pn4w*RXpi$zUdV#W?}{EMTJ5c>"
    r"@|NR=_$K*d%5a|PU2eCZwbYL-1sQfS=S52vV%`(@jiijWQzqia=At7-<Wo{RuE2#a(q^%>X&hIId8B$_uXGZ~k9}8BDut9*r2*CU4CgnEMm?^TF57d^GqZH}"
    r"h3=DHGAGLLY&*Zy?6r94cD}_^!Mu9ofsB0@c`wGC4XmVks;aiG>g0)my=@Jf+Xv?1_N^+fSUD3L>ulc~>zxN6j%gGj_(ujoFI=4-lS-{(#wm6;kdOgYjfUHz"
    r"l?;GvOf;kV$lu91lCaY`>2W#i^xQ$Ax5z6YLU%DDl=CXFs8x~-slj>FTUG64=&9(xiVp3Nda4pv=*dhZ#l}16=y0gss+qYt_y)X7j+3wR^hP%z8ql2r@(j_)"
    r"o_;6cSL6xuXJy9;lSUM3M_^4RvGZk7jn=-tRt&#lpBQLe<*)_ykKGUgN5WR+t8hCV)<WdWBp+7bw7<q!La?5A0Oh^7-yaCXsjZamdPJ#|K#itW0a+|2S_Ro;"
    r"`;V8eC~_Li0rP>t0khX2X!mIagO@!8%m!!Cipy6P8U(>mxTRye*;&8|+TgCB)|hXqF1z;HvT9SlktGORfz!ObW1FeMg#RhNMcKpAfwKIHL~o&vBl&s`#|qo2"
    r"Q(@CUk(Q%NN1(>7mVx2|E-$Y+4<%@NBPiXtDz!^zN76S~8t4s{lr6Ck6<9EfEQoP>hjv_CQQp12Z1tFH%5@Y&&xW$W@$#wiqvbV6%Z@%ib!O^u{FA<j@eJFQ"
    r"zMJ!-WXpq<ZXXf2m9ma&GC2e?zj`uqBK61~{tNG}!z^`J#&^jwYAi$UNIi0bj7Wtr(}}s;$uIfkPz0JM1R(W6wdCIxH*1*1&`N%J{};b_|IqmO&_Um~?>T+X"
    r"%l=v8&6`eNcC(4zUx=l@BA3?D($-ibGeZPolKo*nE%?9}zHsn9)6JKi-gL8Z*8ehA@@;zO;@oir@lx<ZTVhEWp(ng3jX*hQn*KI4s*&`lG^j_|%}H$gW;H#&"
    r"V>O#f^7T3a{KT&))$w?vydfJ1_#5R7QmfTMCzT***dqE;%Z4gV5$`FVnJM@1Me3^cE$icD9<E5$7LT{7=$rVJHAC^^ZvRZcb#LRE@QlZCZ=_wX>!_J^cxEWH"
    r")?=Totj|q}m`<`danv|LPbx6_wjF49M?k)56x6FR>Ia|4?+MMjH_~3lGrFDbrQB_exIRuhDR+(Yl*QM#tP5szUsJul<x1?}Y)yww-yXRaI~ZQmc&{rk<98pA"
    r"4>6CI$L8)PuVQZn=9P>o*i{tMkOys4_69h9b=GA!R)ci==VPSq#0i`vGZ%KxU`>axrZ1&yqQBftu|xe~HY&c|kXw`NkbdaI2~xLbhP!8m&C(g7A}^D>5L)F4"
    r"$3;?5#$+|3HZ?;ML^U%*_ZZ}IoQC~MI)Of-LV5E&*3(CxXZ0{Tr{ad+OF09U!<@7jy{+Xk&N=r6zVtJh{gNfA*lNYnt>kAXS?RB%4D~5Ej;rMTNrOdDWMykz"
    r"Qj`Nx*+BXAm^RPlm@Rb_>8l^S(NJAn)>2|<Ei=chQ}l!a`5e1tqX;QnMZzOp>_Z(532A~=#l--{u40$X%BrVQ2a$F*>3LVW@R4L?KXU~!Azx{4I3v!T%V@mG"
    r"GL`+rc818~TnYCx2oTTQ5pFdRhzIs_tD%JQB5pPEBI=aPA_%8v$>+%3tmpQGB@Ln`Sd{^b+|H7_FVP|F!Pl|QPjTmX+A?q}BreFUU|f*HS}VB~oR<Cw4!yBW"
    r"FQAG;*rq7MNCxZ>DH^&rm8Z$m(fsNX3OZi^iM`dsKFJpzI(g#JM^n@6tMdH$Km3V?|A|)UiB-YFK8fy;NA7><WNH`t!d9d|9O)SO68TT+-%qNJVilz7FrDu|"
    r"!PM)SEQ&DY(vm21c1bT06g%J0eNu~AL#bCJ567#yO71lBI}iO$30Fy;7JFP?Y9w^um0H=61~Bg;px#AD0dolfa!RYou4evxGDksnZ()cF7#i7;L&40OtOkvl"
    r"7{{)<YOG_+KK^d5!s)Ew?&kMxxv`~X<^#F|n~rWep!>ir+TFuWpOE^FP*FC#TYC%H+*?c{#dPBliR&J&fx8i$^uD@;+hQszKu9{Q`AFQHT0xCOnB)7+g&bLl"
    r"Ok_o0(nH<#Rctd2wx&Jyq{9XBR-5#8M8&pKXudTgiGuR73U66ud1ctE*4YsC%=0)9r@jIx(nwCpRsol&VD)7hCVxL1S+XRuv3GrW*@oU>YpkrLc3tl}hjU}<"
    r"ze268p>SK<o{goY_`a^CC9-kZa6zGSeee3(rX{r-H?&0}Z8RXRY7i$?{5JNh(h=xQbouSZViiXszEYhExJr)}kpnz3Btj`Y3fefI5IJ=Jb0gitqR1f(IbQIZ"
    r"oTfB#P`|duq&wOqB$>sAfLXqwjp8V#F-jDOXr~U$R=Dym-+tv-$HczbrH=8b>$YFt+<ZN~jB@4!+P%ZhO6}vk<=PD+d$owRD>g1E{G7(Jf8?^OwYP8&wVFR("
    r"n5t4&x?K^SvV-GdK3biLc7lQ`l>sC(!~C6U8NV7q-D-4%`PE3yT4saAYxEne((TntxmW{rrO7z+Eg#}HQIBZqU4yd@`GKuoymm=xsO`$WWjmLuW>wMZV1232"
    r"aNoh&9uL{~pk55wHR^+oCG}00#bR5QdTJtWhtF4fkPEhX)r^lQH!eBpPFy~PaX;#H8bUea4uLsAX>~v^Kxa2tE1pkIa5_q<&}hr?e9ClOP+XwISnJ7?*E}?T"
    r"JJUngoIH7Qc4|64O|D2^()3Y$oSLG2io+=9;g%qk8IVuW&?`IWIZ7(r%D=kMLbWjm_EODloPUikn7qPK17Km!-RSWQ_oUYzdu;Zx$3`EUc?|z!n*%V#<#Arj"
    r"uX#d6B|uyYxEgRFpe%o8`@w_s|8>`GKR6}F=_CDlF))!oBL&GrNIDdM)N-IW=jh=$P9VIRlXiN>wTic`xKIX_iphv9n_7h{)nO>6N9U~OVu!(zUzDFdG^fik"
    r"hzQhTyO2@jFXXNl6uZdFiZ$egnVIt$mXSd?#%Z|%9E-p_i~#lg907|NLsqL$(N_s7diG0E^r=vyj?v$fcqX+RwX&OMX5NwHlU}GpjyVqb2v0qOXUr$5O}?1g"
    r"+)GTRP(eY6-un4+-R;-u@;NR~cijiSb7yW@o|g6bVm`B4QmxcnNveUoocf(q0WsBm=g#k@YmogV{WyDyV1s<LM@8LzB~g#+Lev~CjHNFUbTWUx`8-*#rL$N$"
    r"7a!*M_;s9QbLqsDAET4$V^^|U4|};<ZWZSzOJEO53rhgzwt@k9c5;s_EX-|{HP|V*m;9MLhFr2&+U~OQjA~!Sq`Zx?7bSt!4!RCF;BL!(F_Os3ykgx)&#)QD"
    r"=6A?l_a2)`{hr<O_!?JBeugvjYAW|BcP(;=Yi=Jd7sAuC9u)O}S_@J0OpE3xko59v9f>NM6FAiomK9$gSuC%#=#Xhvh$R)GAX}f~Y-X18(RxW&7QGQ(^qS3;"
    r">wAOEK1Z3!eQ@0}IX1UG(eJFTc8Y!J2=js^>)4)aJ_MNL>eLeH+IG|r>E0_-5UKkH0|B$RvLE@9J*Qe9z5BBt8PMuElBXRc>&R`X>%V6W==A~X_oUNe%yWX%"
    r"z}pm(b8pZ6jho<p%Ir}t2tx~eTyppc<r9@2$+?Q1d(~+L-E{f@LDN7Xl5~EeK$EAO@@rTid*(eQ^d1O$*##}AnJ6IgiP>OHggQM?dskyaq@|{%((ev?!jkiY"
    r"Yyo4&z#=3BMz22}^Rp8MvN73M-zeXKK#wsl=0`){eXMtokTpF$Ysi{ka++-y-f6ZviPLIv5(nw-Swr8f>9IOlij&;6Vrj?H73@Q@H<MpDZ5=iz`$*a5->!37"
    r"rDVwi2U4$a!~DC8Y4jRYQVbpgH=KG!UHQ(B=r0!1TjZq@0;8<-mpQ1VLqwS&2sIGJJT1@;U9b%LU^NV(*mfDNhDqcAyWmRL57)vCa1-1D$KXS7Cwvs{g%j{8"
    r"cnBVW&%@*J1UwC2hJS*8hHt<(;oI<i_#yRNBr$rgwfqAfa<Kk?B#m>nUU<D#`TO6D^3SEyS`YrOMqy9J-2300Nk4^Oz#H%;{1M)Qzrx>O4ymR<@<<Ue5-YAP"
    r"7ZFK-1W669);MV)?WBt=BYk8w86q3WWn>GPB-_a@awXYMt|d2+o5(HX82J#nlYEriOHPnak%!15<n!cl@&tKWnzv$3P+uZVnHyrxTv5ISIi8u<nvtfYTXX92"
    r"EHL+!v}jJ9>i5`&kkdC$M*lMFRMIkodV#(ylqM|FZZ51Ag5N@A)r-I-^I4SE<Qe%N*)bpe8GfWTvG{o@!afeRlF)oS^@@}^MB`FsOgc|LS}~5R@4S*3^Q7FZ"
    r"<Y6gGtCUGDd>)@MQ>zqbuURXs0b1}C7TJ+eFFxSs8CviarBiZ8(*0(`k>lwsw4$G7boQVUIg>>r{(tfZP?e@mZO{QdumZJ^HLxB=;BwT~x1!8&1zZIO;5s-2"
    r"H^Z&)LHIBnhmXO>;ePluoP^K87vU5<3D3e;;H&U8coDt@--UmJe}^9f7-T8+y@YH|L4DtNd?926^(CIIa!||Pxp`=sd6B%<ocD{hXU<8xG-wZI{KuJi(ZhM="
    r"Gj*TxAiq2>^N*|?>Eer3oB7Dr$tC{Y`H|{sIeO-Q=o=Zp+}lu(66*uV;cN*rJC{z)an}&g3H0}+cn#YC%XCCTEphn6Yu0>tcw}bHnwfefGJ=WBM@6a6^>=)?"
    r"4aEfP)?$~zB{ij4ped9(sojN&oy>-j)%3{9Yr4CyS;;=Lx>2vB(ogn_xBculSgMd`_a&A)*fB@S*)_c6a!>EX&hTSn8!q$)xi(l8tR_%jTOAL^EBzi9{YgB%"
    r"7OF^<ejz8~j6=K1EvC}#COPMKdoI6iMeotkp=;a6ht_QFZK;as_*E<WH(tJRk67k%l{ww+Gs}*SlA+O~y-Tm?N&RWf=FMxS`bR|9vX0)dk<=GAZr(#yR{N*?"
    r")$9Yum_PS6cM!)IfChM0(qD_|fsv4>oYx2y1T=iVBRffrN%CpthV&_3L8U=W{YcL50!lYDUvyn_-6e}LSF+qYn-dOtjK3ya*-+IWdfhI1TUc=+J;1M@zkn_t"
    r"$e0GoPbOHb^v(mT7!cUJh{ppmIA5Q-dPTd*SW>&OsdY4Z%vWZ2=LwH@-t*zxKGDLJjyJi(#=I+ePoP>qJ+i!SOz$Xdw%7Mp*N?XP!md)iL;w4APd_!t2Wk(N"
    r"+Y9fl^e*?(OBkUZXH5z7*Di$WM1a}jr3?EtDmBkGw)0Sb&MV9-EXb$+g+BHhD^`O%38Y^SJimT=di|c>J!i;oH}?+?T>kDp{v+@11Lje?m3dVzf#vYAr|Qid"
    r"VeWg>)y+MBE}1$kan$Am+tNQLqNZnL-Rz`&_W9)nGA6vahnFwTG{QXm0u^45%c-OOM@vYvyt7F6T(S<jqJ|jZ<PCdfT+I483&}@SG+5*U3~j_YeWQL>Q|B!Y"
    r"NBz~8uODC0UEUeKZg=^%>vXfKpjcjA-MxKe%gSz7N96GSP=ntc57c-ZC)W0v?7lLaTW2a+-`diJ+IXNNJh*xFiej6)w64%%ysT|Wk6KVwbk+}UCOdWEu)9{s"
    r"*M=kB8fs|@!yX1-1Ip~}@I}dfVPi*=HG)pi>_fd;tJ_N{l$y{pu}BZp!Zc`6_vW;!op}<;%3~x;&qx+MSj@`mjxeQMd-(m79!ZG43VI}=t#wILw5}!+s;+4F"
    r"wL42oM58DjO(>APzI+SavcgD+L<%V_jL+-mVnfDFt@Nr3>I|Gn?C&4gmq_dzXdSJ`$<97I=-HRnmFpcAi_>YbIM%P+)4F^4?DE~M@>hM$hUVGk^|iI@@oPiP"
    r"`ktmeO+7tL^jypyTBNB5K$QjCI-J3i%(gNdqW4Dk=Lwv0`kGK{HbO^*;8N+PWgo=tz+eOOps7FtwWO(`zM`(8uC^u;4*1;VR<i_?{6%5nLnuVE;9@n%hD|Fy"
    r"e3L$@oCS{5n+h=K=irUay=9K2>tdB5v)yhE<$&Wn!eAaE?~u){_3lXi?6G4n*i9ySzsFJX3GxGk1ocd7W>B~k&s)etjgBqTD4XpN-@kctKMn56N;d}biA^h3"
    r"UUu2a6`MAOykamYdPCGO^4i?p<XYzY@OO4~={cO&W@YaOE~DIk!-k7h@vOSpS@Jx&G4+89-=UvaZ%WS{ntOoV5@&@dgGwcHM<pYaf+7pykjjw7;gRX7=gEkl"
    r"rsp;=q~4Gt^EbFD0Z8h4Y(2tSmu-HR^zX@qf9e(azPS0ivCeAl*10C$@ZNX8Ng!%Xed@r;Y3^2L*-q`l8g6`FH6Xi7?VJAe0jUNqWxyJK&T0^#p4Acfe|o!`"
    r"*fxqN{AR|nMUeYrT4-ad*~C&PB?<`*RFyzgn_#ubX-$6cfdffe+c8R=$m`Ogz@<`^AW=du+z_Nk#0gau5>RnN^c=wz_0R)FqPcKD!pryG?)oQQY6k&p?d<HE"
    r"_cOoWdS`du20lU!Xe?h}AM5<3xNcW(B4EY*gx)!;2b>?<JS8;{{W7|;Uk}{6#pQ`0Hyg-J*stZTfSJ`Wh3hk`$N*oytC7_YR##7tvGr6cNR#nb{A#Ge@bNUo"
    r">YCVvF-r0w>seccrc?^$sK)h*a~+zZH0|R3K3)c5ly@EVQD<I8<7Awt%#~KxT2kaItB-ff%eYY$?P};IM{6Kk-JC4g{QjAp*DF(FiDWV{HpT69T4$YEGxHx|"
    r"LUr@R#KZ~S<9&T`>^hq|emo_+b+D(mx96b6?PH-X)=Zpw=%QN}JP#e0>37)Y;b&A)e7Nf{Pt(hMz3-68e}*dD-skj+zQgwrR}lU&h;!X&H~uonnt<Ba9nx|&"
    r"O1iW6+Mm6@Z#~`f)b8lsnU_Z-c4+1$y%IYRi|u|gIXaF=B95cveBD{of9_zUywJD5YN-XiUMfL8kNz}kmcionCoR~M^*gqr?FvjJdF->y=U2`0g9lu9S!a)v"
    r"b~ZZCK^OPN?3*9k4{zMy95}tsEbXBfU8p}dvA7G6DSPh^6^ZLJD=uBTRER<u_8R1`*Zn&lcNs~HU(??wpE(ulHD3xxJ;w>vym(GXo_V6dU&73>y4R3-{hs<A"
    r"7+Lo_a8+MZA7SjU#{rje7nDt*WIW0hy{>*n%XnS}K)K`es;^Meh<d|a^<3>X{lNY^()*v?0q%E<`KCVz^I>&JthRffGZ5?RIvMND5n%o8_E*yy#+xG^#zXSm"
    r"jwF3-cO`-Ckh~|75x(2#6xUlZofR^sS0m840gYj<kw;?lHe6;6E-p7}cqAro!((W0@i<{D;PGwXvA2lo-@)P*9M0PVg2TpY#^EjCz;DtMM|O<Co#XFTF#e+K"
    r"Yvw!PZ|;A=-kspCu>x_|j3UQ3JLtV0-kMRt+d5jdk!wOpe)4>Zix+wf@o$8U<BEoH=EgPdy?^!MQPod>c=28IqE65lEzvT)LuD#bfflGj7CjGX-YuF2C5Pjy"
    r"2rIBuraADH$Odf!k|pdGWk6q|x4?5=<WJHi92Y<<3+G|cTY()L_c_nuSAZ7gxJ2_b1gRyu2x_a9AewLYnKrq4g{~l#(@x=hkuK0A_zSSP2wGXnRuq|($Z*c5"
    r"5X&QWSva`lF2^E{=W)(9a?oT!O9{suxGX72PNdIJ8pm@eDf2dJPB&>71m$&+wn1MK-VxLU?^Z+3n(g|znWML*#9WSfgq(8Ot5Hs6yC>;2iC0kLR!jZc(8?{o"
    r"45|&AwrCrY7AqkA95kf=p_C!noE-WPxqcd&HuPutzMGPl2HZ^}#(r@Xjni3#8T=I5>wSdR=@W#X62B?*1$~Y1Tlya1544H!C)&bb8B~J^ht)7^mzAmsIz(zb"
    r"m7d1^a!B&y)a-Nm0D7gC^j(W{l@cA;#wFWde(=0^"
)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        print()
