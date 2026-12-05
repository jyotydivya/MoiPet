"""Cleans and slices the user's pixel-art dog sheet into the `default_dog` sprite pack.

Source: assets/source/dog_sheet.png  (1536x1024, 8 columns x 8 rows of 192x128 cells, one animation per row)
  row0 idle/blink  row1 walk  row2 run  row3 sit  row4 sleep  row5 jump  row6 play with paws  row7 stretch

Cleaning: the sheet has a noisy near-white fake-transparency background and grey grid lines baked in. Per cell we flood-fill from the
cell border through "background-like" pixels (light, low saturation). The dog's dark outline stops the fill, so enclosed whites
(eye highlights, muzzle) are kept. A 2-pass halo trim removes light fringe pixels touching the background.

Run: python tools/build_dog_sprites.py            (writes character_packs/default_dog/sprites/*.png + character.json)
"""
from __future__ import annotations
import json, sys
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "source" / "dog_sheet.png"
OUT = ROOT / "character_packs" / "default_dog"
COLS, ROWS = 8, 8
INSET = 3          # drop the grid-line pixels at each cell edge


def validate(im: Image.Image) -> tuple[int, int]:
    w, h = im.size
    assert w % COLS == 0 and h % ROWS == 0, f"sheet {w}x{h} does not divide into {COLS}x{ROWS}"
    cw, ch = w // COLS, h // ROWS
    a = np.asarray(im.convert("RGB")).astype(int)
    # grid lines are mid-grey, low saturation, and run the full length of the cell borders
    def is_line(px): return (px.max(-1) - px.min(-1) <= 8) & (px.mean(-1) < 232)
    hits = []
    for k in range(1, COLS):
        col = a[:, k * cw - 2: k * cw + 2]; hits.append(is_line(col).any(axis=1).mean())
    for k in range(1, ROWS):
        row = a[k * ch - 2: k * ch + 2, :]; hits.append(is_line(row).any(axis=0).mean())
    weak = [i for i, v in enumerate(hits) if v < 0.5]
    print(f"weak borders (index; cols first): {weak}")
    print(f"sheet {w}x{h}, cell {cw}x{ch}, grid-line coverage on predicted borders: min {min(hits):.2f} mean {np.mean(hits):.2f}")
    assert np.mean(hits) > 0.6, "predicted borders do not match the sheet's grid lines"
    return cw, ch


def key_cell(cell: np.ndarray) -> np.ndarray:
    """cell: HxWx3 uint8 -> HxWx4 with real transparency."""
    h, w, _ = cell.shape
    c = cell.astype(int)
    mx, mn = c.max(-1), c.min(-1)
    bg_like = (mn >= 168) & (mx - mn <= 24)
    bg = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg_like[y, x] and not bg[y, x]: bg[y, x] = True; q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if bg_like[y, x] and not bg[y, x]: bg[y, x] = True; q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and bg_like[ny, nx] and not bg[ny, nx]:
                bg[ny, nx] = True; q.append((ny, nx))
    # halo trim: light, low-saturation fringe touching the background
    fringe = (mn >= 140) & (mx - mn <= 40)
    for _ in range(2):
        pad = np.pad(bg, 1)
        near = pad[:-2, 1:-1] | pad[2:, 1:-1] | pad[1:-1, :-2] | pad[1:-1, 2:]
        bg = bg | (near & fringe)
    out = np.dstack([cell, np.where(bg, 0, 255).astype(np.uint8)])
    # drop specks: keep only the largest connected opaque component (+ components > 1.5% of it, e.g. a detached paw)
    keep = largest_components(out[..., 3] > 0)
    out[..., 3] = np.where(keep, 255, 0)
    return out


def largest_components(mask: np.ndarray, frac: float = 0.015) -> np.ndarray:
    h, w = mask.shape
    lab = np.zeros((h, w), int); sizes = {}; n = 0
    for y in range(h):
        for x in range(w):
            if mask[y, x] and not lab[y, x]:
                n += 1; lab[y, x] = n; q = deque([(y, x)]); s = 0
                while q:
                    cy, cx = q.popleft(); s += 1
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            ny, nx = cy + dy, cx + dx
                            if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not lab[ny, nx]:
                                lab[ny, nx] = n; q.append((ny, nx))
                sizes[n] = s
    if not sizes: return mask
    big = max(sizes.values())
    return np.isin(lab, [k for k, v in sizes.items() if v >= big * frac])


def align_frames(frames: dict, cw: int, ch: int, margin: int = 80, inset: int = INSET):
    """Per animation, put the "ground" and horizontal centre on shared coordinates (keeps jump height & run motion relative), then
    return the padded canvases and the single crop box that fits every frame of every animation."""
    # ---- alignment: per animation, put the "ground" and the horizontal centre on shared coordinates (keeps jump height & run motion relative)
    def bbox(a):
        ys, xs = np.nonzero(a[..., 3]); return xs.min(), ys.min(), xs.max(), ys.max()
    canvases: dict[str, list[np.ndarray]] = {}
    H, W = ch - 2 * inset + 2 * margin, cw - 2 * inset + 2 * margin
    for name, fl in frames.items():
        bb = [bbox(f) for f in fl]
        ground = int(np.percentile([b[3] for b in bb], 75)); cx = int(np.median([(b[0] + b[2]) / 2 for b in bb]))
        cl = []
        for f in fl:
            c = np.zeros((H, W, 4), np.uint8)
            fh, fw = f.shape[:2]
            y0 = (H - margin - 1) - ground; x0 = (W // 2) - cx
            ys, xs = max(0, y0), max(0, x0)
            ye, xe = min(H, y0 + fh), min(W, x0 + fw)
            c[ys:ye, xs:xe] = f[ys - y0: ye - y0, xs - x0: xe - x0]
            cl.append(c)
        canvases[name] = cl
    allb = [bbox(c) for cl in canvases.values() for c in cl]
    x0, y0 = max(0, min(b[0] for b in allb) - 2), max(0, min(b[1] for b in allb) - 2)
    x1, y1 = min(W, max(b[2] for b in allb) + 3), min(H, max(b[3] for b in allb) + 3)
    return canvases, (int(x0), int(y0), int(x1), int(y1))


# (name, source row, frame slice, fps, loop)
ANIMS = [
    ("idle", 0, slice(0, 8), 5, True), ("walk", 1, slice(0, 8), 9, True), ("run", 2, slice(0, 8), 13, True),
    ("sit", 3, slice(0, 4), 5, True), ("drowsy", 3, slice(4, 8), 3, True), ("sleep", 4, slice(2, 8), 3, True),
    ("jump", 5, slice(0, 8), 9, False), ("play", 6, slice(0, 8), 8, True), ("stretch", 7, slice(0, 8), 6, False),
]


def main() -> None:
    im = Image.open(SRC)
    cw, ch = validate(im)
    rgb = np.asarray(im.convert("RGB"))
    frames: dict[str, list[np.ndarray]] = {}
    margin = 80
    for name, row, sl, fps, loop in ANIMS:
        fl = []
        for col in range(COLS)[sl]:
            cell = rgb[row * ch + INSET: (row + 1) * ch - INSET, col * cw + INSET: (col + 1) * cw - INSET]
            fl.append(key_cell(cell))
        frames[name] = fl
    canvases, (x0, y0, x1, y1) = align_frames(frames, cw, ch)
    fw, fh = x1 - x0, y1 - y0
    print(f"unified frame {fw}x{fh}")
    (OUT / "sprites").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "dog.webp",):
        old.unlink(missing_ok=True)
    anims = {}
    for name, row, sl, fps, loop in ANIMS:
        cl = [c[y0:y1, x0:x1] for c in canvases[name]]
        sheet = Image.new("RGBA", (fw * len(cl), fh), (0, 0, 0, 0))
        for i, c in enumerate(cl):
            sheet.paste(Image.fromarray(c, "RGBA"), (i * fw, 0))
        sheet.save(OUT / "sprites" / f"{name}.png", optimize=True)
        anims[name] = {"file": f"sprites/{name}.png", "frames": len(cl), "columns": len(cl), "frame_width": fw, "frame_height": fh, "fps": fps, "loop": loop}
    # aliases that reuse existing sheets
    anims["attention"] = dict(anims["run"], fps=11); anims["happy"] = dict(anims["jump"]); anims["celebrate"] = dict(anims["jump"], fps=11, loop=True)
    anims["talk"] = dict(anims["idle"]); anims["focus"] = dict(anims["sit"]); anims["sad"] = dict(anims["drowsy"]); anims["bored"] = dict(anims["stretch"])
    anims["cleaning"] = dict(anims["play"])
    write_manifest(anims)
    # tray / app icon from the first idle frame
    f0 = Image.fromarray(canvases["sit"][0][y0:y1, x0:x1], "RGBA")
    s = max(f0.size); icon = Image.new("RGBA", (s, s), (0, 0, 0, 0)); icon.paste(f0, ((s - f0.width) // 2, (s - f0.height) // 2))
    icon = icon.resize((256, 256), Image.LANCZOS); icon.save(ROOT / "assets" / "moipet.png"); icon.save(ROOT / "assets" / "moipet.ico", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


def write_manifest(anims: dict) -> None:
    bm = {
        "USER_RETURNED": {"animation": "run", "movement": "approach", "sound": "bark", "say": ["Woof! Welcome back!"]},
        "DROWSY_CHECKIN": {"animation": "sit", "movement": "approach", "sound": "whine", "say": ["*soft woof* You looked sleepy. All good?"]},
        "DROWSY_REPEATED": {"animation": "drowsy", "movement": "approach", "sound": "whine", "say": ["You keep nodding off. Maybe a walk or a nap?"]},
        "DROWSY_PERSISTENT": {"animation": "jump", "movement": "approach", "sound": "bark", "say": ["WOOF! Wake up! Please take a break."]},
        "IDLE_ALERT": {"animation": "run", "movement": "approach", "sound": "bark", "say": ["Woof? You've been away a while. Everything okay?"]},
        "WAKE_UP": {"animation": "jump", "movement": "approach", "sound": "bark", "say": ["Woof woof! Time to wake up!"]},
        "WATER_REMINDER": {"animation": "play", "sound": "bark", "say": ["Woof! Water time!"]},
        "CHECK_IN": {"animation": "walk", "sound": "bark", "say": ["Just checking in!"]},
        "FOCUS_COMPLETE": {"animation": "jump", "sound": "happy", "say": ["You did it! Great focus session!"]},
        "FOCUS_BREAK": {"animation": "stretch", "sound": "happy", "say": ["Break time! Stretch those legs."]},
        "SUMMONED": {"animation": "run", "movement": "approach", "sound": "bark", "say": ["I'm here!"]},
        "STARTUP": {"animation": "jump", "sound": "bark", "say": ["Good morning! I'm ready!"]},
        "PETTED": {"animation": "jump", "sound": "happy"},
        "PLAY": {"animation": "play", "sound": "happy"},
        "BORED": {"animation": "stretch", "say": ["*stretches and yawns*"]},
        "CLEANING_START": {"animation": "play", "say": ["Time to sweep the dust away!"]},
    }
    state_map = {"idle": "idle", "walking": "walk", "playing": "play", "happy": "jump", "sad": "sad", "sleeping": "sleep", "focus": "sit", "bored": "stretch",
                 "attention": "run", "drowsy": "drowsy", "cleaning": "play", "celebrating": "celebrate", "talking": "idle"}
    m = {"id": "default-dog", "name": "Biscuit (Dog)", "description": "Your fluffy pixel-art dog: idle/blink, walk, run, sit, sleep, jump, play with paws and stretch.",
         "character_type": "dog", "version": "3.0.0", "author": "MoiPet owner", "license": "User-supplied artwork",
         "rendering": {"type": "sprite", "default_size": 220, "animation_speed": 1.0, "facing": "right", "pixel_art": True},
         "animations": anims, "state_map": state_map, "expressions": {"happy": {"animation": "happy"}, "sleepy": {"animation": "drowsy"}, "sad": {"animation": "sad"}},
         "sounds": {}, "behaviour_map": bm,
         "personality": {"system_prompt": "You are Biscuit, a friendly, loyal, slightly playful fluffy dog who lives on the user's desktop. You help the user remember to drink water, stretch and take breaks, but you are never annoying. Reply in one or two short sentences, speak like a small companion, and never claim to be an AI assistant. Occasionally add a dog action in asterisks.",
                         "traits": ["loyal", "playful", "encouraging"], "dialogue_style": "Warm and concise; occasional 'woof'.", "voice": {"rate": 1.05, "pitch": 1.0, "label": "bright"}}}
    (OUT / "character.json").write_text(json.dumps(m, indent=2), "utf-8")


if __name__ == "__main__":
    main()
