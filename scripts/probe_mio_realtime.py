"""Look for the realtime sources behind MIO's public web apps (research only).

Fetches the public pages of the MIO real-time apps, downloads the JavaScript
they load, lists the URLs and API paths found in them, and tries plain GET
requests (no credentials, one request each) on the API-looking ones.
Writes probe/ (pages, scripts, report.json) for the artifact.

    python scripts/probe_mio_realtime.py
"""

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

PAGES = [
    "https://servicios.siur.com.co/buscarutas/",
    "https://www.mio.com.co/",
    "https://metrocali.gov.co/",
]
UA = "Mozilla/5.0 (ColombiaTransit research; +https://github.com/ColombiaTransit/gtfs-cali)"
OUT = Path("probe")
URL_RE = re.compile(r"""(?:https?:)?//[A-Za-z0-9.\-]+(?::\d+)?(?:/[^\s"'`<>)\\]*)?""")
PATH_RE = re.compile(r"""["'`](/(?:api|rest|ws|services?|rt|gtfs|buses?|rutas?|paradas?|vehicles?|positions?|tracking|realtime|tiempo)[^\s"'`<>]*)["'`]""", re.I)
SKIP = re.compile(r"(google-analytics|googletagmanager|gstatic|fonts\.|w3\.org|schema\.org|facebook|twitter|cdnjs|jsdelivr|unpkg|openstreetmap\.org/copyright|leafletjs|mapbox\.com/about)", re.I)


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b""
    except Exception as e:  # noqa: BLE001
        return None, {}, str(e).encode()


def main():
    OUT.mkdir(exist_ok=True)
    report = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pages": {}, "scripts": {}, "probes": {}}
    found_urls, found_paths = set(), set()
    for page in PAGES:
        st, hd, body = get(page)
        text = body.decode("utf-8", "replace")
        name = re.sub(r"[^A-Za-z0-9]+", "_", page)[:80]
        (OUT / f"page_{name}.html").write_text(text)
        report["pages"][page] = {"status": st, "bytes": len(body), "server": hd.get("Server") or hd.get("server"), "content_type": hd.get("Content-Type")}
        print(f"PAGE {st} {len(body):>8} {page}")
        scripts = re.findall(r"""<script[^>]+src=["']([^"']+)["']""", text, re.I)
        for src in scripts:
            js = urllib.parse.urljoin(page, src)
            if js in report["scripts"]:
                continue
            st2, _, jb = get(js)
            report["scripts"][js] = {"status": st2, "bytes": len(jb)}
            (OUT / ("js_" + re.sub(r"[^A-Za-z0-9.]+", "_", js)[-120:])).write_bytes(jb)
            jt = jb.decode("utf-8", "replace")
            for m in URL_RE.findall(jt):
                found_urls.add(m)
            for m in PATH_RE.findall(jt):
                found_paths.add(urllib.parse.urljoin(page, m))
        for m in URL_RE.findall(text):
            found_urls.add(m)
        for m in PATH_RE.findall(text):
            found_paths.add(urllib.parse.urljoin(page, m))

    urls = sorted(u if u.startswith("http") else "https:" + u for u in found_urls if not SKIP.search(u))
    report["urls_found"] = urls
    report["paths_found"] = sorted(found_paths)
    print("\nURLS FOUND:")
    for u in urls:
        print("  ", u[:200])
    print("\nAPI-LIKE PATHS:")
    for p in sorted(found_paths):
        print("  ", p[:200])

    candidates = [u for u in urls + sorted(found_paths)
                  if re.search(r"(api|rest|service|gtfs|\.pb|tiempo|real|bus|ruta|parada|vehicul|position|ws)", u, re.I)
                  and "{" not in u and "$" not in u][:40]
    print("\nPROBES (GET, no credentials):")
    for u in candidates:
        st, hd, body = get(u)
        ct = hd.get("Content-Type") or hd.get("content-type")
        report["probes"][u] = {"status": st, "bytes": len(body), "content_type": ct,
                               "start": body[:300].decode("utf-8", "replace")}
        print(f"  {st} {len(body):>8} {str(ct)[:30]:30} {u[:150]}")
        time.sleep(1)
    (OUT / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
