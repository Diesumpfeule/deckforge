#!/usr/bin/env python3
"""Builds deckforge/data/icons.json from a Lucide checkout (https://github.com/lucide-icons/lucide, ISC):
    git clone --depth 1 --filter=blob:none --sparse https://github.com/lucide-icons/lucide /tmp/lucide
    git -C /tmp/lucide sparse-checkout set icons
    python3 tools/make_icons.py /tmp/lucide
Every icon keeps only its drawing (the <svg> around it is the same for all) plus tags and categories,
which the search and the automatic icon choice use."""
import json
import re
import subprocess
import sys
from pathlib import Path

src = Path(sys.argv[1])
out = Path(__file__).resolve().parent.parent / "deckforge/data/icons.json"
meta = {p.stem: json.loads(p.read_text()) for p in (src / "icons").glob("*.json")}


def field(name: str, key: str, seen=()) -> list[str]:
    vals = []
    for v in meta.get(name, {}).get(key, []):
        if v.startswith("$extends:") and v[9:] not in seen:
            vals += field(v[9:], key, (*seen, name))
        elif not v.startswith("$"):
            vals.append(v)
    return vals


icons = {}
for svg in sorted((src / "icons").glob("*.svg")):
    body = re.search(r"<svg[^>]*>(.*)</svg>", svg.read_text(), re.S)[1]
    body = re.sub(r"\s+", " ", body).replace(" />", "/>").replace("> <", "><").strip()
    icons[svg.stem] = [body, sorted(set(field(svg.stem, "tags"))), sorted(set(field(svg.stem, "categories")))]
commit = subprocess.run(["git", "-C", str(src), "log", "-1", "--format=%h %cs"], capture_output=True, text=True).stdout.strip()
out.write_text(json.dumps({"source": f"Lucide {commit} – ISC licence, see LICENSE-lucide", "icons": icons},
                          separators=(",", ":"), ensure_ascii=False))
(out.parent / "LICENSE-lucide").write_text((src / "LICENSE").read_text())
print(f"{len(icons)} icons, {out.stat().st_size // 1024} KB → {out}")
