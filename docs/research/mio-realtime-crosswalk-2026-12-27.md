# MIO realtime follow-up: published GTFS crosswalk

Date: 2026-12-27. Scope: the existing [SIUR realtime research](../realtime.md),
published MIO GTFS, Metro Cali route catalog. **Route-code identification is
substantially improved using the actual release; operational vehicle positions
were confirmed in the earlier daytime probe, but trip identity remains
unresolved.** No production adapter, publication, scheduler or continuous
polling enabled.

## 1. Correct static reference

The [December 26 probe workflow run](https://github.com/ColombiaTransit/gtfs-cali/actions/runs/51948181262)
checked the older `data/gtfs.zip` in the repository: 81 distinct route
names, with 21 of 86 in-service line labels matching in that run (other
runs/samples gave 20 of 85). The current pipeline already decodes internal
GRouteID values; see `gtfs_pipeline/route_codes.py`. The current release
must be the reference, not the legacy cached ZIP. This PR changes the
manual probe to require an explicit GTFS path and downloads the current
release when manually dispatched. Nothing is scheduled by this change.

Verified [latest release asset](https://github.com/ColombiaTransit/gtfs-cali/releases/tag/latest),
downloaded 2026-12-27, asset ID 945958998 (uploaded 2026-12-26 11:00 UTC):
8,207,070 bytes; digest
`98fe96556f0300da7861f6f242eb4c9699d240a5427b40608231044cb649eab5`.
Digest agrees with the release asset metadata. Feed version 20261226,
valid 2026-12-26 through 2027-06-27: 94 routes, 2,107 stops, 60,248 trips.
These are static scheduled trips, not the number of vehicles.

## 2. Route mapping

The live official catalog
`https://metrocali.gov.co/newmioapp/mioapp/views/rutas/api/listadoRutas.php`
returned HTTP 200: 116 variant/schedule rows, 91 unique route codes, same
code inventory as the frozen 2026-11-17 snapshot. All 91 codes match
exactly one route_short_name and hence one route_id in the published
GTFS. The three release-only codes are A01B, A73 and MIOCABLE; do not
assume those appear in the SIUR feed. The previous probe's printed list
of 40 unmatched code examples now all match directly; the historical
script truncated its unmatched list, so this is not a full verification
of all 86 live line labels. Today's overnight SIUR in-service list was
empty. No base-code fallback, suffix stripping or route merging is needed
for the 91 catalog codes. Match exact uniquely mapped code and reject
unlisted/ambiguous labels.

| SIUR / public route code | Current static route_id |
| --- | --- |
| T31 | 131 |
| E21 | 421 |
| A12A | 3121 |
| A12B | 3122 |
| P21A | 2211 |
| P21E | 2215 |
| A01A | 3011 |

See the [complete aggregate crosswalk](mio-crosswalk-2026-12-27.json).
Preserve variant identities (P21A vs P21E, for example). Road detours
and day variants may still share public codes: route mapping does not
establish the active shape, direction or trip instance.

## 3. Bounded endpoint follow-up

[HTTP results](mio-http-2026-12-27.json). Five unauthenticated GETs against
known public SIUR rider endpoints at approximately 04:25 COT on Sunday.
No passenger coordinates used (the nearby coordinates are the public
city-center example from the historical probe).

| Endpoint | Current result |
| --- | --- |
| lineas_en_servicio.php | 200, empty list |
| buses_en_servicio.php | 200, empty list |
| buses.php?linea=E21 | 200, empty list |
| paradas.php?linea=E21 | 200, 40 stop records |
| paradas_con_buses_proximos_a_llegar.php (example radius 500 m) | 200, empty list |

No active service verified in this overnight sample. This does not
contradict the Saturday daytime capture from run 51948181262, in which
E21 returned 21 bus records and changing positions across eight polls,
and stop predictions were populated. The historical probe's timestamp
is an output/log time, not necessarily a device measurement timestamp.
No confirmed GPS fix timestamp was present in the displayed position
schema. A converter must not represent fetch time as measurement time;
request timestamp/freshness semantics from the provider.

## 4. Stop matching: inventory versus route membership

All 40 distinct SIUR E21 stop IDs occur in the released GTFS stop inventory;
only 38 of the 40 occur on at least one E21 static trip. The GTFS E21
union has 40 stops. Thus inventory-level 100% matching is not sufficient
to establish route/stop-sequence membership. Validate active variant,
platform and stop sequence before using predictions for a trip.
No stop/shape corrections were made; investigate the two discrepancies
with the operator and variant/service day evidence.

## 5. Historical trip ID diagnostic

Six vehicle payload examples (three E21, three T31) printed by the
December 26 workflow were inspected locally. No raw bus identifiers,
GPS coordinates or duty values are added to this PR. The comparison
uses Saturday 2026-12-26 and nominal log time 07:32:50 COT; actual sample
time may precede the buffered log output. This is diagnostic only.

- The twelve paradaInicial/paradaFinal values are text platform labels
  rather than GTFS stop IDs. An exact endpoint ID join is not available.
- For each example, match its explicit route code to static route_id,
  active calendar service for the date, and exact ordered first/last
  stop names in stop_times. A secondary diagnostic strips only a terminal
  platform suffix (letter and digit) from both sides to compare station
  names. This is not a safe platform assignment.
- Count candidate trips whose scheduled first departure and final arrival
  enclose the nominal log time. Count exact ordered pairs of tarea/viaje
  matched to the two interior numeric tokens of the static trip_id. No
  claim that these fields are semantically identical; this is a test of
  a simple direct mapping.
- Results are reported as ranges across the three examples per line.

| Line (samples) | Exact platform endpoint candidates | Station endpoint candidates | Station candidates in time window | Exact task/trip token pair matches |
| --- | ---: | ---: | ---: | ---: |
| E21 (3) | 0 | 153–154 | 11 | 0 |
| T31 (3) | 0 | 122–123 | 8–9 | 0 |

All six examples have multiple station/time candidates and no exact
platform endpoint trip; simple route/station/time matching would fabricate
the trip_id. The direct task/trip-token approach fails on all six examples.
This does not rule out an authoritative assignment table, a relationship
between operator task/viaje and schedule identifiers, or calibrated
map-matching over time; none is verified here.

The prediction identifier vehiculoId/numeroDeBus and position numeroBus
remain unlinked (see previous research). The two schemas may represent
different concepts. Obtain a cross-reference before attributing arrivals
to tracked vehicles. Nearby predictions contain absolute UTC epoch-ms
times according to the historical probe; per-stop countdown text alone
is not sufficient to create reliable arrival times. Do not query every
stop continuously to emulate a citywide feed.

## 6. GTFS-RT decision

| Component | Status |
| --- | --- |
| VehiclePositions | Direct route mapping prepared and prior daytime telemetry verified; trip identity and measurement freshness unresolved |
| TripUpdates | Predicted arrivals exist, but vehicle/run identity and correct static trip/stop sequence not verified |
| ServiceAlerts | No verified structured live alert endpoint in the examined public sources |
| Native GTFS Realtime | Not found publicly; ask Metro Cali/UTRYT whether GTFS-RT is available to partners |

A route-only VehiclePosition can be useful on a map, but router integration
depends on authenticated/authorized data rights and actual trip association.
Use a valid optional TripDescriptor only when appropriate, not a guessed
trip ID. Do not use the six historical samples as a production dataset.
Confirm API terms, permitted reuse and polling, stable public vehicle IDs,
GPS timestamp, journey identifier mapping, and a scalable prediction/alert
feed, ideally native GTFS-RT. Consult Metro Cali at its published feed
contact sistemas@metrocali.gov.co and the SIUR operator. No outreach sent.

Public app context: [MIO App listing](https://play.google.com/store/apps/details?id=co.gov.metrocalitransporte.mio_app)
(updated August 2026 per listing); [Metro Cali 2023 report p.32](https://archivo.metrocali.gov.co/wp-content/uploads/2024/01/Informe-Metro-Cali-S.A-dic-2023.pdf#page=32)
illustrates the real-time route map. No MIO APK was located in the user's
saved files and no binary audit of the Android app was conducted. The web
API is separately verified by the earlier probe. The public route label
crosswalk does not establish a native official realtime feed or guarantee
that all live variant names occur in the catalog.

## 7. Offline reproduction

Use separately authorized local captures of the official catalog JSON,
the repository snapshot, public E21 stop JSON, release ZIP, and optionally
the historical workflow log:

```sh
python scripts/audit_mio_realtime_crosswalk.py \
  --gtfs /path/to/gtfs.zip \
  --catalog /path/to/listado-live.json \
  --snapshot gtfs_pipeline/data/listado_rutas_snapshot_2026-11-17.json \
  --e21-stops /path/to/paradas_E21.json \
  --historical-log /path/to/probe-job.log
python -m unittest discover -s scripts -p test_audit_mio_realtime_crosswalk.py -v
```

The audit emits aggregate results and explicit route codes only. The optional
historical log is read locally; it is not redistributed. The nominal date
and time can be overridden with --day/--time. Five local unit tests passed;
no static GTFS tables, production pipeline or release content changed.
