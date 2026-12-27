# Metro Cali GTFS pipeline

Downloads, repairs, and validates the GTFS feed published by Metro Cali S.A.
(SITM MIO, Santiago de Cali, Colombia) on ArcGIS Hub:

- Item: https://indicadores-y-metas-del-pdm-2020-2023-metrocali.hub.arcgis.com/maps/163af9c688444778b74150cd84f64a8b/about
- Item ID: `163af9c688444778b74150cd84f64a8b`

## Why this isn't a simple `wget`

The item's own metadata states the data is **not** distributed as a single
`.zip`. Digging into the actual FeatureServer
(`https://services9.arcgis.com/8rJ42n9yWry0I4K4/arcgis/rest/services/GTFS/FeatureServer`)
shows it's not even "one layer per GTFS file" — it's a **relational
vehicle-schedule model** (the kind produced by scheduling software like
Trapeze/HASTUS/Optibus), with 9 layers/tables:

| Layer/Table | What it holds |
|---|---|
| `Stops` (0) | stop points — **no `stop_name` field** |
| `LineVariantElements` (1) | polyline segments between consecutive stops for a route pattern |
| `Calendars` (2) | service calendars |
| `CalendarExceptions` (3) | calendar exceptions |
| `Lines` (4) | routes — **no name fields**, just id + route_type |
| `LineVariants` (5) | links a Line to a direction + shape + stop pattern |
| `Runs` (6) | one row per actual scheduled trip |
| `ScheduleElements` (7) | timing **offsets** (not absolute times) for a pattern |
| `Schedules` (8) | links a Run to its timing pattern |

`reconstruct.py` contains the full join logic that turns this into standard
GTFS tables (trips = pattern + calendar + a start-time offset; stop_times =
`Runs.StartRun` + `ScheduleElements` offset, aligned to the stop sequence
from `LineVariantElements`). It's pure logic with no network calls, and is
covered by `test_reconstruct.py` (fabricated data matching the real schema
field-for-field) — **run that first** to see the join logic proven out
before trusting a live run:

```bash
python test_reconstruct.py
```

### Two things this schema forces us to auto-detect

Nothing in the schema states these explicitly, so `download.py` samples the
live data and infers them (`reconstruct.detect_schedule_alignment` /
`reconstruct.detect_time_unit`), printing `[diagnostic]` lines either way:

1. **Whether `ScheduleElements` has one row per stop or one row per
   segment** — inferred by comparing row counts against each pattern's stop
   count, majority vote across all patterns.
2. **Whether `StartRun`/`Arrival`/`Departure` are hours, minutes, or
   seconds** — inferred from the 95th-percentile "end of day" value.

If detection is ambiguous, the script raises a clear error telling you
what to inspect and how to hard-pin the answer via `TIME_UNIT_OVERRIDE` /
`SCHEDULE_ALIGNMENT_OVERRIDE` in `gtfs_common.py`. **On your first real
run, read the printed sample trips at the end of `download.py`'s output
and sanity-check them against any published Metro Cali schedule** (app,
website, PDF timetable) before trusting the feed.

### Known source data gaps

The source genuinely has no values for these — `fix.py` fills them with
loudly-logged placeholders so the feed is at least spec-valid, but you
should get the real values from Metro Cali (sistemas@metrocali.gov.co)
before treating this as a final, publishable feed:

- `stops.txt`: no `stop_name` → **`enrich_stops.py` tries to fill this in
  first** (see below); whatever it can't resolve falls back to a
  placeholder `"Parada <stop_id>"`
- `routes.txt`: no `route_short_name`/`route_long_name` → placeholder
  `route_short_name = route_id`
- No `Agency` table at all → a fixed record (`KNOWN_AGENCY` in
  `gtfs_common.py`) is used; double-check the URL/contact info there.

## Step 1.5 — `enrich_stops.py` / `stops_enrich.py`: cross-referencing real stop names

Metro Cali publishes a **separate** ArcGIS Hub dataset, "ptosparadas"
(Paradas en Corredores Troncales, Pretroncales y Alimentadores del MIO,
confirmed live at
`services9.arcgis.com/.../services/ptosparadas/FeatureServer/0`),
that carries human-readable stop info — the GTFS FeatureServer's `Stops`
layer has none at all. This step cross-references the two and patches
`stop_name` into the raw `stops.txt` before `fix.py` runs. It's split into:

- **`stops_enrich.py`** — pure matching logic, no network calls, fully
  covered by `test_stops_enrich.py`.
- **`enrich_stops.py`** — thin CLI wrapper: resolves the item, fetches the
  layer, calls `stops_enrich.enrich_stops()`, writes the result back.

**Confirmed live fields**: `FID, STOPID, DIRECCION, COMPLEMENT, DESCRIP,
T_PARADA, CORREDOR, BARRIO, SECTOR, ZONA, FOTO_1, FOTO_2, FUENTE, LATITUD,
LONGITUD`. Two things about this schema aren't obvious and matter for
correctness:

- **`STOPID`** is the real join key — it matched our `stop_id` with 100%
  coverage in testing. `FID` is just a row sequence number (1, 2, 3...)
  and is explicitly excluded from ID candidates so it can't win by
  spurious numeric collision.
- **There's no `NOMBRE` field.** `DIRECCION` (cross-streets, e.g. `"Av 15
  Oe entre Cl 7 Oe y 8 Oe"`) is populated on nearly every row and is what
  becomes `stop_name`. `DESCRIP` looks name-like by keyword but is almost
  always a single blank space — picking it naively would silently write
  blank names. `COMPLEMENT` (a landmark, e.g. `"Bajo Aguacatal"`), when
  present, gets appended in parentheses: `"Av 15 Oe entre Cl 7 Oe y 8 Oe
  (Bajo Aguacatal)"`.

Matching strategy, tried in order and logged:

1. **Exact ID match** on `STOPID` (or any other field that looks ID-like
   and clears a coverage bar of ≥50%), with leading-zero/format
   normalization (`"01001"` == `"1001"`).
2. **Spatial nearest-neighbor** for anything not matched by ID — nearest
   ptosparadas point within `STOPS_ENRICH_MAX_DISTANCE_M` (default 30m)
   via haversine distance. Robust regardless of ID-scheme differences,
   since both datasets describe the same physical stops.

Run it between `download.py` and `fix.py`:

```bash
python download.py
python enrich_stops.py   # best-effort - safe to skip, prints why if it can't help
python fix.py
python validate.py
```

`run_all.py` and the GitHub Action already run it in the right order, and
treat it as non-fatal (a failure here just means `stops.txt` keeps the
placeholder-name behavior instead of losing the whole pipeline run).

`test_stops_enrich.py` covers ID matching (including leading-zero
normalization), the spatial fallback, an unmatchable outlier stop, the
no-name-column case, and — critically — the real `DIRECCION`/`COMPLEMENT`/
blank-`DESCRIP` schema shape, with fabricated data. If Metro Cali changes
these field names, `enrich_stops.py` prints the full discovered column
list and sample values on every run so you can see immediately if
detection needs adjusting (`NAME_HINTS_PRIMARY` / `NAME_HINTS_SECONDARY` /
`ID_HINTS` at the top of `stops_enrich.py`). A full per-stop audit trail
is written to `build/report/stop_enrichment.csv`.

## Step 1.6 — `enrich_routes.py` / `routes_enrich.py`: cross-referencing real route names

Metro Cali also publishes "rutas" (Rutas del MIO, confirmed live at
`services9.arcgis.com/.../services/rutas/FeatureServer/0`) — the GTFS
FeatureServer's `Lines` table has only `route_id` and `route_type`, no
names at all. This dataset fills that gap, the same
pure-logic/CLI-wrapper split as the stops enrichment:

- **`routes_enrich.py`** — pure matching logic, covered by
  `test_routes_enrich.py`.
- **`enrich_routes.py`** — thin CLI wrapper.

**Confirmed live fields**: `FID, RUTA, NOMBRE, DIA_TIPO, VARIANTE,
DIA_VARI, ID_SERVICI, SERVICIO, TIPOLOGIA, FECHA_IMPL, PSO, OBSERVACIO,
HABIL, SABADO, DOM_FEST, FRANJA, LONGITUD, FINALIZA, PSO_IMPL,
Shape__Length`, plus real `LineString`/`MultiLineString` route geometry.

- **`RUTA`** (e.g. `"A01A"`, `"A11B"`, `"A02"`) is a base route code plus
  an *optional* trailing letter for direction/variant — `A01A`/`A01B` are
  the two directions of route `A01`; `A02` has only one variant so carries
  no suffix. This matches Metro Cali's real, publicly-used route numbering
  (confirmed against `metrocali.gov.co/newmioapp` and public Metro Cali
  communications: routes are always `T##`/`P##`/`A##`-style codes).
- **`NOMBRE`** (e.g. `"ESTACIÓN SAN BOSCO - CAM - CENTRO"`) is populated
  on every row and becomes `route_long_name`.

### The ID scheme mismatch (confirmed on a live run) and the geometry fallback

A live run showed **0% ID-match coverage** — not a bug, a genuine finding:
our reconstructed `route_id` comes from the GTFS FeatureServer's
`Lines.GRouteID` field, which turned out to be a **plain internal
scheduling-system integer** (e.g. `"112"`), completely unrelated to the
real letter-coded route numbers `rutas` uses. There's no shared key
between the two ID spaces at all.

Since ID matching can't work here, `enrich_routes.py` automatically falls
back to **matching by real route geometry** — the same nearest-vertex
distance metric from `shape_geometry_validate.py`, just used here to
establish identity rather than to audit it:

1. For each `route_id`, pick a representative shape (the most-detailed
   shape used by any trip on that route) from our reconstructed
   `shapes.txt`.
2. Cheaply pre-filter `rutas` candidates by centroid distance (only
   compare geometries whose rough location is within 5km — skips the
   expensive full comparison for obviously-unrelated routes).
3. Among survivors, run the full nearest-vertex-distance comparison and
   keep the closest match — but only if it's within
   `ROUTE_MATCH_TRUST_THRESHOLD_M` (150m; more lenient than the 30m "OK"
   threshold in `shape_geometry_validate.py`, since this is now an
   identification mechanism rather than a "did we reproduce this exactly"
   QA check).
4. On a trusted geometry match, `route_long_name` gets the matched
   `NOMBRE`, **and `route_short_name` gets corrected from the meaningless
   internal integer to the real letter code** (`base_route_code()` of the
   matched `RUTA`) — so `route_id=112` ends up correctly labeled `A01`.

`test_routes_enrich.py` reproduces this exact scenario (integer `route_id`
vs. letter-coded `RUTA`, a real matching candidate plus a decoy far-away
route) and confirms both the correct match and that an untrustworthy match
(real candidate nearby, but too far off the actual path) is correctly
refused rather than guessed.

ID matching is kept as the first attempt (not removed) in case a future
data release restores a shared ID scheme — geometry matching only runs
when ID coverage doesn't clear 50%.

### Special-occasion route variants (CICLOVIA / DESVIO)

`rutas` also carries a `VARIANTE` column beyond `RUTA`/`NOMBRE`. Confirmed
values so far: `NORMAL` (the everyday route) and two special-occasion
types that can share the **exact same `RUTA` code** as the `NORMAL` row
while describing a different path:

- `CICLOVIA` — a detour that only operates on Sundays when Cali closes
  streets for ciclovía.
- `DESVIO` — an hour-of-day detour (the route takes a different path at
  certain hours).

(Related columns worth knowing about for future calendar work: `DIA_TIPO`
— `HABIL` = weekday Mon–Fri, `SABADO` = Saturday, `DOM_FEST` = Sunday/
public holiday, `SABADO_DOMINGO` = a combined Sat+Sun pattern — and
`HABIL`/`SABADO`/`DOM_FEST` columns giving the operating-hour window per
day type. Not currently used by the pipeline, since our `calendar.txt` is
built from the separate `Calendars`/`CalendarExceptions` tables on the
main GTFS FeatureServer — but a genuine opportunity for a future
cross-check between reconstructed `stop_times` and these published
operating windows.)

Because a `CICLOVIA`/`DESVIO` row can share a `RUTA` with the standing
route, **every matching function filters to `VARIANTE == NORMAL` first**
(`routes_enrich.filter_to_normal_variant`, applied inside both
`enrich_routes()` and `validate_routes_geometry.py`) — otherwise a
Sunday-only detour could get picked as "the route" for GTFS purposes, or
corrupt the shape QA check. Rows with no `VARIANTE` value at all are kept
(defensive: don't drop everything if the schema changes).

`test_routes_enrich.py`'s adversarial test (`test_ciclovia_variant_never
_wins_over_normal_route`) deliberately gives the `CICLOVIA` row a
*perfect* geometry match (0m, vs. ~22m for the real `NORMAL` row) to prove
the filter — not just distance ranking — is what keeps it from winning.

Run it alongside the stop enrichment, between `download.py` and `fix.py`
(it needs `shapes.txt`/`trips.txt` from `download.py` for the geometry
fallback):

```bash
python download.py
python enrich_stops.py
python enrich_routes.py   # best-effort - safe to skip
python fix.py
python validate.py
```

`run_all.py` and the GitHub Action run both enrichment steps in order and
treat both as non-fatal. A full per-route audit trail (including which
match method was used) is written to `build/report/route_enrichment.csv`.

## Step 3.5 — `shapes_from_rutas.py`: real alignments as shapes

`fix.py` only knows the stops, so its shapes are the stops joined by straight
lines. This stage replaces them with the real alignments (best-effort; if the
sources are unreachable the feed stays as it was).

**Sources.** Primary: the `rutas` ArcGIS layer (item
`b157f8746f0649339d3aba1d2dd0a3d5`, layer 0): one polyline per route variant
(`VARIANTE` Normal/Ciclovia/Desvio/Larga/Corta, `DIA_VARI`, operating hours in
`HABIL`/`SABADO`/`DOM_FEST`), both directions in one line, no direction field.
Second source, only for stop lists rutas cannot place: siur
(`servicios.siur.com.co/buscarutas/api/recorrido.php?linea=CODE`), which chains
the line's variants/directions and has no variant or hours information.

**Method.** Per distinct stop list (route x day type x direction) the stops are
laid in order along each candidate polyline (dynamic programming, monotonic,
candidates within 60 m, a few skips allowed). The variant with the fewest stops
more than 40 m off the line wins; ties go to the variant whose hours contain
the trips' departures (+/-15 min), then to Normal. The line is cut between the
first and last stop; unmatched end/mid stops are joined by straight pieces.
A stop list that fits no variant keeps its old shape (gate: matched share
>= max(50 %, min(5, n)) and mean distance <= 40 m). Variants are therefore
assigned per trip through `shape_id` - variant names are **not** put in trip
names.

`shape_id` = `{code}-{fid}-{first_stop}-{last_stop}-{n_stops}`. Output:
`build/report/shape_assignment.csv` (status/reason per stop list; siur-placed
lists have reason `siur fallback`). Tests: `test_shapes_from_rutas.py`.

MIO Cable (gondola, 4 stations) is not in rutas or usable in siur; its shape
comes from a static OpenStreetMap export (`data/miocable_osm.json`, Overpass
JSON of the `aerialway=gondola` way), used for both directions (reason
`osm static`). Refresh it by re-running the Overpass query for the gondola
way in Cali and replacing the file.

Known gaps: P14A and A21 keep their old shape for a few trips (36 in total);
a GraphHopper last-resort source is not built.

## Fares (`fares.py`)

The ArcGIS data has no fares, so `fix.py` writes `fare_attributes.txt` from
the constants in `fares.py` when the source has none: one fare `general`,
COP 3,500 per trip (in force since 2026-01-10 by district decree; Metro Cali
bulletin). Update `FARE_PRICE`/`FARE_VALID_FROM` when a new decree changes it.
Not from an official source (one secondary source, colombiamove.com guide,
2026): the same fare for every route including MIO Cable (so no
`fare_rules.txt`), unlimited transfers within 90 minutes of the first
validation (`transfer_duration` 5400), and `payment_method` 1 (card only, no
cash on board). Verify against Metro Cali when possible. Tests: `test_fares.py`.

## Variant report and feed guards

`variant_report.py` writes `build/report/variant_stop_patterns.csv`: per route,
day type and direction, the distinct stop lists with trip counts, departure
span, stops added/removed vs the dominant list and the share inside the
Ciclovia window (informational, never changes the feed). Guards against source
breakage: `schedule_reference.listado_problem` (live listadoRutas must cover
>= 80 % of the snapshot's route codes, else the snapshot is used),
`routes_from_codes` never lets a variant label end up in a long name, and
`validity_override` raises on service_ids it does not know unless
`VALIDITY_ALLOW_UNMAPPED=1`.

## Step 4 — `validate_routes_geometry.py`: does our reconstruction match reality?

This answers the same question as `enrich_stops.py`'s spatial fallback, but
for routes: not "does the ID match" (that's `routes_enrich.py`) but **"does
our reconstructed path actually trace the same real-world road as Metro
Cali's own official line?"** It's a geometric ground-truth check on the
whole reconstruction pipeline (join logic, stop sequencing, shape building
in `reconstruct.py`) — not spec validation, and genuinely independent of
everything else, since it compares against a separately-maintained dataset.

**Method**: for each of our reconstructed `shapes.txt` shapes, compare it
against every `rutas` direction/variant sharing that route's base code
(reusing `routes_enrich.build_route_variant_map`), using **mean
nearest-vertex distance** — for every point on our shape, the distance to
the closest point on the candidate line, averaged both directions. The
closest-matching variant wins. Classified `OK` (≤30m — normal GPS/digitizing
noise between two independent datasets), `WARN` (≤100m), `FAIL` (>100m —
worth investigating), or `NO_CANDIDATE` (route_id has no matching `rutas`
entry at all).

This is a real bug detector, not just a formality — verified in testing: a
shape deliberately built to match `A01A`'s real geometry scored `OK` at
~16m; a shape deliberately built as an unrelated line scored `FAIL` at
~53km. If your reconstruction has a join bug (wrong `LineVariantElements`
picked up, wrong `shape_id` assigned), this is what catches it.

Run after `fix.py` (it reads the *cleaned* `shapes.txt`/`trips.txt`):

```bash
python fix.py
python validate_routes_geometry.py   # informational, never blocks the pipeline
python validate.py
```

Non-fatal in CI too — it's purely diagnostic. Full per-shape results go to
`build/report/shape_geometry_validation.csv`; the console output also
prints the worst-scoring shapes so you don't have to open the CSV to spot
trouble. Covered by `test_shape_geometry_validate.py` (identical-line,
known-offset, best-candidate-selection, and full end-to-end cases).

## Requirements

```bash
pip install -r requirements.txt
```

Needs normal internet access to `arcgis.com` / `services*.arcgis.com`
(not needed for `fix.py` / `validate.py`, which run entirely offline).

## Usage

```bash
python run_all.py
```

or run stages individually:

```bash
python download.py       # -> build/gtfs_raw/*.txt
python enrich_stops.py   # -> patches stop_name into build/gtfs_raw/stops.txt (best-effort)
python enrich_routes.py  # -> patches route_long_name into build/gtfs_raw/routes.txt (best-effort)
python fix.py             # -> build/gtfs_clean/*.txt and build/gtfs.zip
python variant_report.py  # -> build/report/variant_stop_patterns.csv
python shapes_from_rutas.py  # -> real shapes from rutas/siur (best-effort)
python validate.py        # -> build/report/validation_report.txt
```

Final feed: **`build/gtfs.zip`**
Reports: `build/report/fix_report.txt`, `build/report/validation_report.txt`

## What each stage does

### 1. `download.py`
- Resolves the ArcGIS item -> underlying `FeatureServer` URL (falls back to
  the confirmed live URL in `gtfs_common.py` if item resolution fails).
- Fetches all 9 layers/tables by their known layer IDs (`gtfs_common.LAYER_IDS`).
- Extracts point geometry (`Stops`) and polyline geometry
  (`LineVariantElements`, used to build real `shapes.txt` with actual
  vertices and cumulative `shape_dist_traveled`).
- Hands everything to `reconstruct.py` to join into standard GTFS tables
  (see the schema explanation above).
- Auto-detects schedule alignment and time unit, prints diagnostics and a
  handful of fully-reconstructed sample trips for a sanity check.
- Writes raw `.txt` files to `build/gtfs_raw/`.

### 2. `fix.py`
Repairs the data-quality issues typical of ArcGIS-exported GTFS:
- Numeric IDs coming back as floats (`"1234.0"` → `"1234"`).
- Whitespace/encoding cleanup, forces UTF-8.
- Lat/lon out of range or swapped (auto-corrects obvious swaps, drops the
  rest, logs the difference).
- Date fields (epoch-millis, ISO, `DD/MM/YYYY`, etc.) → GTFS `YYYYMMDD`.
- Time fields → GTFS `H:MM:SS`/`HH:MM:SS` (allows times past 24:00:00 for
  post-midnight trips).
- Invalid/missing `route_type` → defaults to `3` (bus), since MIO is a
  bus/BRT system.
- Duplicate primary keys → keeps first, logs count.
- **Referential integrity**: drops `trips` pointing at unknown
  `route_id`/`service_id`, drops `stop_times` pointing at unknown
  `trip_id`/`stop_id`, drops trips left with zero stop_times, prunes
  `shapes.txt` points for shape_ids no trip uses.
- Sorts `stop_times.txt` by `(trip_id, stop_sequence)` and `shapes.txt` by
  `(shape_id, shape_pt_sequence)`.
- Flags (but does not fabricate) `calendar.txt` service spans shorter than
  7 days — the feed's own published terms of use require at least 7 days
  of validity, ideally 30.
- Synthesizes `feed_info.txt` if the source doesn't provide one.
- Zips everything at the **root** of the archive (no nested folder), as
  required by the GTFS spec.
- Writes `build/report/fix_report.txt` listing every change made.

### 3. `validate.py`
An independent, dependency-light checker (no assumptions carried over from
`fix.py`) that re-verifies the final `build/gtfs.zip`:
- Required files present (`agency`, `stops`, `routes`, `trips`,
  `stop_times`, and at least one of `calendar`/`calendar_dates`).
- Required fields non-empty.
- Primary-key uniqueness.
- Full foreign-key graph: `routes.agency_id`, `trips.route_id`,
  `trips.service_id`, `stop_times.trip_id`, `stop_times.stop_id`,
  `trips.shape_id`.
- Time format + per-trip `stop_sequence` monotonicity, every trip has ≥2
  stop_times.
- Date format + calendar-span warnings (7-day / 30-day thresholds).
- Coordinate range + a generous Cali bounding-box sanity check.
- `route_type` enum validity.

Writes `build/report/validation_report.txt` and exits with a clear
PASS/FAIL summary. **This is a fast first-pass check, not a replacement**
for the canonical validator — see below.

## Recommended second opinion: the canonical GTFS validator

For a fully spec-compliant, authoritative validation (the same one Google
and most transit tooling use), also run MobilityData's validator against
`build/gtfs.zip`:

```bash
# needs Java 17+
curl -L -o gtfs-validator-cli.jar \
  https://github.com/MobilityData/gtfs-validator/releases/latest/download/gtfs-validator-cli.jar
java -jar gtfs-validator-cli.jar --input build/gtfs.zip --output_base build/report/canonical
```

That produces an HTML/JSON report with the full official rule set
(notices, warnings, errors) — open `build/report/canonical/report.html`.

## If detection or a join looks wrong

- Re-run `python test_reconstruct.py` — if that fails, the join logic
  itself is broken and layer field names have probably changed upstream.
- If `test_reconstruct.py` passes but a live run's sample trips look wrong
  (nonsensical times, stops out of order), it's almost certainly the
  alignment/unit auto-detection guessing wrong on real data — check the
  `[diagnostic]` vote tallies `download.py` prints, and hard-pin
  `TIME_UNIT_OVERRIDE` / `SCHEDULE_ALIGNMENT_OVERRIDE` in `gtfs_common.py`
  accordingly.
- If Metro Cali changes the underlying schema (renames a field, adds a
  layer), update the corresponding `build_*` function in `reconstruct.py`
  and its test in `test_reconstruct.py` together.

## GitHub Actions

`.github/workflows/gtfs-pipeline.yml` automates the whole thing:

- **Triggers**: daily cron (`0 4 * * *` UTC — edit to taste) **and**
  manual `workflow_dispatch`.
- **Steps**: `download.py` → `fix.py` → downloads the latest
  [MobilityData `gtfs-validator-cli.jar`](https://github.com/MobilityData/gtfs-validator)
  → runs it against `build/gtfs.zip` → `check_validator_report.py` fails the
  job if any `ERROR`-severity notices are present.
- **On success**: copies the feed to `data/gtfs.zip` and the validator
  report to `data/validation/` and commits them straight to the repo (only
  if something actually changed — no empty commits). This uses the default
  `GITHUB_TOKEN`, so no extra secrets are needed; the workflow's
  `permissions: contents: write` is what allows the push.
- **On failure**: nothing is committed, and the full validator report is
  still uploaded as a workflow artifact (`gtfs-validation-report`) so you
  can inspect it from the Actions run.
- There's a commented-out `softprops/action-gh-release` step at the bottom
  for when you're ready to also publish GitHub Releases — just uncomment it.

To drop this into your existing repo:

```bash
cp -r gtfs_pipeline/*.py gtfs_pipeline/requirements.txt <your-repo>/gtfs_pipeline/
cp -r gtfs_pipeline/.github <your-repo>/
```

(or adjust `PIPELINE_DIR` / `OUTPUT_ZIP_PATH` / `OUTPUT_REPORT_DIR` at the
top of the workflow file if you'd rather use different paths.)

Note: this workflow deliberately does **not** run `validate.py` (our
custom quick checker) in CI — only the canonical MobilityData validator
gates the commit, per your call. `validate.py` is still there for fast
local iteration while you're debugging a layer-mapping issue, before
waiting on the Java-based canonical run.

## Notes on the source data

- Publisher: Metro Cali S.A. — sistemas@metrocali.gov.co
- License: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)
- Feed vigencia (validity): 2026
- The publisher explicitly states data must be valid ≥7 days, ideally
  covering ≥30 days of service — `fix.py`/`validate.py` check this.

## Real-time

Metrocali publishes no GTFS Realtime. Research on the Buscarutas API (bus
positions, arrivals): [docs/realtime.md](docs/realtime.md). The [27 December follow-up](docs/research/mio-realtime-crosswalk-2026-12-27.md) checks route-code mapping against the published release and documents unresolved trip identity.
