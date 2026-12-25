#!/usr/bin/env python3
"""Stdlib-only threaded HTTP/1.1 static server for the built Palate Card dist.

Why this exists: `python3 -m http.server` speaks HTTP/1.0, drops compression,
sends no Cache-Control/ETag, and opens a fresh connection per request. This
server keeps connections alive, compresses text assets (gzip -9; brotli/zstd
when the modules happen to be installed), and sets sensible caching per file
type: hashed files under /assets/ get a one-year immutable cache, everything
else gets revalidation via ETag / Last-Modified.

Usage (from the repo root):
    python3 scripts/serve.py                      # 127.0.0.1:8921, ./dist (or ./app/dist)
    python3 scripts/serve.py --port 8952 -q
    python3 scripts/serve.py --host 0.0.0.0 --dir app/dist
"""

from __future__ import annotations

import argparse
import datetime
import email.utils
import gzip
import os
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:  # optional, only used when installed
    import brotli as _brotli  # type: ignore
except Exception:  # pragma: no cover - optional
    _brotli = None

try:  # optional, only used when installed
    import zstandard as _zstandard  # type: ignore
except Exception:  # pragma: no cover - optional
    _zstandard = None


MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
    ".pdf": "application/pdf",
}

COMPRESSIBLE_EXTS = {
    ".html", ".htm", ".js", ".mjs", ".css", ".json", ".svg", ".txt",
    ".xml", ".webmanifest", ".map",
}

# Preference order when the client accepts several encodings with equal q.
ENCODING_PREFERENCE = ("br", "zstd", "gzip")

MAX_COMPRESSED_CACHE_BYTES = 64 * 1024 * 1024


def available_encodings():
    encs = {"gzip"}
    if _brotli is not None:
        encs.add("br")
    if _zstandard is not None:
        encs.add("zstd")
    return encs


def parse_accept_encoding(header):
    """Return {token: q} from an Accept-Encoding header value."""
    result = {}
    if not header:
        return result
    for part in header.split(","):
        part = part.strip()
        if not part:
            continue
        token, _, params = part.partition(";")
        token = token.strip().lower()
        if token == "x-gzip":
            token = "gzip"
        q = 1.0
        for param in params.split(";"):
            key, _, value = param.partition("=")
            if key.strip().lower() == "q":
                try:
                    q = float(value.strip())
                except ValueError:
                    q = 0.0
        if token:
            result[token] = max(result.get(token, 0.0), q)
    return result


def negotiate_encoding(header, available):
    """Pick the best supported encoding, or None for identity."""
    accepted = parse_accept_encoding(header)
    if not accepted:
        return None
    wildcard = accepted.get("*")
    best = None
    best_q = 0.0
    for enc in ENCODING_PREFERENCE:
        if enc not in available:
            continue
        q = accepted.get(enc, wildcard if wildcard is not None else 0.0)
        if q <= 0:
            continue
        # >= keeps preference order on ties (br before zstd before gzip)
        if q >= best_q:
            best, best_q = enc, q
    return best


class CompressionCache:
    """Small in-memory cache of compressed representations keyed by file state."""

    def __init__(self, max_bytes=MAX_COMPRESSED_CACHE_BYTES):
        self._lock = threading.Lock()
        self._data = {}
        self._bytes = 0
        self._max_bytes = max_bytes

    def get_or_compress(self, key, encoding, loader):
        with self._lock:
            hit = self._data.get(key)
            if hit is not None:
                return hit
        raw = loader()
        if encoding == "gzip":
            out = gzip.compress(raw, compresslevel=9, mtime=0)
        elif encoding == "br":
            out = _brotli.compress(raw, quality=9)
        elif encoding == "zstd":
            out = _zstandard.ZstdCompressor(level=9).compress(raw)
        else:
            raise ValueError("unknown encoding: %r" % (encoding,))
        with self._lock:
            if self._bytes + len(out) > self._max_bytes:
                self._data.clear()
                self._bytes = 0
            self._data[key] = out
            self._bytes += len(out)
        return out


COMPRESSION_CACHE = CompressionCache()


class ServeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "palate-serve/1.0"
    timeout = 60  # close idle keep-alive connections
    directory = "."
    root_real = "."
    quiet = False

    # -- HTTP methods -----------------------------------------------------

    def do_GET(self):
        self._handle(send_body=True)

    def do_HEAD(self):
        self._handle(send_body=False)

    def _method_not_allowed(self):
        start = time.perf_counter()
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "GET, HEAD")
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.log_line(HTTPStatus.METHOD_NOT_ALLOWED, 0, None, start)

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    # -- core -------------------------------------------------------------

    def _resolve_path(self):
        """Map the request URL to a file inside the served root, or None."""
        try:
            raw_path = urllib.parse.urlsplit(self.path).path
            path = urllib.parse.unquote(raw_path, errors="strict")
        except Exception:
            return None
        if "\x00" in path:
            return None
        segments = [seg for seg in path.split("/") if seg not in ("", ".")]
        if any(seg == ".." for seg in segments):
            return None
        candidate = os.path.realpath(os.path.join(self.root_real, *segments))
        if candidate != self.root_real and not candidate.startswith(self.root_real + os.sep):
            return None
        if os.path.isdir(candidate):
            candidate = os.path.join(candidate, "index.html")
        elif not os.path.exists(candidate) and not os.path.splitext(candidate)[1]:
            alt = candidate + ".html"
            if os.path.isfile(alt):
                candidate = alt
        if os.path.isfile(candidate):
            return candidate
        return None

    def _handle(self, send_body):
        start = time.perf_counter()
        fs_path = self._resolve_path()
        if fs_path is None:
            self._send_not_found(start)
            return
        try:
            st = os.stat(fs_path)
        except OSError:
            self._send_not_found(start)
            return

        ext = os.path.splitext(fs_path)[1].lower()
        size = st.st_size
        mtime_ns = st.st_mtime_ns
        mtime_sec = int(st.st_mtime)

        encoding = None
        if ext in COMPRESSIBLE_EXTS:
            encoding = negotiate_encoding(self.headers.get("Accept-Encoding"), available_encodings())

        etag = '"%x-%x-%s"' % (mtime_ns, size, encoding or "identity")
        last_modified = email.utils.formatdate(mtime_sec, usegmt=True)
        cache_control = (
            "public, max-age=31536000, immutable"
            if urllib.parse.urlsplit(self.path).path.startswith("/assets/")
            else "no-cache"
        )

        if self._not_modified(etag, mtime_sec):
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", last_modified)
            self.send_header("Cache-Control", cache_control)
            if ext in COMPRESSIBLE_EXTS:
                self.send_header("Vary", "Accept-Encoding")
            self.end_headers()
            self.log_line(HTTPStatus.NOT_MODIFIED, 0, encoding, start)
            return

        try:
            if encoding:
                key = (fs_path, mtime_ns, size, encoding)
                body = COMPRESSION_CACHE.get_or_compress(
                    key, encoding, lambda: self._read_file(fs_path)
                )
            else:
                body = self._read_file(fs_path)
        except OSError:
            self._send_not_found(start)
            return

        content_type = MIME_TYPES.get(ext) or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if encoding:
            self.send_header("Content-Encoding", encoding)
        if ext in COMPRESSIBLE_EXTS:
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", last_modified)
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if send_body:
            self._write_body(body)
        self.log_line(HTTPStatus.OK, len(body) if send_body else 0, encoding, start)

    @staticmethod
    def _read_file(path):
        with open(path, "rb") as fh:
            return fh.read()

    def _not_modified(self, etag, mtime_sec):
        inm = self.headers.get("If-None-Match")
        if inm is not None:
            candidates = [part.strip() for part in inm.split(",")]
            if "*" in candidates:
                return True
            for tag in candidates:
                if tag.startswith("W/"):
                    tag = tag[2:]
                if tag == etag:
                    return True
            return False
        ims = self.headers.get("If-Modified-Since")
        if ims:
            try:
                since = email.utils.parsedate_to_datetime(ims)
            except (TypeError, ValueError):
                return False
            if since is None:
                return False
            if since.tzinfo is None:
                since = since.replace(tzinfo=datetime.timezone.utc)
            try:
                return mtime_sec <= int(since.timestamp())
            except (OverflowError, OSError, ValueError):
                return False
        return False

    def _write_body(self, body):
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_not_found(self, start):
        """Minimal 404 without tearing down a reusable keep-alive connection."""
        body = b"404 Not Found\n"
        self.send_response(HTTPStatus.NOT_FOUND)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        self.log_line(HTTPStatus.NOT_FOUND, len(body), None, start)

    # -- logging ----------------------------------------------------------

    def log_line(self, status, nbytes, encoding, start):
        if self.quiet:
            return
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        enc = encoding or "identity"
        sys.stderr.write(
            "%s %s %d %s %d %s %.1fms\n"
            % (
                time.strftime("%Y-%m-%d %H:%M:%S"),
                self.command,
                int(status),
                self.path,
                int(nbytes),
                enc,
                elapsed_ms,
            )
        )

    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        # Silence the default two-line stderr log; log_line handles output.
        return

    def log_request(self, code="-", size="-"):
        return


def serve(host, port, directory, quiet=False):
    root = os.path.realpath(directory)
    if not os.path.isdir(root):
        sys.stderr.write("serve.py: directory not found: %s\n" % directory)
        raise SystemExit(2)

    handler = type(
        "ConfiguredServeHandler",
        (ServeHandler,),
        {"directory": root, "root_real": root, "quiet": quiet},
    )

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    httpd = Server((host, port), handler)
    if not quiet:
        sys.stderr.write(
            "palate-serve: http://%s:%d/ serving %s\n" % (host, httpd.server_address[1], root)
        )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\npalate-serve: shutting down\n")
    finally:
        httpd.server_close()


def default_directory():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for candidate in (os.path.join(repo_root, "dist"), os.path.join(repo_root, "app", "dist")):
        if os.path.isdir(candidate):
            return candidate
    # Fall back to the conventional location even if it does not exist yet, so
    # the error message names the path we expected.
    return os.path.join(repo_root, "dist")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compressed, cached, HTTP/1.1 keep-alive static server for the Palate Card dist."
    )
    parser.add_argument("--port", type=int, default=8921, help="port to listen on (default 8921)")
    parser.add_argument("--host", default="127.0.0.1", help="address to bind (default 127.0.0.1)")
    parser.add_argument("--dir", default=None, help="directory to serve (default <repo>/dist or <repo>/app/dist)")
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress per-request log lines")
    args = parser.parse_args(argv)

    directory = args.dir or default_directory()
    serve(args.host, args.port, directory, quiet=args.quiet)


if __name__ == "__main__":
    main()
