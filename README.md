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

## Serve

`scripts/serve.py` is a stdlib-only, threaded HTTP/1.1 static server for `dist/`.
Compared with `python3 -m http.server` (HTTP/1.0, no compression, no caching,
one connection per request) it:

- keeps connections alive (`HTTP/1.1` + `ThreadingHTTPServer`)
- sends gzip -9 for `.html`, `.js`, `.mjs`, `.css`, `.json`, `.svg`, `.txt`
  when `Accept-Encoding` allows it (plus brotli/zstd if those Python modules are
  installed), with `Content-Encoding`, `Vary: Accept-Encoding` and an accurate
  `Content-Length`
- sends `ETag` + `Last-Modified` and answers `If-None-Match` /
  `If-Modified-Since` with a bodyless `304`
- caches hashed files under `/assets/*` as `public, max-age=31536000, immutable`
  and everything else (`index.html`, `dishes.json`, `rules.json`) as `no-cache`
- logs one line per request (path, status, bytes, encoding, ms); pass `-q` to
  silence it

### Locally

From the repo root:

```sh
python3 scripts/serve.py                       # http://127.0.0.1:8921 serving ./dist (or ./app/dist)
python3 scripts/serve.py --port 8952 -q        # spare port, quiet
python3 scripts/serve.py --host 0.0.0.0 --dir app/dist
```

Options: `--port` (default `8921`), `--host` (default `127.0.0.1`), `--dir`
(default `<repo>/dist`, falling back to `<repo>/app/dist`), `-q/--quiet`.

### On the tailnet

Once the server is listening on `127.0.0.1:8921`, expose it to your tailnet with
Tailscale:

```sh
tailscale serve --bg --https=8457 http://127.0.0.1:8921
```

That publishes `https://<machine>.<tailnet>.ts.net:8457/` to tailnet devices
only. Stop sharing with `tailscale serve --https=8457 off` (or `tailscale serve
reset` to clear all serve config).

## Quick check and measurements

With the server running:

```sh
python3 scripts/perf_serve_check.py --base http://127.0.0.1:8952
```

It checks HTTP/1.1, keep-alive reuse, gzip + `Vary`, `Content-Length` accuracy,
cache headers, `304` on `If-None-Match`, 404 and path-traversal rejection.

Manual curl checks:

```sh
# Headers: expect HTTP/1.1, Content-Encoding: gzip, Vary, ETag, Cache-Control
JS=$(ls dist/assets/index-*.js | head -1 | sed 's#^dist##')
curl -sS -D - -o /dev/null -H 'Accept-Encoding: gzip' "http://127.0.0.1:8952$JS"
curl -sS -D - -o /dev/null -H 'Accept-Encoding: gzip' http://127.0.0.1:8952/

# Compare wire bytes with the old server (python3 -m http.server 8953 --directory dist)
for p in /assets/index-Ch3CJhNX.js /assets/index-CCcckaa6.css /dishes.json; do
  printf '%-34s old=%s new=%s\n' "$p" \
    "$(curl -s -H 'Accept-Encoding: gzip' -o - http://127.0.0.1:8953$p | wc -c)" \
    "$(curl -s -H 'Accept-Encoding: gzip' -o - http://127.0.0.1:8952$p | wc -c)"
done

# 304 re-request: grab the ETag, then send If-None-Match and expect 304 + 0 bytes
ETAG=$(curl -sI -H 'Accept-Encoding: gzip' http://127.0.0.1:8952/ | awk -F': ' 'tolower($1)=="etag"{print $2}' | tr -d '\r')
curl -s -o /dev/null -w '%{http_code} %{size_download} bytes\n' \
  -H 'Accept-Encoding: gzip' -H "If-None-Match: $ETAG" http://127.0.0.1:8952/
```
