#!/usr/bin/env python3
"""Palate MCP server — TARS's write path into Nate's Palate.

Speaks MCP over stdio (newline-delimited JSON-RPC 2.0). Tools:
  palate_list_dishes   read the ledger (optionally filtered)
  palate_rate_dish     add or update a dish rating in the vault Cards, then rebuild the site
  palate_add_venue     create a venue card (address + lat/lon), then rebuild
  palate_rebuild       rebuild dishes.json + the React app (dist/)
  palate_set_rules     replace the "My rules so far" list shown on The Card

Data lives in the Obsidian vault Cards folder; the site is rebuilt from it.
"""
import json, os, re, shutil, subprocess, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
VAULT = os.environ.get(
    "PALATE_VAULT",
    os.path.expanduser("~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Digital Mind"),
)
CARDS = os.path.join(VAULT, "Cards")
DISHES = os.path.join(REPO, "dishes.json")
APP = os.path.join(REPO, "app")
BUN = shutil.which("bun") or "/Users/nathanmaxwell/.bun/bin/bun"
PY = sys.executable or "/usr/bin/python3"

TOOLS = [
    {
        "name": "palate_list_dishes",
        "description": "List rated dishes (optionally filter by venue or minimum stars). Read-only.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "venue": {"type": "string", "description": "Venue name substring (optional)"},
                "min_stars": {"type": "number", "description": "Minimum stars (optional)"},
            },
        },
    },
    {
        "name": "palate_rate_dish",
        "description": "Rate a dish 1-5 (halves allowed) or add it after eating. Writes the Rating on the dish's Obsidian card (creating the card if new) and rebuilds the site.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dish": {"type": "string", "description": "Dish name, e.g. 'Blueberry Danish'"},
                "stars": {"type": "number", "description": "1 to 5, halves allowed (e.g. 3.5)"},
                "venue": {"type": "string", "description": "Venue name (required for a new dish; used to match an existing one if given)"},
                "note": {"type": "string", "description": "Short note / reason for the rating (optional)"},
                "price": {"type": "number", "description": "Price in AUD (optional)"},
                "flavour": {"type": "string", "description": "Comma-separated flavour tags (optional)"},
                "desc": {"type": "string", "description": "One-line description (optional)"},
            },
            "required": ["dish", "stars"],
        },
    },
    {
        "name": "palate_add_venue",
        "description": "Create a venue card with address and lat/lon so its dishes can be pinned on the map. Rebuilds the site.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "address": {"type": "string"},
                "lat": {"type": "number"},
                "lon": {"type": "number"},
                "notes": {"type": "string"},
            },
            "required": ["name", "address", "lat", "lon"],
        },
    },
    {
        "name": "palate_rebuild",
        "description": "Rebuild dishes.json from the vault Cards and rebuild the site (dist/).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "palate_set_rules",
        "description": "Replace the 'My rules so far' list on The Card. Pass the full list, in order.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "rules": {
                    "type": "array",
                    "description": "[{title, body}] — the rule headline and its explanation",
                    "items": {
                        "type": "object",
                        "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                        "required": ["title", "body"],
                    },
                }
            },
            "required": ["rules"],
        },
    },
]


def glyphs(stars):
    stars = max(0.5, min(5.0, float(stars)))
    full = int(stars)
    half = (stars - full) >= 0.5
    if half:
        return "★" * full + "½" + "☆" * (5 - full - 1)
    return "★" * full + "☆" * (5 - full)


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', "-", name.strip())


def read_frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    return {"__raw__": m.group(1)}, m.group(2)


def find_dish_card(name):
    want = safe_name(name).lower()
    for f in os.listdir(CARDS):
        if f.endswith(".md") and f[:-3].lower() == want:
            return os.path.join(CARDS, f)
    return None


def find_venue(name):
    want = safe_name(name).lower()
    for f in os.listdir(CARDS):
        if not f.endswith(".md"):
            continue
        p = os.path.join(CARDS, f)
        try:
            t = open(p, encoding="utf-8").read()
        except Exception:
            continue
        if f[:-3].lower() == want and "food/restraunt" in t:
            return p, f[:-3]
    return None, None


def rebuild():
    out = []
    r1 = subprocess.run([PY, os.path.join(REPO, "build-index.py")], capture_output=True, text=True, cwd=REPO)
    out.append((r1.stdout + r1.stderr).strip())
    if r1.returncode != 0:
        raise RuntimeError("build-index failed: " + r1.stderr.strip())
    shutil.copyfile(DISHES, os.path.join(APP, "public", "dishes.json"))
    r2 = subprocess.run([BUN, "run", "build"], capture_output=True, text=True, cwd=APP)
    out.append((r2.stdout + r2.stderr).strip()[-600:])
    if r2.returncode != 0:
        raise RuntimeError("vite build failed: " + r2.stderr.strip())
    try:
        subprocess.run(["git", "add", "-A"], cwd=REPO, capture_output=True)
        r3 = subprocess.run(
            ["git", "-c", "user.name=Nathan Maxwell", "-c", "user.email=nathan@nateterrence.net", "commit", "-qm", "palate: auto-update from TARS"],
            cwd=REPO, capture_output=True, text=True,
        )
        if r3.returncode == 0:
            subprocess.run(["git", "push", "-q", "origin", "HEAD"], cwd=REPO, capture_output=True, text=True, timeout=40)
            out.append("git: committed + pushed")
        else:
            out.append("git: nothing to commit")
    except Exception as e:
        out.append("git: skipped (" + str(e) + ")")
    try:
        r4 = subprocess.run(["npx", "--yes", "wrangler", "deploy"], cwd=REPO, capture_output=True, text=True, timeout=180)
        out.append("deploy: palette.nateterrence.net updated" if r4.returncode == 0 else "deploy failed: " + (r4.stderr or r4.stdout)[-200:])
    except Exception as e:
        out.append("deploy skipped: " + str(e))
    return "\n".join(out)


def tool_list_dishes(args):
    data = json.load(open(DISHES, encoding="utf-8"))
    venue = (args.get("venue") or "").lower()
    ms = float(args.get("min_stars") or 0)
    rows = [d for d in data if (not venue or venue in (d.get("venue") or "").lower()) and float(d.get("stars") or 0) >= ms]
    rows.sort(key=lambda d: (-float(d.get("stars") or 0), d.get("venue") or "", d.get("name") or ""))
    return "\n".join(f"{d.get('rating','')} {d.get('name')} — {d.get('venue')} ({d.get('area')})" for d in rows) or "No dishes matched."


def tool_rate_dish(args):
    dish = safe_name(args["dish"])
    stars = float(args["stars"])
    venue = args.get("venue")
    note = args.get("note")
    path = find_dish_card(dish)
    created = False
    if path is None:
        if not venue:
            raise ValueError(f"No dish card named '{dish}' exists. Pass venue to create it.")
        vpath, vname = find_venue(venue)
        if vpath is None:
            raise ValueError(f"No venue card named '{venue}'. Add it first with palate_add_venue.")
        lines = ["---", "tags: food/dishes", f"Rating: {glyphs(stars)}", "related:", f'  - "[[{vname}]]"']
        if args.get("flavour"):
            fl = ", ".join(x.strip() for x in args["flavour"].split(",") if x.strip())
            lines.append(f"flavour: [{fl}]")
        if args.get("price") is not None:
            lines.append(f"price: {args['price']}")
        lines.append("---")
        body = f"# {dish}\n\n" + (args.get("desc") or dish) + "\n"
        if note:
            body += f"\n{note}\n"
        open(os.path.join(CARDS, dish + ".md"), "w", encoding="utf-8").write("\n".join(lines) + "\n" + body)
        created = True
    else:
        t = open(path, encoding="utf-8").read()
        g = glyphs(stars)
        if re.search(r"^Rating:.*$", t, flags=re.M):
            t = re.sub(r"^Rating:.*$", f"Rating: {g}", t, count=1, flags=re.M)
        else:
            t = t.replace("tags: food/dishes\n", f"tags: food/dishes\nRating: {g}\n", 1)
        if note:
            base = os.path.basename(path)[:-3]
            if note not in t:
                t = t.rstrip() + f"\n\nRated {stars:g}/5 ({datetime.date.today().isoformat()}): {note}\n"
        open(path, "w", encoding="utf-8").write(t)
    build = rebuild()
    return json.dumps({"ok": True, "dish": dish, "rating": glyphs(stars), "created": created, "rebuilt": True, "build_tail": build.splitlines()[-1] if build else ""}, ensure_ascii=False)


def tool_add_venue(args):
    name = safe_name(args["name"])
    p = os.path.join(CARDS, name + ".md")
    body = f"""---
tags: food/restraunt
address: {args['address']}
lat: {args['lat']}
lon: {args['lon']}
---
# {name}

{args.get('notes') or ''}
"""
    open(p, "w", encoding="utf-8").write(body)
    rebuild()
    return f"Venue card written: {name} ({args['address']}). Site rebuilt."


def tool_rebuild(args):
    out = rebuild()
    return "Rebuilt.\n" + out


def tool_set_rules(args):
    rules = args.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValueError("rules must be a non-empty list of {title, body}")
    clean = [{"title": str(r.get("title", "")).strip(), "body": str(r.get("body", "")).strip()} for r in rules if str(r.get("title", "")).strip()]
    if not clean:
        raise ValueError("no rule had a title")
    path = os.path.join(APP, "public", "rules.json")
    json.dump(clean, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    out = rebuild()
    return f"{len(clean)} rules written to {path}. Site rebuilt.\n" + out.splitlines()[-1]


HANDLERS = {
    "palate_list_dishes": tool_list_dishes,
    "palate_rate_dish": tool_rate_dish,
    "palate_add_venue": tool_add_venue,
    "palate_rebuild": tool_rebuild,
    "palate_set_rules": tool_set_rules,
}


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "palate", "version": "1.0.0"},
        }}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        p = msg.get("params") or {}
        name = p.get("name")
        args = p.get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": f"unknown tool {name}"}]}}
        try:
            text = fn(args)
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}]}}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        resp = handle(msg)
        if resp is not None:
            send(resp)


if __name__ == "__main__":
    main()
