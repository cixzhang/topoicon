"""Cut the full Heroicons and Phosphor models down to the icons the playground shows.

Run from the repo root: python3 experiments/playground/data/subset.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as v3  # noqa: E402

NAMES = {
    "heroicons": """academic-cap archive-box arrow-down arrow-path arrow-right arrow-up at-symbol bars-3 beaker bell
bell-alert bolt book-open bookmark briefcase building-office cake calculator calendar calendar-days camera chart-bar
chart-pie chat-bubble-left chat-bubble-oval-left check check-badge check-circle chevron-down chevron-right clipboard
clock cloud code-bracket cog-6-tooth cog-8-tooth computer-desktop cpu-chip credit-card cube device-phone-mobile document
document-text ellipsis-horizontal envelope envelope-open exclamation-circle exclamation-triangle eye film fire flag folder
folder-plus gift globe-alt heart home inbox information-circle key light-bulb link lock-closed lock-open magnifying-glass
map map-pin microphone minus moon musical-note paper-airplane paper-clip pause pencil phone photo play plus power printer
puzzle-piece shield-check shopping-bag shopping-cart sparkles square-3-stack-3d star sun tag trash trophy truck user
user-plus users video-camera wallet wifi wrench x-circle x-mark""",
    "phosphor": """anchor archive arrow-down arrow-right arrow-up at battery-medium bell bell-ringing bluetooth book-open
bookmark briefcase buildings cake calculator calendar camera car chart-bar chart-pie chat-circle chat-text check check-circle
circle clipboard clock cloud cloud-rain code compass cpu credit-card cube database device-mobile dots-three envelope
envelope-open eye file file-text film-strip fire flag folder folder-plus gear gift globe heart house house-line image
info key lightbulb link list lock lock-open magnifying-glass map-pin microphone minus moon music-note paper-plane-tilt
paperclip pause pencil phone play plus printer puzzle-piece seal-check shield-check shopping-bag shopping-cart sparkle
stack star sun tag target toggle-left trash trophy truck user user-plus users video-camera wallet warning warning-circle
wifi-high wrench x x-circle""",
}


def cut(source, names):
    with open(os.path.join(ROOT, "topology", "model", f"{source}-model-v3.bin"), "rb") as f:
        model = v3.parse_model(f.read())
    missing = [n for n in names if n not in model["icons"]]
    if missing:
        raise SystemExit(f"{source}: not in the model: {' '.join(missing)}")
    used = {}
    loops = []

    def keep(i):
        if i not in used:
            used[i] = len(loops)
            loops.append(model["loops"][i])
        return used[i]

    icons = {}
    for name in names:
        variants = {}
        for key, v in model["icons"][name]["variants"].items():
            if key not in ("outline", "filled", "duotone"):
                continue
            v = dict(v)
            if "surfaces" in v:
                v["surfaces"] = [dict(s, outer=keep(s["outer"]), holes=[keep(h) for h in s["holes"]])
                                 for s in v["surfaces"]]
            variants[key] = v
        icons[name] = dict(model["icons"][name], variants=variants)
    out = dict(model, icons=icons, loops=loops)
    path = os.path.join(HERE, f"{source}.bin")
    data = v3.serialize_model(out)
    with open(path, "wb") as f:
        f.write(data)
    print(source, len(icons), "icons", len(data), "bytes")


for source, names in NAMES.items():
    cut(source, sorted(names.split()))
