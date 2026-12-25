# Nate's Palate

Personal dish-rating app: React 18 + Vite + Leaflet, Maple Mono, light editorial UI.

Data lives in `app/public/dishes.json` (dishes) and `app/public/rules.json` (the card's rules); `app/src/App.jsx` and `app/src/styles.css` are the UI. `dist/` is the built site (served statically).

## Dev / build

```sh
cd app
bun install
bun run dev      # local dev server
bun run build    # writes ../dist
```

## Fonts (subsetted, self-hosted, woff2 only)

Maple Mono is bundled through `@fontsource/maple-mono` as a **build-time source only**; the site loads five small subsetted faces (`400/500/600/700` normal + `400` italic) declared in `app/src/fonts.css` and emitted to `app/src/fonts/`. There is no `.woff` fallback; the unused 600-italic face is not included.

After changing dish/rule data or any UI copy, regenerate the subsets and rebuild:

```sh
python3 scripts/subset-fonts.py   # or: cd app && bun run fonts
cd app && bun run build
```

`scripts/subset-fonts.py` unions printable ASCII, common Latin-1 accents, the UI's typographic glyphs, and every character actually present in `app/src/App.jsx`, `app/src/styles.css`, `app/public/dishes.json`, `app/public/rules.json`, then runs `fontTools` `pyftsubset` with `--layout-features=kern,liga` and `--flavor=woff2`.

Requires `fonttools` and `brotli` (`pip install fonttools brotli`). If new UI copy introduces a non-ASCII glyph that isn't in the source face (e.g. `★`, `☆`, `✦` are not in the `latin` Maple Mono files), it falls back to the system mono stack, same as before.
