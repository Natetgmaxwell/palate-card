#!/usr/bin/env python3
"""Build dishes.json + venues.json for the palate app from the Obsidian Cards vault."""
import json, os, re, glob, datetime

VAULT = os.path.expanduser("~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Digital Mind")
CARDS = os.path.join(VAULT, "Cards")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DISHES = os.path.join(HERE, "dishes.json")
OUT_VENUES = os.path.join(HERE, "venues.json")

STATE_RE = re.compile(r"\s+(QLD|NSW|VIC|SA|WA|TAS|NT|ACT)\s+\d{4}.*$")

def parse(path):
    t = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", t, re.S)
    if not m:
        return {}, t
    fm, body = m.group(1), m.group(2)
    d, last = {}, None
    for line in fm.split("\n"):
        if line.startswith((" ", "\t")) and line.strip().startswith("-") and last:
            d[last] = (d[last] + " " + line.strip()).strip()
        elif ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
            last = k.strip()
    return d, body

def stars(rating):
    if not rating:
        return 0
    return rating.count("★") + (0.5 if "½" in rating else 0)

def area_of(address):
    if not address:
        return ""
    parts = [x.strip() for x in address.split(",")]
    if len(parts) >= 2:
        return STATE_RE.sub("", parts[1]).strip()
    return STATE_RE.sub("", parts[0]).strip()

venues_meta = {}
for p in glob.glob(os.path.join(CARDS, "*.md")):
    fm, body = parse(p)
    if "food/restraunt" in fm.get("tags", ""):
        venues_meta[os.path.basename(p)[:-3]] = {
            "address": fm.get("address", "").strip().strip('"'),
            "lat": float(fm["lat"]) if fm.get("lat") else None,
            "lon": float(fm["lon"]) if fm.get("lon") else None,
            "body": body.strip(),
        }

dishes = []
for p in glob.glob(os.path.join(CARDS, "*.md")):
    fm, body = parse(p)
    if "food/dishes" not in fm.get("tags", ""):
        continue
    name = os.path.basename(p)[:-3]
    mm = re.search(r"\[\[(.+?)\]\]", fm.get("related", ""))
    venue = mm.group(1) if mm else ""
    paras = [x.strip() for x in body.split("\n") if x.strip() and not x.strip().startswith("#")]
    desc = paras[0] if paras else ""
    notes = paras[1:] if len(paras) > 1 else []
    rating = fm.get("Rating", "").strip()
    flavour = [x.strip() for x in fm.get("flavour", "[]").strip("[]").split(",") if x.strip()]
    v = venues_meta.get(venue, {})
    s = stars(rating)
    dishes.append({
        "name": name,
        "stars": s,
        "rating": rating,
        "unrated": s == 0,
        "venue": venue,
        "area": area_of(v.get("address", "")),
        "address": v.get("address", ""),
        "lat": v.get("lat"),
        "lon": v.get("lon"),
        "desc": desc,
        "notes": " ".join(notes).strip(),
        "flavour": flavour,
        "price": float(fm["price"]) if fm.get("price") else None,
        "date": datetime.date.fromtimestamp(os.path.getmtime(p)).isoformat(),
    })

dishes.sort(key=lambda x: (-x["stars"], x["venue"], x["name"]))
json.dump(dishes, open(OUT_DISHES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# venues.json and all venue statistics are deleted. The app derives places from dishes.json.
json.dump(dishes, open(OUT_DISHES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(dishes), "dishes →", OUT_DISHES)
