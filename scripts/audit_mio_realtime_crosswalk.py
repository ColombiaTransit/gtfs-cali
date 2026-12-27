"""Offline crosswalk against the published MIO GTFS, not the cached repo ZIP.

Optional historical probe log is read locally; only aggregate trip-candidate
counts are emitted, not vehicle IDs, positions, operator duty/trip values,
or entire log lines. No network requests or feed generation.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile


def normalize(value):
    return str(value or "").strip().upper()


def code_index(routes):
    result = defaultdict(list)
    for r in routes:
        result[normalize(r["route_short_name"])].append(r["route_id"])
    return result


def map_code(index, code):
    """Only explicit, unique code matches; never strip a variant suffix."""
    matches = index.get(normalize(code), [])
    return matches[0] if len(matches) == 1 else None


def catalog_codes(rows):
    return {normalize(r.get("route_code")) for r in rows if normalize(r.get("route_code"))}


def station_label(value):
    return re.sub(r"\s+[a-z]\d+$", "", " ".join(str(value).casefold().split()))


def platform_label(value):
    return " ".join(str(value).casefold().split())


def clock(value):
    h, m, s = map(int, value.split(":"))
    return h * 3600 + m * 60 + s


def active_services(calendar, exceptions, day):
    weekday = datetime.strptime(day, "%Y%m%d").strftime("%A").lower()
    result = {r["service_id"] for r in calendar
              if r["start_date"] <= day <= r["end_date"] and r[weekday] == "1"}
    for r in exceptions:
        if r["date"] == day:
            if r["exception_type"] == "1":
                result.add(r["service_id"])
            elif r["exception_type"] == "2":
                result.discard(r["service_id"])
    return result


def parse_log(text):
    vehicles = []
    missing = []
    for line in text.splitlines():
        if "LINES vs GTFS" in line and "Not in GTFS:" in line:
            missing = re.findall(r"'([A-Z]\d{2}[A-Z]?)'", line.split("Not in GTFS:", 1)[1])
        i = line.find('{"numeroBus"')
        if i >= 0:
            try:
                row = json.loads(line[i:])
            except ValueError:
                continue
            if all(k in row for k in ("nombreLinea", "paradaInicial", "paradaFinal", "tarea", "viaje")):
                vehicles.append(row)
    return missing, vehicles


def summarize_candidates(samples, index, trips, ends, names, when):
    grouped = defaultdict(list)
    for sample in samples:
        rid = map_code(index, sample["nombreLinea"])
        if not rid:
            continue
        a, b = sample["paradaInicial"], sample["paradaFinal"]
        candidates = {"platform": 0, "station": 0,
                      "platform_in_window": 0, "station_in_window": 0,
                      "task_trip_exact_token_pairs": 0}
        for key, (first, last) in ends.items():
            if trips[key]["route_id"] != rid:
                continue
            x, y = names[first["stop_id"]], names[last["stop_id"]]
            in_window = clock(first["departure_time"]) <= when <= clock(last["arrival_time"])
            if platform_label(a) == platform_label(x) and platform_label(b) == platform_label(y):
                candidates["platform"] += 1
                candidates["platform_in_window"] += in_window
            if station_label(a) == station_label(x) and station_label(b) == station_label(y):
                candidates["station"] += 1
                candidates["station_in_window"] += in_window
            if key.split("-")[1:3] == [str(sample["tarea"]), str(sample["viaje"])]:
                candidates["task_trip_exact_token_pairs"] += 1
        grouped[normalize(sample["nombreLinea"])].append(candidates)
    return {line: {"sample_count": len(rows),
                   "candidate_count_ranges": {key: [min(r[key] for r in rows), max(r[key] for r in rows)]
                                              for key in rows[0]}}
            for line, rows in sorted(grouped.items())}


def audit(release, catalog, snapshot, stops_payload, log=None, day="20261226", time="07:32:50"):
    def read(z, name):
        return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))
    live, old = catalog_codes(catalog), catalog_codes(snapshot)
    missing, samples = parse_log(log or "")
    with zipfile.ZipFile(release) as z:
        routes, trip_rows, stops = read(z, "routes.txt"), read(z, "trips.txt"), read(z, "stops.txt")
        index = code_index(routes)
        services = active_services(read(z, "calendar.txt"), read(z, "calendar_dates.txt"), day)
        sample_route_ids = {map_code(index, s["nombreLinea"]) for s in samples}
        trips = {t["trip_id"]: t for t in trip_rows
                 if t["route_id"] in sample_route_ids and t["service_id"] in services}
        e21 = map_code(index, "E21")
        e21_trips = {t["trip_id"] for t in trip_rows if t["route_id"] == e21}
        names = {r["stop_id"]: r["stop_name"] for r in stops}
        ends, route_stops = {}, set()
        for row in csv.DictReader(io.TextIOWrapper(z.open("stop_times.txt"), encoding="utf-8-sig")):
            key = row["trip_id"]
            if key in e21_trips:
                route_stops.add(row["stop_id"])
            if key not in trips:
                continue
            first, last = ends.setdefault(key, [row, row])
            if int(row["stop_sequence"]) < int(first["stop_sequence"]):
                ends[key][0] = row
            if int(row["stop_sequence"]) > int(last["stop_sequence"]):
                ends[key][1] = row
        stop_ids = {str(r["id"]) for r in stops_payload}
        out = {
            "static": {"route_rows": len(routes), "trip_rows": len(trip_rows),
                       "stop_rows": len(stops), "feed_info": read(z, "feed_info.txt")},
            "catalog_rows": len(catalog), "catalog_unique_codes": len(live),
            "snapshot_unique_codes": len(old), "added_since_snapshot": sorted(live-old),
            "removed_since_snapshot": sorted(old-live),
            "catalog_crosswalk": {code: map_code(index, code) for code in sorted(live)},
            "catalog_unmatched": sorted(code for code in live if map_code(index, code) is None),
            "static_only_codes": sorted(set(index)-live),
            "historic_visible_unmatched_codes": missing,
            "historic_visible_unmatched_now_resolved": sum(map_code(index, c) is not None for c in set(missing)),
            "E21": {"api_stop_ids": len(stop_ids), "in_static_stop_inventory": len(stop_ids & names.keys()),
                    "on_static_route": len(stop_ids & route_stops),
                    "static_route_stop_union": len(route_stops)},
            "historical_trip_candidate_diagnostic": {
                "nominal_local_date": day, "nominal_local_time": time, "active_services": sorted(services),
                "groups": summarize_candidates(samples, index, trips, ends, names, clock(time))
            },
        }
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gtfs", type=Path, required=True)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--e21-stops", type=Path, required=True)
    p.add_argument("--historical-log", type=Path)
    p.add_argument("--day", default="20261226")
    p.add_argument("--time", default="07:32:50")
    a = p.parse_args()
    rd = lambda f: json.loads(f.read_text())
    out = audit(a.gtfs, rd(a.catalog), rd(a.snapshot), rd(a.e21_stops),
                a.historical_log.read_text() if a.historical_log else None, a.day, a.time)
    out["release_sha256"] = hashlib.sha256(a.gtfs.read_bytes()).hexdigest()
    print(json.dumps(out, indent=2, sort_keys=True))
