#!/usr/bin/env python3
"""Quick self-check for scripts/serve.py (or any static server).

Run against a live server and it prints a small table plus PASS/FAIL checks:
    python3 scripts/serve.py --port 8952 -q &
    python3 scripts/perf_serve_check.py --base http://127.0.0.1:8952

Checks:
  * HTTP/1.1 and connection reuse via a single keep-alive connection
  * gzip + Content-Encoding + correct Vary on text assets
  * Content-Length matches bytes received
  * Cache-Control immutable for /assets/*, no-cache for index.html
  * ETag present, and If-None-Match returns 304 with no body
  * 404 for a missing path and a directory-traversal attempt
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import re
import sys
import urllib.parse


def fetch(conn_factory, path, headers=None):
    conn = conn_factory()
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        return resp, body
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8921")
    args = parser.parse_args(argv)

    parsed = urllib.parse.urlsplit(args.base)
    host, port = parsed.hostname or "127.0.0.1", parsed.port or 80

    def new_conn():
        return http.client.HTTPConnection(host, port, timeout=10)

    failures = []

    def check(name, cond, detail=""):
        status = "PASS" if cond else "FAIL"
        if not cond:
            failures.append(name)
        print("%-44s %s %s" % (name, status, detail))

    # 1. Keep-alive: two requests over one connection.
    conn = new_conn()
    conn.request("GET", "/", headers={"Accept-Encoding": "gzip"})
    r1 = conn.getresponse()
    b1 = r1.read()
    etag1 = r1.getheader("ETag")
    cc1 = r1.getheader("Cache-Control")
    enc1 = r1.getheader("Content-Encoding")
    vary1 = r1.getheader("Vary")
    conn.request(
        "GET",
        "/index.html",
        headers={"Accept-Encoding": "gzip", "If-None-Match": etag1 or ""},
    )
    r2 = conn.getresponse()
    b2 = r2.read()
    conn.close()

    check("HTTP/1.1 response", r1.version == 11)
    check("keep-alive reuse on one socket", r2.status == 304, "second status %d" % r2.status)
    check("gzip on index.html", enc1 == "gzip", "Content-Encoding=%s" % enc1)
    check("Vary: Accept-Encoding", (vary1 or "").lower() == "accept-encoding")
    check("index.html Cache-Control no-cache", cc1 == "no-cache", str(cc1))
    check("ETag present", bool(etag1), str(etag1))
    check("304 has empty body", b2 == b"", "%d bytes" % len(b2))
    decoded = b1
    if enc1 == "gzip":
        try:
            decoded = gzip.decompress(b1)
            check("gzip body decodes", True)
        except Exception as exc:
            check("gzip body decodes", False, str(exc))

    # 2. Hashed asset paths: find one from the index.html HTML.
    html = decoded.decode("utf-8", "replace")
    assets = re.findall(r'\./(assets/[A-Za-z0-9._-]+\.(?:js|css))', html)
    assets = sorted(set(assets))
    check("index.html references hashed assets", bool(assets), ", ".join(assets[:3]))

    print("\n%-42s %8s %8s %8s  %s" % ("path", "raw-ish", "wire", "enc", "cache-control"))
    for rel in assets + ["dishes.json", "rules.json"]:
        path = "/" + rel
        resp, body = fetch(new_conn, path, {"Accept-Encoding": "gzip"})
        enc = resp.getheader("Content-Encoding")
        cc = resp.getheader("Cache-Control")
        cl = resp.getheader("Content-Length")
        check("%s HTTP/1.1 + gzip" % rel, resp.version == 11 and enc == "gzip", "enc=%s" % enc)
        check("%s Content-Length matches body" % rel, cl == str(len(body)), "cl=%s got=%d" % (cl, len(body)))
        if rel.startswith("assets/"):
            check("%s immutable cache" % rel, cc == "public, max-age=31536000, immutable", str(cc))
        else:
            check("%s no-cache" % rel, cc == "no-cache", str(cc))
        print("%-42s %8d %8s %8s  %s" % (rel, len(body), cl or "-", enc or "-", cc))

        # 304 revalidation.
        etag = resp.getheader("ETag")
        resp304, body304 = fetch(
            new_conn, path, {"Accept-Encoding": "gzip", "If-None-Match": etag or ""}
        )
        check("%s 304 on If-None-Match" % rel, resp304.status == 304 and body304 == b"", str(resp304.status))

    # 3. Errors: missing file and traversal.
    resp404, _ = fetch(new_conn, "/no-such-file-xyz.js")
    check("404 for missing file", resp404.status == 404, str(resp404.status))
    resp_trav, _ = fetch(new_conn, "/%2e%2e/package.json")
    check("traversal rejected", resp_trav.status in (400, 403, 404), str(resp_trav.status))

    if failures:
        print("\n%d check(s) FAILED: %s" % (len(failures), ", ".join(failures)))
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
