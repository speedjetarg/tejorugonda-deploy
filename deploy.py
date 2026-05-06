#!/usr/bin/env python3
"""
Deploy tejorugonda.com — multi-page Cloudflare Worker
"""

import base64
import glob
import json
import mimetypes
import os
import re
import time
import urllib.request
import urllib.error

# --- CONFIG ---
ROOT = os.path.dirname(os.path.abspath(__file__))

# Load CLOUDFLARE_TOKEN from .env (kept out of git) or environment.
def _load_env():
    env_path = os.path.join(ROOT, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

_load_env()

CLOUDFLARE_TOKEN = os.environ.get("CLOUDFLARE_TOKEN")
ACCOUNT_ID       = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
WORKER_NAME      = "tejorugonda-portfolio"

if not CLOUDFLARE_TOKEN:
    raise SystemExit("CLOUDFLARE_TOKEN not set. Add it to .env or export it.")
if not ACCOUNT_ID:
    raise SystemExit("CLOUDFLARE_ACCOUNT_ID not set. Add it to .env or export it.")
# --------------

PAGES = {
    "/":                    "index.html",
    "/index.html":          "index.html",
    "/blog":                "blog.html",
    "/blog.html":           "blog.html",
    "/movies":              "movies.html",
    "/movies.html":         "movies.html",
    "/ledge":               "ledge/index.html",
    "/ledge/index.html":    "ledge/index.html",
    "/ledge/privacy":       "ledge/privacy.html",
    "/ledge/privacy.html":  "ledge/privacy.html",
    "/entremigas":              "entremigas/index.html",
    "/entremigas/index.html":   "entremigas/index.html",
}

ASSETS = {
    "/style.css":   ("style.css",   "text/css; charset=utf-8"),
    "/site.js":     ("site.js",     "text/javascript; charset=utf-8"),
    "/sitemap.xml": ("sitemap.xml", "application/xml; charset=utf-8"),
    "/robots.txt":  ("robots.txt",  "text/plain; charset=utf-8"),
}

# Binary assets (images, fonts, etc.) — read in binary mode, base64-encoded
# at bundle time, decoded by the worker at request time. Routes are auto-
# discovered by globbing BIN_GLOBS so adding a photo just means dropping it
# in the folder.
BIN_GLOBS = [
    "coquito/photos/*.jpg",
    "coquito/photos/*.jpeg",
    "coquito/photos/*.png",
    "assets/*.jpg",
    "assets/*.jpeg",
    "assets/*.png",
    "assets/*/*.jpg",
    "assets/*/*.jpeg",
    "assets/*/*.png",
    "favicon.ico",
    "favicon-32.png",
    "apple-touch-icon.png",
]

# Hostname-based routing: requests to these hostnames serve the mapped page
# regardless of path. Falls through to path-based logic if hostname not listed.
HOSTS = {
    "coquitopopito.tejorugonda.com": "coquito.html",
    "lab.tejorugonda.com":           "lab.html",
}

def read(rel):
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()

def read_binary_b64(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")

def discover_binary_assets():
    """Return {route: (relpath, content_type)} for every file matching BIN_GLOBS."""
    out = {}
    for pattern in BIN_GLOBS:
        for abspath in sorted(glob.glob(os.path.join(ROOT, pattern))):
            rel = os.path.relpath(abspath, ROOT)
            route = "/" + rel.replace(os.sep, "/")
            ct = mimetypes.guess_type(abspath)[0] or "application/octet-stream"
            out[route] = (rel, ct)
    return out

# Cache-bust style.css and site.js in any HTML by appending ?v=<deploy timestamp>.
# The Cloudflare Worker matches on path, so the query string is harmless to it
# but forces browsers to refetch on every deploy. The worker also reads the
# query string and serves long-cache headers when it's present.
def cache_bust(html, version):
    html = re.sub(
        r'(href="(?:\.\./)?/?style\.css)(\?[^"]*)?"',
        rf'\1?v={version}"',
        html,
    )
    html = re.sub(
        r'(src="(?:\.\./)?/?site\.js)(\?[^"]*)?"',
        rf'\1?v={version}"',
        html,
    )
    return html

def deploy():
    print("Reading files...")
    version = str(int(time.time()))
    pages  = {route: cache_bust(read(path), version) for route, path in PAGES.items()}
    assets = {route: (read(path), ct) for route, (path, ct) in ASSETS.items()}
    not_found_html = cache_bust(read("404.html"), version)

    # Discover and load binary assets (images, etc.)
    bin_index = discover_binary_assets()
    bin_assets = {route: (read_binary_b64(path), ct) for route, (path, ct) in bin_index.items()}
    bin_size_mb = sum(len(b64) for b64, _ in bin_assets.values()) / (1024 * 1024)

    # Build a hostname -> html-content map for the worker
    hosts_content = {hostname: cache_bust(read(filename), version) for hostname, filename in HOSTS.items()}

    pages_js       = json.dumps(pages)
    assets_js      = json.dumps(assets)
    bin_js         = json.dumps(bin_assets)
    hosts_js       = json.dumps(hosts_content)
    not_found_js   = json.dumps(not_found_html)

    worker_js = f"""
const PAGES     = {pages_js};
const ASSETS    = {assets_js};
const BIN       = {bin_js};
const HOSTS     = {hosts_js};
const NOT_FOUND = {not_found_js};

// Decode base64 to a Uint8Array (Cloudflare Workers' atob is built-in).
function b64ToBytes(b64) {{
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}}

export default {{
  async fetch(request) {{
    const url  = new URL(request.url);
    const path = url.pathname.replace(/\\/+$/, "") || "/";

    // HTML is cheap to revalidate; keep TTL short so deploys go live fast.
    // Versioned assets (with ?v=<timestamp>) are safe to cache forever.
    // Unversioned text assets (sitemap, robots) get a moderate cache.
    const HTML_CACHE      = "public, max-age=60";
    const ASSET_CACHE     = "public, max-age=86400";
    const ASSET_CACHE_LONG = "public, max-age=31536000, immutable";
    const BIN_CACHE       = "public, max-age=604800, immutable";

    // Hostname-based routing: serve a dedicated page for this subdomain at
    // the root path. Other paths fall through so style.css / binary assets
    // work the same as on the apex domain.
    if (HOSTS[url.hostname] && (path === "/" || path === "/index.html")) {{
      return new Response(HOSTS[url.hostname], {{
        headers: {{ "Content-Type": "text/html; charset=utf-8", "Cache-Control": HTML_CACHE }}
      }});
    }}

    // Canonical-URL redirects: keep one URL per page. /lab and /coquito each
    // have their own subdomains; if someone hits the apex path, send them.
    if (url.hostname === "tejorugonda.com" || url.hostname === "www.tejorugonda.com") {{
      if (path === "/lab" || path === "/lab.html") {{
        return Response.redirect("https://lab.tejorugonda.com/", 301);
      }}
      if (path === "/coquito" || path === "/coquito.html") {{
        return Response.redirect("https://coquitopopito.tejorugonda.com/", 301);
      }}
    }}

    if (ASSETS[path]) {{
      const [body, ct] = ASSETS[path];
      // Versioned (?v=) → cache forever. Unversioned → 24h.
      const cache = url.search ? ASSET_CACHE_LONG : ASSET_CACHE;
      return new Response(body, {{
        headers: {{ "Content-Type": ct, "Cache-Control": cache }}
      }});
    }}

    if (BIN[path]) {{
      const [b64, ct] = BIN[path];
      return new Response(b64ToBytes(b64), {{
        headers: {{ "Content-Type": ct, "Cache-Control": BIN_CACHE }}
      }});
    }}

    const html = PAGES[path];
    if (html) {{
      return new Response(html, {{
        headers: {{ "Content-Type": "text/html; charset=utf-8", "Cache-Control": HTML_CACHE }}
      }});
    }}
    return new Response(NOT_FOUND, {{
      status: 404,
      headers: {{ "Content-Type": "text/html; charset=utf-8", "Cache-Control": HTML_CACHE }}
    }});
  }}
}};
"""

    metadata     = json.dumps({"main_module": "worker.js"}).encode("utf-8")
    worker_bytes = worker_js.encode("utf-8")
    boundary     = "----CloudflareWorkerBoundary"

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="metadata"; filename="metadata.json"\r\n'
        f"Content-Type: application/json\r\n\r\n"
    ).encode() + metadata + b"\r\n" + (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
        f"Content-Type: application/javascript+module\r\n\r\n"
    ).encode() + worker_bytes + b"\r\n" + f"--{boundary}--\r\n".encode()

    url = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/workers/scripts/{WORKER_NAME}"
    req = urllib.request.Request(
        url, data=body, method="PUT",
        headers={
            "Authorization": f"Bearer {CLOUDFLARE_TOKEN}",
            "Content-Type":  f"multipart/form-data; boundary={boundary}",
        }
    )

    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read())
            if result.get("success"):
                print("Deployed! Live at https://tejorugonda.com")
                print("Path routes:")
                for r in list(PAGES) + list(ASSETS):
                    print(f"  https://tejorugonda.com{r}")
                if bin_assets:
                    print(f"Binary assets ({bin_size_mb:.2f} MB base64):")
                    for r in bin_assets:
                        print(f"  https://tejorugonda.com{r}")
                print("Hostname routes:")
                for hostname, filename in HOSTS.items():
                    print(f"  https://{hostname}  →  {filename}")
            else:
                print(f"Deploy failed: {result.get('errors')}")
    except urllib.error.HTTPError as e:
        print(f"HTTP error {e.code}: {e.read().decode()}")

if __name__ == "__main__":
    deploy()
