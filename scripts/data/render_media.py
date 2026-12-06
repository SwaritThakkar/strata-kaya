"""Render every capture file of a project bundle from its spec.

    uv run --group data python scripts/data/render_media.py alpha [cap_001 cap_002 ...]

Photos: real Wikimedia Commons images (data/sources/commons, fetched by fetch_photos.py) with
synthetic nameplates / labels / door signs composited on, then a phone-camera finish.
Documents (slips, whiteboards, notes): rendered with PIL, then "photographed".
Audio: macOS `say` -> ffmpeg 16 kHz mono WAV. Video: Ken-Burns segments + narration via ffmpeg.
Timing sidecars go to truth/ only. Deterministic: every random draw is seeded by capture id.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "sources" / "commons"
sys.path.insert(0, str(Path(__file__).parent))

F = {
    "helv": ("/System/Library/Fonts/Helvetica.ttc", 0),
    "helvb": ("/System/Library/Fonts/Helvetica.ttc", 1),
    "menlo": ("/System/Library/Fonts/Menlo.ttc", 0),
    "menlob": ("/System/Library/Fonts/Menlo.ttc", 1),
    "din": ("/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf", 0),
    "dinalt": ("/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf", 0),
    "black": ("/System/Library/Fonts/Supplemental/Arial Black.ttf", 0),
    "narrow": ("/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf", 0),
    "courier": ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 0),
    "hand": ("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 0),
    "marker": ("/System/Library/Fonts/MarkerFelt.ttc", 1),
    "note": ("/System/Library/Fonts/Noteworthy.ttc", 1),
    "chalk": ("/System/Library/Fonts/Supplemental/ChalkboardSE.ttc", 1),
}


def font(key: str, size: int) -> ImageFont.FreeTypeFont:
    path, idx = F[key]
    return ImageFont.truetype(path, int(size), index=idx)


def rng_for(cid: str) -> random.Random:
    return random.Random(int(hashlib.sha256(cid.encode()).hexdigest()[:12], 16))


# ------------------------------------------------------------------ geometry helpers
def _coeffs(src, dst):
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    return np.linalg.solve(np.array(A, float), np.array(B, float)).tolist()


def warp(img: Image.Image, rnd: random.Random, amount: float = 0.08, pad: int = 0) -> Image.Image:
    """Random perspective warp of an RGBA image (corners jittered by `amount` of size)."""
    img = img.convert("RGBA")
    if pad:
        img = ImageOps.expand(img, pad, fill=(0, 0, 0, 0))
    w, h = img.size
    j = lambda s: rnd.uniform(-amount, amount) * s
    dst = [(j(w) + 0, j(h) + 0), (w + j(w), j(h)), (w + j(w), h + j(h)), (j(w), h + j(h))]
    minx, miny = min(p[0] for p in dst), min(p[1] for p in dst)
    dst = [(x - minx, y - miny) for x, y in dst]
    W_, H_ = int(max(p[0] for p in dst)) + 2, int(max(p[1] for p in dst)) + 2
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    return img.transform((W_, H_), Image.PERSPECTIVE, _coeffs(src, dst), Image.BICUBIC)


def paste_center(bg: Image.Image, fg: Image.Image, cx: float, cy: float) -> None:
    x, y = int(cx - fg.width / 2), int(cy - fg.height / 2)
    bg.alpha_composite(fg, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


def glare(img: Image.Image, cx: float, cy: float, rx: float, ry: float, strength: float = 0.85) -> Image.Image:
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    a = np.clip(np.exp(-d * 1.6) * strength, 0, 1)[..., None]
    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    arr = arr * (1 - a) + 255 * a
    out = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    if img.mode == "RGBA":
        out.putalpha(img.getchannel("A"))
    return out


def lowfreq(rnd: random.Random, w: int, h: int, cells: int = 4) -> np.ndarray:
    g = np.array([[rnd.random() for _ in range(cells + 1)] for _ in range(cells + 1)], np.float32)
    im = Image.fromarray((g * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(im).astype(np.float32) / 255.0


def camera_finish(img: Image.Image, rnd: random.Random, out: Path, light: float = 0.18, blur: float = 0.7,
                  noise: float = 5.0, max_side: int = 1600, quality: int = 85) -> None:
    img = img.convert("RGB")
    ang = rnd.uniform(-1.6, 1.6)
    w, h = img.size
    img = img.rotate(ang, Image.BICUBIC, expand=False)
    k = 0.035
    img = img.crop((int(w * k), int(h * k), int(w * (1 - k)), int(h * (1 - k))))
    w, h = img.size
    arr = np.asarray(img).astype(np.float32)
    lf = lowfreq(rnd, w, h, 3)
    arr *= (1 - light / 2 + light * lf)[..., None]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    vig = 1 - 0.28 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 2
    arr *= vig[..., None]
    nrng = np.random.default_rng(rnd.randrange(1 << 30))
    arr += nrng.normal(0, noise, arr.shape)
    img = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    tmp = out.with_suffix(".tmp.jpg")
    img.save(tmp, quality=62)
    img = Image.open(tmp).convert("RGB")
    tmp.unlink()
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=quality, optimize=True)


def load_bg(key: str, crop=(0, 0, 1, 1), flip: bool = False, target: int = 1600, aspect: float | None = None) -> Image.Image:
    im = Image.open(SRC / f"{key}.jpg").convert("RGB")
    if flip:
        im = ImageOps.mirror(im)
    w, h = im.size
    x0, y0, x1, y1 = crop
    im = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
    if aspect:  # centre-crop to aspect (w/h)
        w, h = im.size
        if w / h > aspect:
            nw = int(h * aspect); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = int(w / aspect); im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    s = target / max(im.size)
    return im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS).convert("RGBA")


# ------------------------------------------------------------------ synthetic objects
def text_w(d: ImageDraw.ImageDraw, s: str, f) -> int:
    b = d.textbbox((0, 0), s, font=f)
    return b[2] - b[0]


def nameplate(tag: str, mfr: str, lines: list[str], rnd: random.Random, glare_on_tag: bool = False) -> Image.Image:
    W_ = 900
    H_ = 250 + 58 * len(lines)
    base = np.full((H_, W_), 188, np.float32)
    nrng = np.random.default_rng(rnd.randrange(1 << 30))
    streaks = nrng.normal(0, 9, (H_, 1)) + nrng.normal(0, 4, (H_, W_))
    base += streaks + np.linspace(-14, 18, W_)[None, :]
    rgb = np.stack([base, base + 2, base + 6], -1).clip(0, 255).astype(np.uint8)
    im = Image.fromarray(rgb).convert("RGBA")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 8, W_ - 8, H_ - 8), 18, outline=(60, 62, 66, 255), width=6)
    for (x, y) in [(34, 34), (W_ - 34, 34), (34, H_ - 34), (W_ - 34, H_ - 34)]:
        d.ellipse((x - 11, y - 11, x + 11, y + 11), fill=(150, 152, 156, 255), outline=(80, 80, 84, 255), width=2)
    ink = (28, 30, 34, 255)
    d.text((70, 36), mfr, font=font("black", 50), fill=ink)
    d.line((60, 112, W_ - 60, 112), fill=ink, width=3)
    d.text((70, 124), "EQUIPMENT TAG", font=font("helvb", 24), fill=(70, 72, 76, 255))
    ft = font("din", 104)
    d.text((330, 112), tag, font=ft, fill=ink)
    y = 240
    for ln in lines:
        d.text((70, y), ln, font=font("menlob", 38), fill=ink)
        y += 58
    if glare_on_tag:  # round off the two left corners of the last glyph: a B now reads like an 8
        bb = d.textbbox((330, 112), tag, font=ft)
        lb = d.textbbox((330 + text_w(d, tag[:-1], ft), 112), tag[-1], font=ft)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        for yy_ in (lb[1] + lh * 0.04, lb[3] - lh * 0.04):
            im = glare(im, lb[0] + lw * 0.02, yy_, lw * 0.26, lh * 0.16, 0.99)
        im = glare(im, lb[0] - 10, lb[1] + lh * 0.5, 230, 120, 0.35)
    return im


def label(lines: list[str], kind: str, rnd: random.Random, glare_last: bool = False) -> Image.Image:
    if kind == "crate":
        _d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        W_ = max(760, 90 + max(text_w(_d, ln, font("black" if i == 0 else "narrow", 76 if i == 0 else 60)) for i, ln in enumerate(lines)))
        H_ = 120 + 74 * len(lines)
        bgc = (226, 214, 186, 255) if rnd.random() < 0.5 else (240, 238, 232, 255)
        im = Image.new("RGBA", (W_, H_), bgc)
        d = ImageDraw.Draw(im)
        d.rectangle((10, 10, W_ - 10, H_ - 10), outline=(30, 30, 30, 255), width=5)
        y = 34
        for i, ln in enumerate(lines):
            f = font("black" if i == 0 else "narrow", 76 if i == 0 else 60)
            d.text((40, y), ln, font=f, fill=(25, 25, 28, 255))
            y += 92 if i == 0 else 72
        # stencil wear
        arr = np.asarray(im).astype(np.float32)
        nrng = np.random.default_rng(rnd.randrange(1 << 30))
        arr[..., :3] += nrng.normal(0, 10, arr[..., :3].shape)
        im = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    else:  # engraved lamacoid
        W_ = 820
        H_ = 60 + 120 + 62 * (len(lines) - 1)
        im = Image.new("RGBA", (W_, H_), (24, 24, 26, 255))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((4, 4, W_ - 4, H_ - 4), 10, outline=(90, 90, 90, 255), width=3)
        ft = font("din", 120)
        tw = text_w(d, lines[0], ft)
        d.text(((W_ - tw) / 2, 22), lines[0], font=ft, fill=(245, 245, 245, 255))
        y = 150
        for ln in lines[1:]:
            f = font("helvb", 44)
            d.text(((W_ - text_w(d, ln, f)) / 2, y), ln, font=f, fill=(235, 235, 235, 255))
            y += 62
        if glare_last:
            tw0 = text_w(d, lines[0][:-1], ft)
            lw = text_w(d, lines[0][-1], ft)
            gx_ = (W_ - tw) / 2 + tw0 + lw / 2
            blob = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(blob).ellipse((gx_ - lw * 1.0, 0, gx_ + lw * 1.1, 165), fill=(252, 252, 250, 255))
            im.alpha_composite(blob.filter(ImageFilter.GaussianBlur(10)))
            for _ in range(2):
                im = glare(im, gx_, 85, lw * 1.0, 80, 1.0)
            im = glare(im, gx_, 85, 240, 130, 0.6)
    return im


def fake_qr(seed: str, n: int = 21, px: int = 7) -> Image.Image:
    r = random.Random(seed)
    im = Image.new("RGBA", (n * px + 2 * px, n * px + 2 * px), (255, 255, 255, 255))
    d = ImageDraw.Draw(im)
    for i in range(n):
        for j in range(n):
            finder = any(i0 <= i < i0 + 7 and j0 <= j < j0 + 7 for i0, j0 in [(0, 0), (0, n - 7), (n - 7, 0)])
            if finder:
                on = (i in (0, 6) or j in (0, 6) or (2 <= (i % (n - 7) if i >= n - 7 else i) <= 4 and 2 <= (j % (n - 7) if j >= n - 7 else j) <= 4))
                ii = i - (n - 7) if i >= n - 7 else i
                jj = j - (n - 7) if j >= n - 7 else j
                on = ii in (0, 6) or jj in (0, 6) or (2 <= ii <= 4 and 2 <= jj <= 4)
            else:
                on = r.random() < 0.48
            if on:
                d.rectangle(((j + 1) * px, (i + 1) * px, (j + 2) * px - 1, (i + 2) * px - 1), fill=(0, 0, 0, 255))
    return im


def door_sign(text: str, sub: str) -> Image.Image:
    ft = font("dinalt", 92)
    tw = ImageDraw.Draw(Image.new("RGB", (10, 10))).textbbox((0, 0), text, font=ft)[2]
    W_, H_ = max(760, tw + 290), 300
    im = Image.new("RGBA", (W_, H_), (28, 52, 92, 255))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, W_ - 6, H_ - 6), 16, outline=(220, 226, 235, 255), width=4)
    d.text((34, 40), text, font=ft, fill=(255, 255, 255, 255))
    d.text((36, 160), sub, font=font("helvb", 44), fill=(220, 228, 240, 255))
    for k in range(9):  # braille dots
        d.ellipse((40 + k * 26, 236, 50 + k * 26, 246), fill=(200, 210, 225, 255))
    q = fake_qr(text).resize((180, 180), Image.NEAREST)
    im.alpha_composite(q, (W_ - 210, 60))
    return im


def hold_tag(lines: list[str]) -> Image.Image:
    W_, H_ = 360, 120 + 64 * len(lines)
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(40, 0), (W_ - 40, 0), (W_, 40), (W_, H_), (0, H_), (0, 40)], fill=(196, 28, 32, 255))
    d.ellipse((W_ / 2 - 16, 18, W_ / 2 + 16, 50), fill=(0, 0, 0, 0), outline=(240, 240, 240, 255), width=4)
    y = 80
    for i, ln in enumerate(lines):
        f = font("black" if i == 0 else "helvb", 56 if i == 0 else 34)
        d.text(((W_ - text_w(d, ln, f)) / 2, y), ln, font=f, fill=(255, 255, 255, 255))
        y += 72 if i == 0 else 50
    return im


def cover(img: Image.Image, box, rnd: random.Random) -> None:
    w, h = img.size
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    ring = img.crop((max(0, x0 - 12), max(0, y0 - 12), min(w, x1 + 12), min(h, y1 + 12))).convert("RGB")
    med = tuple(int(v) for v in np.median(np.asarray(ring).reshape(-1, 3), axis=0))
    patch = Image.new("RGB", (x1 - x0, y1 - y0), med)
    arr = np.asarray(patch).astype(np.float32)
    nrng = np.random.default_rng(rnd.randrange(1 << 30))
    arr += nrng.normal(0, 4, arr.shape)
    patch = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5))
    mask = Image.new("L", patch.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, patch.width, patch.height), 8, fill=255)
    img.paste(patch.convert("RGBA"), (x0, y0), mask.filter(ImageFilter.GaussianBlur(3)))


def dent(img: Image.Image, cx: float, cy: float, r: float) -> Image.Image:
    """Impact dent: dark bruise with a bright lip on the lit side and a few creases."""
    w, h = img.size
    cx, cy, r = cx * w, cy * h, r * min(w, h)
    arr = np.asarray(img.convert("RGB")).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = (xx - cx) / r, (yy - cy) / (r * 0.8)
    d = np.sqrt(dx ** 2 + dy ** 2)
    bowl = np.exp(-(d ** 2) * 2.2)
    shade = 1 - 0.38 * bowl * (0.6 + 0.4 * np.tanh(dx * 2 + dy))
    lip = 1 + 0.12 * np.exp(-((d - 0.8) / 0.22) ** 2) * np.clip(-dx, 0, 1)
    arr *= (shade * lip)[..., None]
    out = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).convert("RGBA")
    dr = ImageDraw.Draw(out)
    rr = random.Random(int(cx * 7 + cy))
    for _ in range(2):
        a = rr.uniform(0, math.pi)
        L = r * rr.uniform(0.3, 0.6)
        x0, y0 = cx + rr.uniform(-0.2, 0.2) * r, cy + rr.uniform(-0.2, 0.2) * r
        dr.line((x0 - L * math.cos(a), y0 - L * math.sin(a), x0 + L * math.cos(a), y0 + L * math.sin(a)),
                fill=(20, 30, 28, 70), width=2)
    return out.filter(ImageFilter.GaussianBlur(0.8))


def compose_photo(make: dict, rnd: random.Random, aspect: float = 4 / 3) -> Image.Image:
    img = load_bg(make["bg"], make.get("crop", (0, 0, 1, 1)), make.get("flip", False), aspect=aspect)
    W_, H_ = img.size
    if make.get("cover"):
        boxes = make["cover"] if isinstance(make["cover"][0], (list, tuple)) else [make["cover"]]
        for bx in boxes:
            cover(img, bx, rnd)
    if make.get("dent"):
        img = dent(img, *make["dent"])
    for s in make.get("signs", []):
        sg = warp(door_sign(s["text"], s["sub"]), rnd, 0.05)
        sg = sg.resize((int(s["w"] * W_), int(s["w"] * W_ * sg.height / sg.width)), Image.LANCZOS)
        paste_center(img, sg, s["at"][0] * W_, s["at"][1] * H_)
    if make.get("nameplate"):
        n = make["nameplate"]
        npl = nameplate(n["tag"], n["mfr"], n["lines"], rnd, make.get("glare_on_tag", False))
        npl = warp(npl, rnd, 0.07)
        npl = npl.resize((int(n["w"] * W_), int(n["w"] * W_ * npl.height / npl.width)), Image.LANCZOS)
        npl = npl.filter(ImageFilter.GaussianBlur(0.6))
        paste_center(img, npl, n["at"][0] * W_, n["at"][1] * H_)
    for lb in make.get("labels", []):
        li = label(lb["lines"], lb["kind"], rnd, lb.get("glare_last", False))
        li = li.rotate(lb.get("rot", 0), Image.BICUBIC, expand=True)
        li = warp(li, rnd, 0.06)
        li = li.resize((int(lb["w"] * W_), int(lb["w"] * W_ * li.height / li.width)), Image.LANCZOS)
        paste_center(img, li.filter(ImageFilter.GaussianBlur(0.5)), lb["at"][0] * W_, lb["at"][1] * H_)
    for t in make.get("tags", []):
        ti = warp(hold_tag(t["text"]).rotate(rnd.uniform(-12, 12), Image.BICUBIC, expand=True), rnd, 0.05)
        ti = ti.resize((int(t["w"] * W_), int(t["w"] * W_ * ti.height / ti.width)), Image.LANCZOS)
        paste_center(img, ti, t["at"][0] * W_, t["at"][1] * H_)
    if rnd.random() < 0.5 and not make.get("glare_on_tag"):
        img = glare(img, rnd.uniform(0.2, 0.8) * W_, rnd.uniform(0.1, 0.4) * H_, W_ * 0.12, H_ * 0.08, 0.35)
    return img


# ------------------------------------------------------------------ documents
def document_page(m: dict, project: dict, rnd: random.Random) -> Image.Image:
    W_, H_ = 1100, 1424
    im = Image.new("RGBA", (W_, H_), (250, 249, 245, 255))
    d = ImageDraw.Draw(im)
    ink = (22, 24, 30, 255)
    title = {"packing_list": "PACKING LIST", "bol": "STRAIGHT BILL OF LADING", "delivery_ticket": "DELIVERY TICKET"}[m["doc"]]
    d.text((60, 44), m["vendor"].upper(), font=font("helvb", 40), fill=ink)
    d.text((60, 94), "Shipping / Distribution", font=font("helv", 22), fill=(90, 90, 90, 255))
    tf = font("helvb", 30)
    d.rectangle((W_ - 80 - text_w(d, title, tf), 92, W_ - 60, 136), fill=(30, 32, 38, 255))
    d.text((W_ - 70 - text_w(d, title, tf), 97), title, font=tf, fill=(250, 250, 250, 255))
    d.line((60, 150, W_ - 60, 150), fill=ink, width=3)
    fl, fv = font("helv", 22), font("menlob", 26)
    rows = [("DOCUMENT NO.", m["doc_no"]), ("CUSTOMER PO", m["po"]), ("SHIP DATE", m["date"]), ("CARRIER", m["carrier"])]
    for i, (k, v) in enumerate(rows):
        x, y = 60 + (i % 2) * 520, 175 + (i // 2) * 70
        d.text((x, y), k, font=fl, fill=(100, 100, 100, 255))
        d.text((x, y + 26), v, font=fv, fill=ink)
    d.text((60, 330), "SHIP TO", font=fl, fill=(100, 100, 100, 255))
    addr = [project["name"].split(" - ")[0].upper() + " JOBSITE", project["site_address"].replace(" (fictional)", ""), ("DELIVER TO: GATE 1 - CALL SUPT ON ARRIVAL" if project["id"] == "alpha" else "DELIVER TO: EAST SERVICE GATE - CALL PLANT OFFICE")]
    for i, a in enumerate(addr):
        d.text((60, 356 + i * 32), a, font=font("helv", 26), fill=ink)
    y = 480
    if m.get("banner"):
        d.rectangle((60, y, W_ - 60, y + 56), outline=ink, width=3)
        bf = font("helvb", 24)
        d.text((76, y + 15), m["banner"], font=bf, fill=ink)
        y += 80
    cols = [(60, "LN"), (130, "DESCRIPTION"), (800, "ORDERED"), (940, "SHIPPED")]
    d.rectangle((60, y, W_ - 60, y + 44), fill=(225, 225, 225, 255))
    for x, c in cols:
        d.text((x + 8, y + 10), c, font=font("helvb", 22), fill=ink)
    y += 44
    for ln in m["lines"]:
        d.line((60, y + 64, W_ - 60, y + 64), fill=(180, 180, 180, 255), width=1)
        d.text((76, y + 18), ln[0], font=fv, fill=ink)
        desc = ln[1]
        df = font("helv", 24)
        if text_w(d, desc, df) > 650:
            cut = desc.rfind(" ", 0, 52)
            d.text((138, y + 6), desc[:cut], font=df, fill=ink)
            d.text((138, y + 34), desc[cut + 1:], font=df, fill=ink)
        else:
            d.text((138, y + 18), desc, font=df, fill=ink)
        d.text((830, y + 18), ln[2], font=fv, fill=ink)
        d.text((970, y + 18), ln[3], font=fv, fill=ink)
        y += 64
    y += 30
    tot = sum(int(l[3]) for l in m["lines"])
    d.text((640, y), f"TOTAL PIECES SHIPPED: {tot}", font=font("helvb", 26), fill=ink)
    y += 70
    d.text((60, y), "Shipper certifies the above-named materials are properly classified, packaged and marked.", font=font("helv", 19), fill=(90, 90, 90, 255))
    # receiving block
    yb = H_ - 360
    d.rectangle((60, yb, W_ - 60, H_ - 80), outline=ink, width=2)
    d.text((76, yb + 12), "RECEIVED BY (CONSIGNEE) / EXCEPTIONS", font=font("helvb", 22), fill=ink)
    d.line((76, H_ - 130, 520, H_ - 130), fill=ink, width=1)
    d.text((76, H_ - 120), "SIGNATURE / DATE", font=font("helv", 18), fill=(100, 100, 100, 255))
    # handwriting
    hand = Image.new("RGBA", (W_, 200), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hand)
    hd.text((10, 10), m.get("received_note", ""), font=font("hand", 44), fill=(20, 40, 140, 235))
    hd.text((40, 110), ("gate-1  " if project["id"] == "alpha" else "east gate  ") + m["date"][:5], font=font("hand", 34), fill=(20, 40, 140, 220))
    hand = hand.rotate(rnd.uniform(-3, 2), Image.BICUBIC)
    im.alpha_composite(hand, (90, yb + 50))
    # RECEIVED stamp
    st = Image.new("RGBA", (420, 120), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    sd.rounded_rectangle((4, 4, 416, 116), 10, outline=(180, 30, 40, 200), width=6)
    sd.text((30, 14), "RECEIVED", font=font("black", 52), fill=(180, 30, 40, 190))
    sd.text((40, 80), "PROJECT ALPHA  GATE 1" if project["id"] == "alpha" else "CUP RECEIVING", font=font("helvb", 24), fill=(180, 30, 40, 190))
    st = st.rotate(rnd.uniform(-14, -6), Image.BICUBIC, expand=True)
    im.alpha_composite(st, (W_ - 480, yb + 120))
    return im


def board_page(spec_board: dict, rnd: random.Random) -> Image.Image:
    style = spec_board["style"]
    if style == "whiteboard":
        W_, H_ = 1500, 1000
        im = Image.new("RGBA", (W_, H_), (244, 246, 247, 255))
        arr = np.asarray(im).astype(np.float32)
        lf = lowfreq(rnd, W_, H_, 5)
        arr[..., :3] -= (lf * 18)[..., None]  # ghosting of old marker
        im = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, W_ - 1, H_ - 1), outline=(150, 152, 156, 255), width=18)
        colors = {"k": (25, 25, 30, 255), "b": (20, 50, 170, 255), "r": (190, 25, 30, 255)}
        y = 50
        for col, sc, txt in spec_board["lines"]:
            f = font("marker", int(54 * sc))
            line = Image.new("RGBA", (W_, int(90 * sc)), (0, 0, 0, 0))
            ImageDraw.Draw(line).text((0, 0), txt, font=f, fill=colors[col])
            line = line.rotate(rnd.uniform(-1.2, 1.2), Image.BICUBIC)
            im.alpha_composite(line, (60 + int(rnd.uniform(-6, 6)), y))
            y += int(98 * sc)
        d = ImageDraw.Draw(im)
        d.line((60, 140, 900, 146), fill=(25, 25, 30, 255), width=4)
        # eraser smudge
        im = glare(im, W_ * 0.82, H_ * 0.75, 160, 70, 0.25)
        return im
    # legal pad
    W_, H_ = 1000, 1300
    im = Image.new("RGBA", (W_, H_), (252, 244, 160, 255))
    d = ImageDraw.Draw(im)
    for yy in range(200, H_, 62):
        d.line((0, yy, W_, yy), fill=(120, 160, 200, 255), width=2)
    d.line((120, 0, 120, H_), fill=(210, 90, 90, 255), width=3)
    d.rectangle((0, 0, W_, 90), fill=(170, 40, 40, 255))
    y = 152
    for col, sc, txt in spec_board["lines"]:
        f = font("hand", int(52 * sc))
        line = Image.new("RGBA", (W_, 90), (0, 0, 0, 0))
        ImageDraw.Draw(line).text((0, 0), txt, font=f, fill=(25, 30, 110, 240))
        line = line.rotate(rnd.uniform(-1.5, 1.5), Image.BICUBIC)
        im.alpha_composite(line, (150, y))
        y += 124
    return im


def photograph_document(page: Image.Image, rnd: random.Random, surface_key: str, out: Path, glare_on: bool = False,
                        clipboard: bool = True, occlude: bool = True) -> None:
    pw, ph = page.size
    # crumple: displacement + shading
    lf1, lf2 = lowfreq(rnd, pw, ph, 7), lowfreq(rnd, pw, ph, 7)
    yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
    sx = (xx + (lf1 - 0.5) * 10).clip(0, pw - 1).astype(int)
    sy = (yy + (lf2 - 0.5) * 10).clip(0, ph - 1).astype(int)
    arr = np.asarray(page).astype(np.float32)[sy, sx]
    gyy, gxx = np.gradient(lf1)
    arr[..., :3] *= (1 + (gxx + gyy) * 40)[..., None].clip(0.8, 1.15)
    page = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    if clipboard:
        board = Image.new("RGBA", (pw + 120, ph + 200), (120, 84, 52, 255))
        bd = ImageDraw.Draw(board)
        bd.rounded_rectangle((0, 0, board.width - 1, board.height - 1), 30, fill=(118, 82, 50, 255))
        board.alpha_composite(page, (60, 140))
        bd.rounded_rectangle((board.width / 2 - 160, 40, board.width / 2 + 160, 190), 18, fill=(170, 172, 176, 255), outline=(90, 90, 95, 255), width=4)
        page = board
    bg = load_bg(surface_key, (0.1, 0.4, 0.9, 1.0), target=1600, aspect=4 / 3).filter(ImageFilter.GaussianBlur(6))
    W_, H_ = bg.size
    if clipboard:
        s = (H_ * rnd.uniform(1.0, 1.12)) / page.height
    else:
        s = min(H_ / page.height, W_ / page.width) * rnd.uniform(0.86, 0.95)
    page = page.resize((int(page.width * s), int(page.height * s)), Image.LANCZOS)
    page = warp(page, rnd, 0.06)
    # soft drop shadow
    sh = Image.new("RGBA", page.size, (0, 0, 0, 0))
    sh.putalpha(page.getchannel("A").point(lambda a: int(a * 0.45)))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    cx, cy = W_ / 2 + rnd.uniform(-60, 60), H_ / 2 + rnd.uniform(-20, 30)
    paste_center(bg, sh, cx + 18, cy + 22)
    paste_center(bg, page, cx, cy)
    # shadow band (phone / person shadow) across one side
    arr = np.asarray(bg).astype(np.float32)
    yy, xx = np.mgrid[0:H_, 0:W_].astype(np.float32)
    ang = rnd.uniform(-0.8, 0.8)
    band = (xx * math.cos(ang) + yy * math.sin(ang)) / W_
    t0 = rnd.uniform(0.55, 0.75)
    arr[..., :3] *= (1 - 0.32 * (1 / (1 + np.exp(-(band - t0) * 40))))[..., None]
    bg = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    if glare_on:
        bg = glare(bg, W_ * rnd.uniform(0.35, 0.6), H_ * rnd.uniform(0.25, 0.4), W_ * 0.11, H_ * 0.07, 0.92)
    if occlude:  # a pen lying across a corner
        pen = Image.new("RGBA", (520, 34), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pen)
        pd.rounded_rectangle((0, 0, 519, 33), 16, fill=(18, 30, 80, 255))
        pd.rectangle((380, 4, 430, 29), fill=(200, 200, 205, 255))
        pen = pen.rotate(rnd.uniform(20, 40), Image.BICUBIC, expand=True)
        paste_center(bg, pen, W_ * rnd.uniform(0.7, 0.8), H_ * rnd.uniform(0.15, 0.25))
    camera_finish(bg, rnd, out, light=0.25, blur=0.8, noise=4.5)


# ------------------------------------------------------------------ audio
def wav_duration(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def say_wav(text: str, voice: str, rate: int, out: Path, tmpdir: Path) -> float:
    aiff = tmpdir / (out.stem + ".aiff")
    t = text.replace("...", "[[slnc 600]]").replace(". ", ". [[slnc 250]]").replace(", ", ", [[slnc 80]]")
    subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", str(aiff), t], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(out)], check=True)
    return wav_duration(out)


def read_pcm(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)


def write_pcm(p: Path, x: np.ndarray, sr: int = 16000) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(x.clip(-32767, 32767).astype(np.int16).tobytes())


def room_tone(n: int, rnd: random.Random, level: float = 180.0) -> np.ndarray:
    g = np.random.default_rng(rnd.randrange(1 << 30))
    white = g.normal(0, 1, n)
    brown = np.cumsum(white)
    brown -= np.convolve(brown, np.ones(800) / 800, mode="same")
    brown /= (np.abs(brown).max() + 1e-6)
    hum = 0.15 * np.sin(2 * np.pi * 60 * np.arange(n) / 16000)
    return (brown + hum + 0.2 * white / 3) * level


def voice_note(text: str, role: str, roles: dict, out: Path, rnd: random.Random, tmp: Path, min_len: float = 15.5) -> dict:
    v = roles[role]
    raw = tmp / f"{out.stem}_raw.wav"
    say_wav(text, v["voice"], v["rate"], raw, tmp)
    x = read_pcm(raw)
    lead = int(16000 * rnd.uniform(0.6, 1.1))
    tail = int(16000 * 0.8)
    total = max(len(x) + lead + tail, int(min_len * 16000))
    y = np.zeros(total, np.float32)
    y[lead:lead + len(x)] += x * 0.9
    y += room_tone(total, rnd)
    write_pcm(out, y)
    return {"role": role, "voice": v["voice"], "t_start": round(lead / 16000, 2), "t_end": round((lead + len(x)) / 16000, 2),
            "duration": round(total / 16000, 2), "text": text}


def meeting(turns: list, roles: dict, out: Path, rnd: random.Random, tmp: Path) -> list[dict]:
    pieces, segs, t = [], [], 1.0
    pieces.append(np.zeros(16000, np.float32))
    for i, (role, text) in enumerate(turns):
        p = tmp / f"turn_{i:02d}.wav"
        v = roles[role]
        say_wav(text, v["voice"], v["rate"] + rnd.randint(-8, 8), p, tmp)
        x = read_pcm(p) * rnd.uniform(0.7, 1.0)  # distance to the phone varies
        segs.append({"turn": i, "role": role, "t_start": round(t, 2), "t_end": round(t + len(x) / 16000, 2), "text": text})
        pieces.append(x)
        gap = rnd.uniform(0.35, 0.95)
        pieces.append(np.zeros(int(gap * 16000), np.float32))
        t += len(x) / 16000 + gap
    y = np.concatenate(pieces)
    y += room_tone(len(y), rnd, 260)
    write_pcm(out, y)
    return segs


def kenburns_segment(frame: Path, dur: float, out: Path, rnd: random.Random) -> None:
    fps = 25
    n = int(dur * fps)
    z1 = rnd.uniform(1.12, 1.22)
    direction = rnd.choice([1, -1])
    zexpr = f"1+({z1}-1)*on/{n}" if direction > 0 else f"{z1}-({z1}-1)*on/{n}"
    pan = rnd.choice(["iw/2-(iw/zoom/2)+(on/{n}-0.5)*iw*0.06", "iw/2-(iw/zoom/2)-(on/{n}-0.5)*iw*0.06"]).format(n=n)
    vf = (f"scale=2560:1440,zoompan=z='{zexpr}':x='{pan}':y='ih/2-(ih/zoom/2)':d={n}:s=1280x720:fps={fps},"
          f"noise=alls=6:allf=t,format=yuv420p")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(frame), "-vf", vf, "-t", f"{dur:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "27", "-r", str(fps), str(out)], check=True)


def video(spec, cap: dict, out_dir: Path, rnd: random.Random, tmp: Path) -> dict:
    segs, clips, narr, t = [], [], [], 0.0
    for i, (secs, bg, crop, ov, role, text, note) in enumerate(spec.VIDEO):
        make = {"bg": bg, "crop": crop, **ov}
        img = compose_photo(make, rnd, aspect=16 / 9)
        fpath = tmp / f"vf_{i}.jpg"
        img.convert("RGB").save(fpath, quality=92)
        v = spec.ROLES[role]
        wp = tmp / f"vn_{i}.wav"
        nd = say_wav(text, v["voice"], v["rate"], wp, tmp)
        dur = max(secs, nd + 1.6)
        clip = tmp / f"seg_{i}.mp4"
        kenburns_segment(fpath, dur, clip, rnd)
        clips.append(clip)
        narr.append((t + 0.6, wp))
        seginfo = {"segment": i + 1, "t_start": round(t, 2), "t_end": round(t + dur, 2),
                   "narration_t_start": round(t + 0.6, 2), "narration_t_end": round(t + 0.6 + nd, 2),
                   "narration": text, "background_photo": bg, "truth_note": note}
        seginfo.update(spec.VIDEO_SEGMENT_TRUTH[i])
        segs.append(seginfo)
        t += dur
    lst = tmp / "concat.txt"
    lst.write_text("".join(f"file '{c}'\n" for c in clips))
    vid = tmp / "video_noaudio.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vid)], check=True)
    total = int(t * 16000) + 16000
    y = np.zeros(total, np.float32)
    for st, wp in narr:
        x = read_pcm(wp)
        s0 = int(st * 16000)
        y[s0:s0 + len(x)] += x[: max(0, min(len(x), total - s0))] * 0.9
    y += room_tone(total, rnd, 420)  # outdoor / plant noise
    ap = tmp / "narr.wav"
    write_pcm(ap, y[: int(t * 16000)])
    out = ROOT / "data/projects" / spec.PROJECT["id"] / cap["file"]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(vid), "-i", str(ap), "-c:v", "copy", "-c:a", "aac", "-b:a", "64k",
                    "-ar", "16000", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    return {"capture_id": cap["capture_id"], "file": cap["file"], "duration": round(t, 2), "segments": segs}


# ------------------------------------------------------------------ driver
def render(project: str, only: list[str] | None = None) -> None:
    spec = importlib.import_module(f"spec_{project}")
    pdir = ROOT / "data/projects" / project
    truth = pdir / "truth"
    tmp = Path(tempfile.mkdtemp(prefix=f"strata_{project}_"))
    transcripts_path = truth / "transcripts.json"
    transcripts = json.loads(transcripts_path.read_text()) if transcripts_path.exists() else {}
    for cap in spec.CAPTURES:
        cid = cap["capture_id"]
        if only and cid not in only:
            continue
        rnd = rng_for(project + cid)
        out = pdir / cap["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        mk = cap["make"]
        kind = cap["kind"]
        if kind in ("photo", "nameplate"):
            img = compose_photo(mk, rnd)
            camera_finish(img, rnd, out)
        elif kind == "slip":
            page = document_page(mk, spec.PROJECT, rnd)
            photograph_document(page, rnd, mk.get("surface", "dock" if project == "alpha" else "gen_hospital"), out,
                                glare_on=mk.get("glare", False))
        elif kind == "whiteboard":
            b = spec.WHITEBOARDS[mk["board"]]
            page = board_page(b, rnd)
            photograph_document(page, rnd, mk.get("surface", "warehouse" if b["style"] == "legal_pad" else "dock"), out,
                                glare_on=b["style"] == "whiteboard", clipboard=b["style"] == "legal_pad", occlude=False)
        elif kind == "voice":
            info = voice_note(mk["text"], mk["speaker"], spec.ROLES, out, rnd, tmp)
            info["decision"] = getattr(spec, "VOICE_DECISIONS", {}).get(cid)
            transcripts[cid] = {"kind": "voice", "file": cap["file"], **info}
        elif kind == "meeting":
            segs = meeting(spec.MEETING, spec.ROLES, out, rnd, tmp)
            decisions = []
            for dsc in getattr(spec, "MEETING_DECISIONS", []):
                ts = [segs[i] for i in dsc["turns"]]
                decisions.append({**{k: v for k, v in dsc.items() if k != "turns"}, "turns": dsc["turns"],
                                  "t_start": ts[0]["t_start"], "t_end": ts[-1]["t_end"]})
            transcripts[cid] = {"kind": "meeting", "file": cap["file"], "duration": round(wav_duration(out), 2),
                                "voices": {r: spec.ROLES[r]["voice"] for r in {s["role"] for s in segs}},
                                "turns": segs, "decisions": decisions}
        elif kind == "video":
            info = video(spec, cap, pdir, rnd, tmp)
            (truth / f"video_segments_{cid}.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
        print(f"  {cid:<8} {kind:<10} {cap['file']}")
    transcripts_path.write_text(json.dumps(transcripts, indent=1, ensure_ascii=False))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    proj = sys.argv[1] if len(sys.argv) > 1 else "alpha"
    render(proj, sys.argv[2:] or None)
