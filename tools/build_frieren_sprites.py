"""Cleans and slices the user's Frieren pixel-art sheet into the `frieren` sprite pack.

Source: assets/source/frieren_sheet.png (1536x1024, 8 columns x 8 rows of 192x128 cells, one animation per row, 8 frames each)
  row0 idle/blink  row1 walk  row2 run  row3 sit (reading, blinks)  row4 sleep  row5 jump  row6 play (kneeling with staff)  row7 stretch

Unlike the dog sheet this one has no grid lines: the background is a flat near-white with a faint dotted texture. Validation therefore
checks the background statistics and that every cell holds a figure instead. Keying, halo trim, alignment and unified frame size reuse
the helpers from build_dog_sprites.py (flood fill from the cell border through light, low-saturation pixels; the dark outline stops it).

Run: python tools/build_frieren_sprites.py
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_dog_sprites import align_frames, key_cell  # noqa: E402

INSET = 0   # no grid lines to trim; some figures (boots, staff tips) end exactly at the cell edge

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "source" / "frieren_sheet.png"
OUT = ROOT / "character_packs" / "frieren"
COLS, ROWS = 8, 8

# (name, source row, frame slice, fps, loop)
ANIMS = [
    ("idle", 0, slice(0, 8), 5, True), ("walk", 1, slice(0, 8), 9, True), ("run", 2, slice(0, 8), 12, True),
    ("sit", 3, slice(0, 8), 4, True), ("drowsy", 3, slice(2, 6), 2, True), ("sleep", 4, slice(0, 8), 3, True),
    ("jump", 5, slice(0, 8), 9, False), ("play", 6, slice(0, 8), 7, True), ("stretch", 7, slice(0, 8), 6, False),
]


def validate(im: Image.Image) -> tuple[int, int]:
    w, h = im.size
    assert w % COLS == 0 and h % ROWS == 0, f"sheet {w}x{h} does not divide into {COLS}x{ROWS}"
    cw, ch = w // COLS, h // ROWS
    a = np.asarray(im.convert("RGB")).astype(int)
    mx, mn = a.max(-1), a.min(-1)
    bg_like = (mn >= 168) & (mx - mn <= 24)
    # 1. the background must be opaque near-white (no real alpha) and cover most of the sheet
    print(f"sheet {w}x{h} mode={im.mode}, cell {cw}x{ch}; background-like pixels: {bg_like.mean():.1%}")
    assert bg_like.mean() > 0.55, "sheet background is not the expected flat near-white"
    # 2. no figure may straddle a cell border (ink on both sides of the same border pixel), otherwise slicing would cut it in two
    ink = mx < 100
    straddle = []
    for k in range(1, COLS): straddle.append(("col", k, int((ink[:, k * cw - 1] & ink[:, k * cw]).sum())))
    for k in range(1, ROWS): straddle.append(("row", k, int((ink[k * ch - 1, :] & ink[k * ch, :]).sum())))
    bad = [t for t in straddle if t[2] > 0]
    print(f"borders crossed by artwork: {bad or 'none'}")
    assert not bad, f"figures straddle cell borders: {bad}"
    # 3. every cell must hold a figure, and the cell *edges* must be mostly clean background (art may touch an edge, not fill it)
    for r in range(ROWS):
        for c in range(COLS):
            cell_ink = ink[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw]
            assert cell_ink.sum() > 150, f"cell r{r} c{c} looks empty"
            cell_bg = bg_like[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw]
            edge = np.concatenate([cell_bg[0], cell_bg[-1], cell_bg[:, 0], cell_bg[:, -1]])
            assert edge.mean() > 0.8, f"cell r{r} c{c}: edge is only {edge.mean():.0%} background"
    return cw, ch


def main() -> None:
    im = Image.open(SRC)
    cw, ch = validate(im)
    rgb = np.asarray(im.convert("RGB"))
    frames: dict[str, list[np.ndarray]] = {}
    for name, row, sl, fps, loop in ANIMS:
        frames[name] = [key_cell(rgb[row * ch + INSET: (row + 1) * ch - INSET, col * cw + INSET: (col + 1) * cw - INSET]) for col in range(COLS)[sl]]
    canvases, (x0, y0, x1, y1) = align_frames(frames, cw, ch, inset=INSET)
    fw, fh = x1 - x0, y1 - y0
    print(f"unified frame {fw}x{fh}")
    (OUT / "sprites").mkdir(parents=True, exist_ok=True)
    anims = {}
    for name, row, sl, fps, loop in ANIMS:
        cl = [c[y0:y1, x0:x1] for c in canvases[name]]
        sheet = Image.new("RGBA", (fw * len(cl), fh), (0, 0, 0, 0))
        for i, c in enumerate(cl): sheet.paste(Image.fromarray(c, "RGBA"), (i * fw, 0))
        sheet.save(OUT / "sprites" / f"{name}.png", optimize=True)
        anims[name] = {"file": f"sprites/{name}.png", "frames": len(cl), "columns": len(cl), "frame_width": fw, "frame_height": fh, "fps": fps, "loop": loop}
    anims["attention"] = dict(anims["run"], fps=10); anims["happy"] = dict(anims["jump"]); anims["celebrate"] = dict(anims["jump"], fps=11, loop=True)
    anims["talk"] = dict(anims["idle"]); anims["focus"] = dict(anims["sit"]); anims["sad"] = dict(anims["drowsy"]); anims["bored"] = dict(anims["stretch"])
    anims["cleaning"] = dict(anims["play"])
    write_manifest(anims)


def write_manifest(anims: dict) -> None:
    bm = {
        "USER_RETURNED": {"animation": "jump", "movement": "calm", "say": ["Oh. You're back."]},
        "DROWSY_CHECKIN": {"animation": "sit", "movement": "calm", "say": ["You look tired. Rest is part of any long journey."]},
        "DROWSY_REPEATED": {"animation": "drowsy", "movement": "calm", "say": ["You keep nodding off. A short nap would be sensible."]},
        "DROWSY_PERSISTENT": {"animation": "jump", "movement": "approach", "say": ["Wake up. Please take a proper break."]},
        "IDLE_ALERT": {"animation": "walk", "movement": "calm", "say": ["You've been away a while. Everything alright?"]},
        "WAKE_UP": {"animation": "stretch", "movement": "calm", "say": ["Morning. Time to get up."]},
        "WATER_REMINDER": {"animation": "play", "say": ["Drink some water. It's not much to ask."]},
        "CHECK_IN": {"animation": "walk", "say": ["Just checking in."]},
        "FOCUS_COMPLETE": {"animation": "jump", "say": ["Done. That was a decent session."]},
        "FOCUS_BREAK": {"animation": "stretch", "say": ["Break time. Stretch a little."]},
        "SUMMONED": {"animation": "run", "movement": "approach", "say": ["I'm here."]},
        "STARTUP": {"animation": "stretch", "say": ["Hm. Let's get started."]},
        "PETTED": {"animation": "jump"},
        "PLAY": {"animation": "play"},
        "BORED": {"animation": "stretch", "say": ["*stretches quietly*"]},
        "CLEANING_START": {"animation": "play", "say": ["I'll tidy up the dust."]},
    }
    state_map = {"idle": "idle", "walking": "walk", "playing": "play", "happy": "jump", "sad": "sad", "sleeping": "sleep", "focus": "sit", "bored": "stretch",
                 "attention": "run", "drowsy": "drowsy", "cleaning": "play", "celebrating": "celebrate", "talking": "idle"}
    m = {"id": "frieren", "name": "Frieren", "description": "Chibi pixel-art elf mage: idle/blink, walk, run, reading, sleep, jump, play and stretch. User-supplied fan art.",
         "character_type": "elf mage", "version": "1.0.0", "author": "MoiPet owner", "license": "User-supplied artwork (not redistributed)",
         "rendering": {"type": "sprite", "default_size": 220, "animation_speed": 1.0, "facing": "right", "pixel_art": True},
         "animations": anims, "state_map": state_map, "expressions": {"happy": {"animation": "happy"}, "sleepy": {"animation": "drowsy"}, "sad": {"animation": "sad"}},
         "sounds": {}, "behaviour_map": bm,
         "personality": {"system_prompt": "You are Frieren, a calm, dry-witted elf mage who lives on the user's desktop. You are a little absent-minded about time but caring in your own understated way. Remind the user to drink water, rest and take breaks. Reply in one or two short sentences, never claim to be an AI assistant.",
                         "traits": ["calm", "dry humour", "unhurried"], "dialogue_style": "Short, understated, gently deadpan.", "voice": {"rate": 0.95, "pitch": 1.1, "label": "soft"}}}
    (OUT / "character.json").write_text(json.dumps(m, indent=2), "utf-8")


if __name__ == "__main__":
    main()
