"""Try the JSON API behind Buscarutas MIO Cali (research only, see docs/realtime.md).

The web app https://servicios.siur.com.co/buscarutas/ (by UTRYT, MIO's fleet
and fare operator) calls relative endpoints under .../buscarutas/api/. This
script calls each of them a few times, without credentials, prints the shape of
the answers and compares the ids with our GTFS (data/gtfs.zip). It also polls
the vehicle list a few times to see how often positions change.

    python scripts/probe_mio_api.py --gtfs /path/to/published/gtfs.zip
"""

import argparse
import csv
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://servicios.siur.com.co/buscarutas/"
API = BASE + "api/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (ColombiaTransit research; +https://github.com/ColombiaTransit/gtfs-cali)",
    "Referer": BASE,
    "Accept": "application/json, */*",
}


def get(path):
    url = path if path.startswith("http") else API + path
    req = urllib.request.Request(url, headers=HEADERS)
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body, st, hd = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        body, st, hd = e.read() or b"", e.code, dict(e.headers or {})
    except Exception as e:  # noqa: BLE001
        body, st, hd = str(e).encode(), None, {}
    ms = int((time.time() - t) * 1000)
    try:
        data = json.loads(body)
    except Exception:  # noqa: BLE001
        data = None
    print(f"\n### {st} {len(body)}B {ms}ms {hd.get('Content-Type')} cache={hd.get('Cache-Control')} cors={hd.get('Access-Control-Allow-Origin')}  {url}")
    if data is None:
        print("   ", body[:600].decode("utf-8", "replace").replace("\n", " "))
    else:
        show(data)
    time.sleep(1)
    return data


def show(data):
    if isinstance(data, list):
        print(f"    list of {len(data)}")
        for x in data[:3]:
            print("     ", json.dumps(x, ensure_ascii=False)[:500])
    elif isinstance(data, dict):
        print("    keys:", list(data)[:30])
        print("     ", json.dumps(data, ensure_ascii=False)[:1200])
    else:
        print("     ", repr(data)[:300])


def first(d, *keys):
    if isinstance(d, dict):
        for k in keys:
            if k in d:
                return d[k]
        for k, v in d.items():
            if any(s in k.lower() for s in keys):
                return v
    return None


def gtfs(path):
    with zipfile.ZipFile(path) as z:
        rd = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig")))
        return {s["stop_id"] for s in rd("stops.txt")}, {r["route_short_name"] for r in rd("routes.txt")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gtfs", type=Path, required=True, help="Current published GTFS ZIP (not the cached repository copy)")
    args = parser.parse_args()
    stop_ids, route_names = gtfs(args.gtfs)
    print(f"GTFS: {len(stop_ids)} stops, {len(route_names)} routes")
    get(BASE + "robots.txt")

    lines = get("lineas_en_servicio.php") or []
    buses = get("buses_en_servicio.php") or []

    # ids vs GTFS
    def vals(items, *keys):
        out = []
        for x in items if isinstance(items, list) else []:
            v = first(x, *keys) if isinstance(x, dict) else x
            if v is not None:
                out.append(str(v).strip())
        return out

    lnames = vals(lines, "linea", "nombre", "ruta", "codigo")
    print(f"\nLINES vs GTFS route_short_name: {len(lnames)} lines, {sum(n in route_names for n in lnames)} match. Not in GTFS: {sorted(set(lnames) - route_names)[:40]}")
    print(f"GTFS routes not in service list: {sorted(route_names - set(lnames))[:60]}")

    sample_lines = [n for n in ["E21", "T31", "P10A", "A11", "MC1"] if n in lnames] or lnames[:3]
    sample_bus = None
    for ln in sample_lines[:3]:
        bl = get(f"buses.php?linea={ln}")
        if isinstance(bl, list) and bl and sample_bus is None:
            sample_bus = first(bl[0], "numeroBus", "bus", "numero", "id")
        par = get(f"paradas.php?linea={ln}")
        pids = vals(par, "idParada", "parada", "id", "codigo")
        if pids:
            print(f"    stops of {ln}: {len(pids)}, in GTFS stop_id: {sum(p in stop_ids for p in pids)}")
        get(f"recorrido.php?linea={ln}")
    if sample_bus is None and buses:
        sample_bus = first(buses[0], "numeroBus", "bus", "numero", "id")
    if sample_bus is not None:
        get(f"bus.php?numeroBus={sample_bus}")
        get(f"accesibilidad.php?buses={sample_bus}")

    # arrivals: Universidades and a few GTFS stops
    for lat, lon in [(3.4516, -76.5320), (3.3752, -76.5330)]:
        near = get(f"paradas_con_buses_proximos_a_llegar.php?latitud={lat}&longitud={lon}&radio=500")
        pids = vals(near, "idParada", "parada", "id", "codigo")
        if pids:
            print(f"    nearby stop ids: {pids[:10]}, in GTFS: {sum(p in stop_ids for p in pids)}/{len(pids)}")
            for p in pids[:2]:
                get(f"buses_proximos_a_llegar.php?parada={p}")

    # one call for the whole city? (size of a full predictions snapshot)
    for radius in (3000, 30000):
        url = f"{API}paradas_con_buses_proximos_a_llegar.php?latitud=3.42&longitud=-76.52&radio={radius}"
        t = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                body = r.read()
            data = json.loads(body)
            n = sum(len(x.get("buses", [])) for x in data)
            veh = {b.get("vehiculoId") for x in data for b in x.get("buses", [])}
            print(f"\n### radius {radius}: {len(body)}B in {int((time.time()-t)*1000)}ms, {len(data)} stops, {n} predictions, {len(veh)} vehiculoIds, per-stop max {max((len(x.get('buses', [])) for x in data), default=0)}")
        except Exception as e:  # noqa: BLE001
            print(f"\n### radius {radius}: error {e}")
        time.sleep(2)

    # refresh rate: positions of one line
    print("\n### POLL buses.php?linea=E21 every 5 s, 8 times")
    prev = {}
    for i in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + "buses.php?linea=E21", headers=HEADERS), timeout=30) as r:
                data = json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("   error", e)
            time.sleep(5)
            continue
        cur = {x["numeroBus"]: (x["latitud"], x["longitud"]) for x in data}
        moved = sum(1 for k, v in cur.items() if k in prev and prev[k] != v)
        print(f"    t={i*5:>3}s {len(cur)} buses, moved since last: {moved if prev else '-'}")
        prev = cur
        time.sleep(5)


if __name__ == "__main__":
    main()
