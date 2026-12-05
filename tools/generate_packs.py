"""Generates the original, license-free art for the built-in character packs.

 - default_cat : procedural sprite sheets (Pillow)
 - default_cube3d : procedural .glb (hand-written glTF 2.0 writer, node animations)
 - default_dog : re-uses the project's existing assets/pet.png (cropped/downscaled), animated with allow-listed effects

Run:  python tools/generate_packs.py
"""
from __future__ import annotations
import json, math, struct
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "character_packs"
S = 4          # supersample
F = 256        # final frame size


# ----------------------------------------------------------------------------- cat
FUR, FUR2, BELLY, PINK, DARK = (236, 160, 90), (214, 132, 66), (250, 226, 196), (255, 150, 170), (50, 36, 40)


def sparkle(d, x, y, r, col=(255, 224, 90)):
    d.polygon([(x, y - r), (x + r * .28, y - r * .28), (x + r, y), (x + r * .28, y + r * .28), (x, y + r), (x - r * .28, y + r * .28), (x - r, y), (x - r * .28, y - r * .28)], fill=col)


def draw_cat(*, bob=0, tail=0, legs=0, eyes="open", mouth="smile", ears=0, head_dy=0, head_tilt=0, wipe=None, extras=(), curled=False, text=None) -> Image.Image:
    W = F * S
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = S / 4  # design coords are 1024-based
    def P(x, y): return (x * k, y * k)
    def ell(cx, cy, rx, ry, fill, outline=None, w=0):
        d.ellipse([ (cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k], fill=fill, outline=outline, width=int(w * k))
    by = bob
    ground_y = 850
    # shadow
    ell(512, ground_y + 30, 230, 30, (0, 0, 0, 50))
    # tail (polyline of circles)
    pts = []
    for i in range(14):
        a = math.radians(-20 + tail + i * 9)
        pts.append((690 + i * 14 * math.cos(math.radians(tail * 0.6)) + 30 * math.sin(a * 1.2), 720 - i * 24 + by))
    for (x, y) in pts: ell(x, y, 26, 26, FUR2)
    # body
    if curled:
        ell(512, 700 + by, 260, 150, FUR); ell(512, 740 + by, 190, 90, BELLY)
    else:
        ell(512, 690 + by, 200, 170, FUR); ell(512, 740 + by, 130, 120, BELLY)
        # back legs / paws
        for i, dx in enumerate((-110, 110)):
            ell(512 + dx, ground_y - 25 - max(0, math.sin(legs + i * math.pi)) * 40 * (legs != 0), 62, 48, FUR2)
        for i, dx in enumerate((-70, 70)):
            lift = max(0, math.sin(legs + (i + 1) * math.pi)) * 45 if legs else 0
            if wipe is not None and dx > 0:
                continue
            ell(512 + dx, ground_y - 20 - lift, 54, 44, FUR)
    # head
    hx, hy = 512 + head_tilt * 3, 420 + by + head_dy
    # ears
    for sgn in (-1, 1):
        ex = hx + sgn * 105
        up = 190 + ears
        tri = [P(ex - sgn * 20 - 70, hy - 60), P(ex + sgn * 10, hy - up), P(ex + 75, hy - 50)] if sgn > 0 else [P(ex - 75, hy - 50), P(ex - 10, hy - up), P(ex + 70, hy - 60)]
        d.polygon(tri, fill=FUR)
        inner = [P(ex + sgn * -10 + (-45 if sgn < 0 else 20), hy - 70), P(ex, hy - up + 55), P(ex + (45 if sgn > 0 else -20), hy - 70)]
        d.polygon(inner, fill=PINK)
    ell(hx, hy, 175, 150, FUR)
    ell(hx, hy + 50, 110, 80, BELLY)
    # stripes
    for dx in (-40, 0, 40): d.line([P(hx + dx, hy - 150), P(hx + dx * .7, hy - 100)], fill=FUR2, width=int(14 * k))
    # eyes
    for sgn in (-1, 1):
        ex, ey = hx + sgn * 70, hy - 10
        if eyes == "open":
            ell(ex, ey, 26, 36, DARK); ell(ex - 8, ey - 12, 9, 11, (255, 255, 255))
        elif eyes == "half":
            ell(ex, ey + 10, 26, 16, DARK); d.rectangle([(ex - 30) * k, (ey - 12) * k, (ex + 30) * k, (ey + 3) * k], fill=FUR)
        elif eyes == "closed":
            d.arc([(ex - 30) * k, (ey - 20) * k, (ex + 30) * k, (ey + 20) * k], 20, 160, fill=DARK, width=int(9 * k))
        elif eyes == "happy":
            d.arc([(ex - 30) * k, (ey - 5) * k, (ex + 30) * k, (ey + 45) * k], 200, 340, fill=DARK, width=int(9 * k))
        elif eyes == "sad":
            ell(ex, ey + 6, 26, 34, DARK); ell(ex - 8, ey - 6, 9, 11, (255, 255, 255))
            d.line([P(ex - sgn * 40, ey - 40 - 12), P(ex + sgn * 30, ey - 40 + 12)], fill=DARK, width=int(9 * k))
    # nose + mouth
    d.polygon([P(hx - 18, hy + 38), P(hx + 18, hy + 38), P(hx, hy + 58)], fill=PINK)
    if mouth == "open":
        ell(hx, hy + 90, 30, 28, (150, 50, 70))
    elif mouth == "smile":
        d.arc([(hx - 40) * k, (hy + 50) * k, hx * k, (hy + 90) * k], 10, 170, fill=DARK, width=int(6 * k))
        d.arc([hx * k, (hy + 50) * k, (hx + 40) * k, (hy + 90) * k], 10, 170, fill=DARK, width=int(6 * k))
    elif mouth == "sad":
        d.arc([(hx - 40) * k, (hy + 75) * k, hx * k, (hy + 105) * k], 190, 350, fill=DARK, width=int(6 * k))
        d.arc([hx * k, (hy + 75) * k, (hx + 40) * k, (hy + 105) * k], 190, 350, fill=DARK, width=int(6 * k))
    # whiskers
    for sgn in (-1, 1):
        for dy in (-8, 14):
            d.line([P(hx + sgn * 90, hy + 55 + dy), P(hx + sgn * 190, hy + 40 + dy * 2)], fill=(90, 70, 60), width=int(4 * k))
    # cleaning paw + cloth
    if wipe is not None:
        px, py = 700 + wipe * 70, 560
        ell(px, py, 52, 46, FUR)
        d.rounded_rectangle([(px - 10) * k, (py - 95) * k, (px + 100) * k, (py + 10) * k], radius=int(18 * k), fill=(110, 170, 235), outline=(70, 120, 200), width=int(5 * k))
        d.line([P(560, 600), P(px - 20, py + 5)], fill=FUR, width=int(60 * k))
    for kind, x, y, r in extras:
        if kind == "sparkle": sparkle(d, x, y, r)
        elif kind == "heart": ell(x - r * .5, y, r * .55, r * .55, (255, 90, 120)); ell(x + r * .5, y, r * .55, r * .55, (255, 90, 120)); d.polygon([P(x - r, y + r * .2), P(x + r, y + r * .2), P(x, y + r * 1.2)], fill=(255, 90, 120))
        elif kind == "tear": ell(x, y, 12, 18, (120, 190, 255))
    if text:
        try:
            font = ImageFont.truetype("arialbd.ttf", int(90 * k))
        except OSError:
            font = ImageFont.load_default(int(90 * k))
        d.text(P(text[1], text[2]), text[0], font=font, fill=(90, 100, 180))
    return im.resize((F, F), Image.LANCZOS)


def sheet(frames: list[Image.Image], path: Path) -> None:
    out = Image.new("RGBA", (F * len(frames), F), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        out.paste(f, (i * F, 0))
    out.save(path, optimize=True)


def make_cat() -> None:
    d = PACKS / "default_cat"; (d / "sprites").mkdir(parents=True, exist_ok=True)
    tau = 2 * math.pi
    A: dict[str, tuple[list[Image.Image], float, bool]] = {}
    A["idle"] = ([draw_cat(bob=math.sin(tau * i / 8) * 6, tail=math.sin(tau * i / 8) * 25, eyes="closed" if i == 5 else "open") for i in range(8)], 6, True)
    A["walk"] = ([draw_cat(bob=abs(math.sin(tau * i / 8)) * -14, tail=math.sin(tau * i / 8) * 30, legs=tau * i / 8) for i in range(8)], 10, True)
    A["sleep"] = ([draw_cat(bob=math.sin(tau * i / 6) * 5, eyes="closed", mouth="none", curled=True, head_dy=60, ears=-40, text=("z" if i % 3 else "Zz", 740 + i * 5, 220 - i * 10)) for i in range(6)], 3, True)
    A["happy"] = ([draw_cat(bob=-abs(math.sin(tau * i / 6)) * 30, eyes="happy", tail=math.sin(tau * i / 6) * 40, extras=[("heart", 260 + i * 6, 220 - i * 8, 34)]) for i in range(6)], 8, True)
    A["sad"] = ([draw_cat(bob=math.sin(tau * i / 4) * 3, eyes="sad", mouth="sad", ears=-80, head_dy=30, extras=[("tear", 440, 480 + i * 35, 1)] if i % 2 else []) for i in range(4)], 4, True)
    A["cleaning"] = ([draw_cat(bob=math.sin(tau * i / 8) * 4, eyes="open", wipe=math.sin(tau * i / 8), extras=[("sparkle", 800 + math.sin(tau * i / 8) * 80, 500, 26 if i % 2 else 18)]) for i in range(8)], 10, True)
    A["attention"] = ([draw_cat(bob=-abs(math.sin(tau * i / 4)) * 16, ears=60, tail=math.sin(tau * i / 4) * 20, mouth="open" if i % 2 else "smile", text=("!", 770, 170)) for i in range(4)], 6, True)
    A["drowsy"] = ([draw_cat(bob=math.sin(tau * i / 6) * 8, eyes="half" if i % 3 else "closed", head_dy=25 + math.sin(tau * i / 6) * 15, head_tilt=math.sin(tau * i / 6) * 8, ears=-30, mouth="none", text=("z", 740, 210)) for i in range(6)], 3, True)
    A["talk"] = ([draw_cat(bob=math.sin(tau * i / 6) * 4, mouth="open" if i % 2 else "smile", tail=math.sin(tau * i / 6) * 20) for i in range(6)], 8, True)
    A["celebrate"] = ([draw_cat(bob=-abs(math.sin(tau * i / 8)) * 40, eyes="happy", mouth="open", ears=40, tail=math.sin(tau * i / 8) * 40, extras=[("sparkle", 260, 230 + (i % 3) * 20, 30), ("sparkle", 780, 250 - (i % 4) * 15, 26)]) for i in range(8)], 10, True)
    anims = {}
    for name, (frames, fps, loop) in A.items():
        sheet(frames, d / "sprites" / f"{name}.png")
        anims[name] = {"file": f"sprites/{name}.png", "frames": len(frames), "columns": len(frames), "frame_width": F, "frame_height": F, "fps": fps, "loop": loop}
    anims["focus"] = dict(anims["idle"]); anims["play"] = dict(anims["happy"]); anims["bored"] = dict(anims["sad"])
    sheet([draw_cat(eyes="open")], d / "sprites" / "preview.png")
    cat_lines = {
        "USER_RETURNED": {"animation": "celebrate", "movement": "stretch", "sound": "meow", "say": ["*stretches* Mrrp. Oh, you're back."]},
        "DROWSY_CHECKIN": {"animation": "attention", "movement": "nudge", "sound": "meow", "say": ["*nudges you* Your eyes were closing. Okay?"]},
        "DROWSY_REPEATED": {"animation": "drowsy", "movement": "nudge", "sound": "meow", "say": ["Mrow. You look sleepy. Stretch or rest?"]},
        "DROWSY_PERSISTENT": {"animation": "attention", "movement": "approach", "sound": "meow", "say": ["MEOW! Wake up, please."]},
        "IDLE_ALERT": {"animation": "attention", "movement": "approach", "sound": "meow", "say": ["Mew? It's been quiet for a while."]},
        "WAKE_UP": {"animation": "attention", "movement": "approach", "sound": "meow", "say": ["Mrow! Time to get up."]},
        "WATER_REMINDER": {"animation": "attention", "sound": "meow", "say": ["Meow. Water time."]},
        "CHECK_IN": {"animation": "attention", "sound": "meow", "say": ["Just checking in. Mrp."]},
        "FOCUS_COMPLETE": {"animation": "celebrate", "sound": "meow", "say": ["Purrfect. Session complete."]},
        "FOCUS_BREAK": {"animation": "happy", "sound": "meow", "say": ["Break time. Stretch like a cat."]},
        "SUMMONED": {"animation": "happy", "movement": "approach", "sound": "meow", "say": ["Mew! Here I am."]},
        "STARTUP": {"animation": "happy", "sound": "meow", "say": ["Mrrp. Good to see you."]},
        "CLEANING_START": {"animation": "cleaning", "say": ["I'll wipe the dust off. Don't mind me."]},
    }
    m = {"id": "default-cat", "name": "Mochi (Cat)", "description": "Calm, slightly aloof cat. Original procedurally drawn art.", "character_type": "cat",
         "version": "1.0.0", "author": "MoiPet", "license": "MIT",
         "rendering": {"type": "sprite", "default_size": 180, "animation_speed": 1.0, "facing": "right"},
         "animations": anims, "expressions": {"happy": {"animation": "happy"}, "sleepy": {"animation": "drowsy"}, "sad": {"animation": "sad"}},
         "sounds": {}, "behaviour_map": cat_lines,
         "personality": {"system_prompt": "You are Mochi, a calm, slightly aloof but affectionate cat living on the user's desktop. Reply in one or two short sentences. Occasionally add a small cat action in asterisks, such as *stretches*. Never claim to be an AI assistant.",
                         "traits": ["calm", "dry humour", "affectionate"], "dialogue_style": "Short, understated, occasional 'mrrp'.", "voice": {"rate": 0.95, "pitch": 1.2, "label": "soft"}}}
    (d / "character.json").write_text(json.dumps(m, indent=2), "utf-8")


# ----------------------------------------------------------------------------- dog (existing artwork)
def make_dog() -> None:
    d = PACKS / "default_dog"; d.mkdir(parents=True, exist_ok=True)
    src = ROOT / "assets" / "pet.png"
    im = Image.open(src).convert("RGBA")
    im = im.crop(im.getbbox())
    im.thumbnail((420, 560), Image.LANCZOS)   # ~2x the largest default display size
    im.save(d / "dog.webp", quality=90)
    fx = lambda e, loop=True: {"effect": e, "loop": loop}
    anims = {"idle": fx("breathe"), "walk": fx("bob"), "sleep": fx("sleep"), "happy": fx("bounce"), "sad": fx("droop"), "cleaning": fx("sway"),
             "attention": fx("shake"), "drowsy": fx("droop"), "talk": fx("pulse"), "celebrate": fx("spin", False), "focus": fx("breathe"), "play": fx("bounce"), "bored": fx("sway")}
    bm = {
        "USER_RETURNED": {"animation": "happy", "movement": "approach", "sound": "bark", "say": ["Woof! Welcome back!"]},
        "DROWSY_CHECKIN": {"animation": "attention", "movement": "approach", "sound": "whine", "say": ["*soft woof* You looked sleepy. All good?"]},
        "DROWSY_REPEATED": {"animation": "drowsy", "movement": "approach", "sound": "whine", "say": ["You keep nodding off. Maybe a walk or a nap?"]},
        "DROWSY_PERSISTENT": {"animation": "attention", "movement": "approach", "sound": "bark", "say": ["WOOF! Wake up! Please take a break."]},
        "IDLE_ALERT": {"animation": "attention", "movement": "approach", "sound": "bark", "say": ["Woof? You've been away a while. Everything okay?"]},
        "WAKE_UP": {"animation": "attention", "movement": "approach", "sound": "bark", "say": ["Woof woof! Time to wake up!"]},
        "WATER_REMINDER": {"animation": "attention", "sound": "bark", "say": ["Woof! Water time!"]},
        "CHECK_IN": {"animation": "attention", "sound": "bark", "say": ["Just checking in!"]},
        "FOCUS_COMPLETE": {"animation": "celebrate", "sound": "happy", "say": ["You did it! Great focus session!"]},
        "FOCUS_BREAK": {"animation": "happy", "sound": "happy", "say": ["Break time! Stretch those legs."]},
        "SUMMONED": {"animation": "happy", "movement": "approach", "sound": "bark", "say": ["I'm here!"]},
        "STARTUP": {"animation": "happy", "sound": "bark", "say": ["Good morning! I'm ready!"]},
        "CLEANING_START": {"animation": "cleaning", "say": ["Time to sweep the dust away!"]},
    }
    m = {"id": "default-dog", "name": "Biscuit (Dog)", "description": "Your original MoiPet dog, migrated from the Electron version. Animated with allow-listed motion effects (single artwork).",
         "character_type": "dog", "version": "2.0.0", "author": "MoiPet owner", "license": "User-supplied artwork",
         "rendering": {"type": "image", "image": "dog.webp", "default_size": 180, "animation_speed": 1.0, "facing": "right"},
         "animations": anims, "expressions": {"happy": {"animation": "happy"}, "sleepy": {"animation": "drowsy"}, "sad": {"animation": "sad"}},
         "sounds": {}, "behaviour_map": bm,
         "personality": {"system_prompt": "You are Biscuit, a friendly, loyal, slightly playful dog who lives on the user's desktop. You help the user remember to drink water, stretch and take breaks, but you are never annoying. Reply in one or two short sentences, speak like a small companion, and never claim to be an AI assistant. Occasionally add a dog action in asterisks.",
                         "traits": ["loyal", "playful", "encouraging"], "dialogue_style": "Warm and concise; occasional 'woof'.", "voice": {"rate": 1.05, "pitch": 1.0, "label": "bright"}}}
    (d / "character.json").write_text(json.dumps(m, indent=2), "utf-8")


# ----------------------------------------------------------------------------- 3D demo (.glb)
def quat(axis, ang):
    s = math.sin(ang / 2); ax = axis
    return [ax[0] * s, ax[1] * s, ax[2] * s, math.cos(ang / 2)]


class Glb:
    def __init__(self):
        self.bin = bytearray(); self.views = []; self.accs = []; self.meshes = []; self.mats = []; self.nodes = []; self.anims = []

    def _view(self, data: bytes, target=None):
        while len(self.bin) % 4: self.bin += b"\0"
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target: v["target"] = target
        self.bin += data; self.views.append(v); return len(self.views) - 1

    def _acc(self, view, ctype, count, typ, mn=None, mx=None):
        a = {"bufferView": view, "componentType": ctype, "count": count, "type": typ}
        if mn is not None: a["min"], a["max"] = mn, mx
        self.accs.append(a); return len(self.accs) - 1

    def box(self, w, h, d, color):
        hx, hy, hz = w / 2, h / 2, d / 2
        faces = [((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]), ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
                 ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]), ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
                 ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]), ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)])]
        pos, nor, idx = [], [], []
        for n, vs in faces:
            b = len(pos)
            pos += vs; nor += [n] * 4; idx += [b, b + 1, b + 2, b, b + 2, b + 3]
        pb = struct.pack(f"<{len(pos)*3}f", *[c for p in pos for c in p]); nb = struct.pack(f"<{len(nor)*3}f", *[c for p in nor for c in p]); ib = struct.pack(f"<{len(idx)}H", *idx)
        pa = self._acc(self._view(pb, 34962), 5126, len(pos), "VEC3", [-hx, -hy, -hz], [hx, hy, hz]); na = self._acc(self._view(nb, 34962), 5126, len(nor), "VEC3")
        ia = self._acc(self._view(ib, 34963), 5123, len(idx), "SCALAR")
        self.mats.append({"pbrMetallicRoughness": {"baseColorFactor": [*color, 1], "metallicFactor": 0.0, "roughnessFactor": 0.8}})
        self.meshes.append({"primitives": [{"attributes": {"POSITION": pa, "NORMAL": na}, "indices": ia, "material": len(self.mats) - 1}]})
        return len(self.meshes) - 1

    def node(self, name, mesh=None, t=(0, 0, 0), children=()):
        n = {"name": name, "translation": list(t)}
        if mesh is not None: n["mesh"] = mesh
        if children: n["children"] = list(children)
        self.nodes.append(n); return len(self.nodes) - 1

    def clip(self, name, tracks):
        samplers, channels = [], []
        for node, path, times, values in tracks:
            tb = struct.pack(f"<{len(times)}f", *times); vb = struct.pack(f"<{len(values)*len(values[0])}f", *[c for v in values for c in v])
            ta = self._acc(self._view(tb), 5126, len(times), "SCALAR", [min(times)], [max(times)])
            va = self._acc(self._view(vb), 5126, len(values), "VEC4" if path == "rotation" else "VEC3")
            samplers.append({"input": ta, "output": va, "interpolation": "LINEAR"}); channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
        self.anims.append({"name": name, "samplers": samplers, "channels": channels})

    def save(self, path: Path, scene_nodes):
        doc = {"asset": {"version": "2.0", "generator": "MoiPet generate_packs"}, "scene": 0, "scenes": [{"nodes": scene_nodes}], "nodes": self.nodes, "meshes": self.meshes,
               "materials": self.mats, "accessors": self.accs, "bufferViews": self.views, "buffers": [{"byteLength": len(self.bin)}], "animations": self.anims}
        j = json.dumps(doc, separators=(",", ":")).encode()
        while len(j) % 4: j += b" "
        b = bytes(self.bin)
        while len(b) % 4: b += b"\0"
        out = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(j) + 8 + len(b)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(b), b"BIN\0") + b
        path.write_bytes(out)


def make_cube() -> None:
    d = PACKS / "default_cube3d"; d.mkdir(parents=True, exist_ok=True)
    g = Glb()
    body, head, ear, tail, leg, eye, nose = g.box(.9, .6, .6, (.18, .42, .95)), g.box(.62, .55, .55, (.25, .5, 1.0)), g.box(.16, .26, .12, (.1, .28, .8)), g.box(.14, .14, .5, (.1, .28, .8)), g.box(.18, .3, .18, (.1, .28, .8)), g.box(.08, .1, .04, (.1, .1, .15)), g.box(.1, .07, .05, (1, .35, .5))
    eL, eR = g.node("EyeL", eye, (-.14, .06, .28)), g.node("EyeR", eye, (.14, .06, .28))
    nz = g.node("Nose", nose, (0, -.07, .29)); eaL, eaR = g.node("EarL", ear, (-.2, .38, 0)), g.node("EarR", ear, (.2, .38, 0))
    hd = g.node("Head", head, (0, .55, .35), [eL, eR, nz, eaL, eaR]); tl = g.node("Tail", tail, (0, .1, -.55))
    legs = [g.node(n, leg, p) for n, p in (("LegFL", (-.28, -.45, .2)), ("LegFR", (.28, -.45, .2)), ("LegBL", (-.28, -.45, -.2)), ("LegBR", (.28, -.45, -.2)))]
    root = g.node("Body", body, (0, .5, 0), [hd, tl, *legs])
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    ID = [0, 0, 0, 1]
    T = [0, .5, 1.0]
    g.clip("Idle", [(root, "translation", [0, .75, 1.5], [(0, .5, 0), (0, .53, 0), (0, .5, 0)]), (tl, "rotation", T, [quat(Y, -.4), quat(Y, .4), quat(Y, -.4)])])
    g.clip("Walk", [(root, "translation", [0, .25, .5, .75, 1.0], [(0, .5, 0), (0, .56, 0), (0, .5, 0), (0, .56, 0), (0, .5, 0)])] +
           [(legs[i], "rotation", [0, .5, 1.0], [quat(X, a), quat(X, -a), quat(X, a)]) for i, a in zip(range(4), (.7, -.7, -.7, .7))] + [(tl, "rotation", T, [quat(Y, -.5), quat(Y, .5), quat(Y, -.5)])])
    g.clip("Sleep", [(hd, "rotation", [0, 1.5, 3.0], [quat(X, .5), quat(X, .56), quat(X, .5)]), (root, "translation", [0, 1.5, 3.0], [(0, .38, 0), (0, .36, 0), (0, .38, 0)]), (eL, "scale", [0, 3.0], [(1, .1, 1), (1, .1, 1)]), (eR, "scale", [0, 3.0], [(1, .1, 1), (1, .1, 1)])])
    g.clip("Happy", [(root, "translation", [0, .25, .5, .75, 1.0], [(0, .5, 0), (0, .95, 0), (0, .5, 0), (0, .95, 0), (0, .5, 0)]), (tl, "rotation", [0, .25, .5, .75, 1.0], [quat(Y, -.9), quat(Y, .9), quat(Y, -.9), quat(Y, .9), quat(Y, -.9)])])
    g.clip("Sad", [(hd, "rotation", [0, 2.0, 4.0], [quat(X, .35), quat(X, .4), quat(X, .35)]), (eaL, "rotation", [0, 4.0], [quat(Z, .9), quat(Z, .9)]), (eaR, "rotation", [0, 4.0], [quat(Z, -.9), quat(Z, -.9)])])
    g.clip("Attention", [(root, "translation", [0, .2, .4], [(0, .5, 0), (0, .8, 0), (0, .5, 0)]), (hd, "rotation", [0, .2, .4], [quat(Y, -.4), quat(Y, .4), quat(Y, -.4)])])
    g.clip("Drowsy", [(hd, "rotation", [0, 1.2, 2.4], [quat(X, .1), quat(X, .55), quat(X, .1)]), (eL, "scale", [0, 1.2, 2.4], [(1, 1, 1), (1, .2, 1), (1, 1, 1)]), (eR, "scale", [0, 1.2, 2.4], [(1, 1, 1), (1, .2, 1), (1, 1, 1)])])
    g.clip("Talk", [(hd, "rotation", [0, .15, .3, .45], [quat(X, 0), quat(X, -.12), quat(X, 0), quat(X, .08)]), (tl, "rotation", T, [quat(Y, -.3), quat(Y, .3), quat(Y, -.3)])])
    g.clip("Celebrate", [(root, "rotation", [0, .5, 1.0], [quat(Y, 0), quat(Y, math.pi), quat(Y, 2 * math.pi - 0.0001)]), (root, "translation", [0, .25, .5, .75, 1.0], [(0, .5, 0), (0, 1.0, 0), (0, .5, 0), (0, 1.0, 0), (0, .5, 0)])])
    g.clip("Clean", [(hd, "rotation", [0, .3, .6], [quat(Z, -.25), quat(Z, .25), quat(Z, -.25)]), (legs[1], "rotation", [0, .3, .6], [quat(X, -1.1), quat(X, -.5), quat(X, -1.1)]), (root, "translation", [0, .3, .6], [(0, .5, 0), (0, .52, 0), (0, .5, 0)])])
    g.save(d / "cube_pup.glb", [root])
    names = {"idle": "Idle", "walk": "Walk", "sleep": "Sleep", "happy": "Happy", "sad": "Sad", "cleaning": "Clean", "attention": "Attention", "drowsy": "Drowsy", "talk": "Talk", "celebrate": "Celebrate", "focus": "Idle", "play": "Happy", "bored": "Sad"}
    anims = {k: {"clip": v, "loop": k not in ("celebrate",)} for k, v in names.items()}
    m = {"id": "default-cube3d", "name": "Cubby (3D demo)", "description": "Low-poly 3D demo pet that shows the model3d pipeline (GLB + node animation). Original geometry generated by tools/generate_packs.py.",
         "character_type": "creature", "version": "1.0.0", "author": "MoiPet", "license": "MIT",
         "rendering": {"type": "model3d", "model": "cube_pup.glb", "default_size": 200, "animation_speed": 1.0, "camera_distance": 3.6, "model_scale": 1.0},
         "animations": anims, "expressions": {"happy": {"animation": "happy"}, "sleepy": {"animation": "drowsy"}},
         "sounds": {}, "behaviour_map": {"USER_RETURNED": {"animation": "celebrate", "movement": "approach", "sound": "happy", "say": ["Bloop! You're back!"]}, "DROWSY_CHECKIN": {"animation": "attention", "sound": "whine", "say": ["Bleep. Your eyes were closing."]}, "WAKE_UP": {"animation": "attention", "sound": "alert", "say": ["BEEP BEEP! Wake up!"]}, "FOCUS_COMPLETE": {"animation": "celebrate", "sound": "happy", "say": ["Session complete! Boop!"]}},
         "personality": {"system_prompt": "You are Cubby, a small cheerful low-poly cube creature living on the user's desktop. Reply in one or two short, upbeat sentences. Never claim to be an AI assistant.", "traits": ["cheerful", "curious"], "dialogue_style": "Playful with occasional 'bloop'.", "voice": {"rate": 1.1, "pitch": 1.3, "label": "bright"}}}
    (d / "character.json").write_text(json.dumps(m, indent=2), "utf-8")


if __name__ == "__main__":
    make_dog(); make_cat(); make_cube()
    print("packs generated")
