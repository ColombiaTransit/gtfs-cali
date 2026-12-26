"""Look for the realtime sources behind MIO's public web apps (research only).

Fetches the public pages of the MIO real-time web apps (Busca Rutas and
ParadaMIO on servicios.siur.com.co), downloads the JavaScript they load and
prints the network calls in it (fetch/XHR/WebSocket/EventSource and URL-like
strings, with context), so the endpoints can be read from the run log. Then
tries plain GET requests (no credentials, one each) on the API-looking URLs.

    python scripts/probe_mio_realtime.py
"""

import re
import time
import urllib.parse
import urllib.request

PAGES = [
    "https://servicios.siur.com.co/buscarutas/",
    "https://servicios.siur.com.co/ParadaMIO/planea/",
    "https://servicios.siur.com.co/",
]
UA = "Mozilla/5.0 (ColombiaTransit research; +https://github.com/ColombiaTransit/gtfs-cali)"
CALL_RE = re.compile(r"(fetch\(|XMLHttpRequest|new WebSocket|EventSource|\.ajax\(|axios|\$\.get|\$\.post|baseURL|apiUrl|API_URL|/api/|wss?://|\.pb\b|gtfs|signalr|socket\.io|mqtt)", re.I)
STR_RE = re.compile(r"""["'`]((?:https?:|wss?:)?//[^"'`\s]+|/[A-Za-z0-9_\-./]*(?:api|rest|ws|gtfs|bus|ruta|parada|vehic|posic|track|tiempo|real|stop|route|arriv|predic)[A-Za-z0-9_\-./?=&{}$]*)["'`]""", re.I)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Referer": PAGES[0]})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b""
    except Exception as e:  # noqa: BLE001
        return None, {}, str(e).encode()


def main():
    strings, seen_js = set(), set()
    for page in PAGES:
        st, hd, body = get(page)
        text = body.decode("utf-8", "replace")
        print(f"\n===== PAGE {st} {len(body)} bytes {page}")
        print(text[:2500])
        srcs = re.findall(r"""<script[^>]*src=["']([^"']+)["']""", text, re.I)
        srcs += re.findall(r"""<link[^>]+rel=["']modulepreload["'][^>]+href=["']([^"']+)["']""", text, re.I)
        for src in srcs:
            js = urllib.parse.urljoin(page, src)
            if js in seen_js or "googletagmanager" in js:
                continue
            seen_js.add(js)
            st2, _, jb = get(js)
            jt = jb.decode("utf-8", "replace")
            print(f"\n----- SCRIPT {st2} {len(jb)} bytes {js}")
            n = 0
            for m in CALL_RE.finditer(jt):
                a, b = max(0, m.start() - 160), min(len(jt), m.end() + 220)
                print("  ...", jt[a:b].replace("\n", " "), "...")
                n += 1
                if n >= 60:
                    print("  (more calls not shown)")
                    break
            for s in STR_RE.findall(jt):
                strings.add(urllib.parse.urljoin(page, s) if s.startswith("/") else s)
            # imported chunks
            for chunk in re.findall(r"""["'](\.{0,2}/?assets/[^"']+\.js)["']""", jt):
                cj = urllib.parse.urljoin(js, chunk)
                if cj not in seen_js:
                    seen_js.add(cj)
                    st3, _, cb = get(cj)
                    ct = cb.decode("utf-8", "replace")
                    print(f"\n----- CHUNK {st3} {len(cb)} bytes {cj}")
                    for m in list(CALL_RE.finditer(ct))[:40]:
                        a, b = max(0, m.start() - 160), min(len(ct), m.end() + 220)
                        print("  ...", ct[a:b].replace("\n", " "), "...")
                    for s in STR_RE.findall(ct):
                        strings.add(urllib.parse.urljoin(cj, s) if s.startswith("/") else s)

    print("\n===== URL-LIKE STRINGS")
    for s in sorted(strings):
        print("  ", s[:220])

    print("\n===== PROBES (GET, no credentials)")
    for s in sorted(strings):
        if not s.startswith("http") or "{" in s or "$" in s or re.search(r"\.(png|jpg|svg|css|woff2?)$", s):
            continue
        if not re.search(r"(api|rest|ws|gtfs|bus|ruta|parada|vehic|posic|track|tiempo|real|stop|route|arriv|predic)", s, re.I):
            continue
        st, hd, body = get(s)
        print(f"  {st} {len(body):>8} {str(hd.get('Content-Type'))[:35]:35} {s[:160]}")
        print("      ", body[:400].decode("utf-8", "replace").replace("\n", " "))
        time.sleep(1)


if __name__ == "__main__":
    main()
