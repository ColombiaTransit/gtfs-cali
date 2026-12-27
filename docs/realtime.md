# Real-time data of the MIO

**27 December follow-up:** [published-release crosswalk and trip diagnostics](research/mio-realtime-crosswalk-2026-12-27.md). The route-name discrepancy below was measured against the older repository ZIP: the current release matches all 91 official catalog codes uniquely; all 40 printed historical unmatched examples now resolve. The full in-service set, measurement freshness, exact trip identity, stop sequence and redistribution permission remain unverified. Historical findings below refer to the 26 December probe.

Status 26 December 2026: researched, not in use. Metrocali publishes no
GTFS Realtime. The public web app *Buscarutas MIO Cali* has an open JSON API
with bus positions and arrival predictions. A converter to GTFS-RT is possible,
but first we need permission and a solution for the route names (see "Open").

## Sources looked at

| Source | What | Usable |
|---|---|---|
| Metrocali open data | static only (CC BY 4.0); no vehicle positions as open data | no |
| Google Maps, Moovit, Transit, Apple Maps (since June 2025) | real-time arrivals, fed privately by Metrocali | no |
| MIO App (Android `co.gov.metrocalitransporte.mio_app`, iOS id1437647799) | app by Metrocali | not examined (the web app below gives the same) |
| `metrocali.gov.co/newmioapp/.../luminosV2.php` | stop information, already used by `scripts/fetch_metro_cali_stop_info.py` | static |
| **Buscarutas MIO Cali** `https://servicios.siur.com.co/buscarutas/` | web app by UTRYT (the MIO fare and fleet-control operator): buses on the map, arrivals per stop | **yes, technically** |
| ParadaMIO `https://servicios.siur.com.co/ParadaMIO/planea/` | old trip planner page (photon + a link to Google Maps) | no |

## Buscarutas API

The app (`buscarutas/dist/js/app.min.js?v=17`) calls relative paths under
`https://servicios.siur.com.co/buscarutas/api/`. Measured from GitHub Actions
(US) on Saturday 26 December 2026 around 07:30 Cali time:

| Endpoint | Answer | Size |
|---|---|---|
| `lineas_en_servicio.php` | list of line names in service (85) | 0.5 kB |
| `buses_en_servicio.php` | list of bus numbers in service (~400) | 3 kB |
| `buses.php?linea=E21` | per bus: `numeroBus`, `latitud`, `longitud`, `tarea`, `viaje`, `nombreLinea`, `paradaInicial`, `paradaFinal` | 2–4 kB |
| `bus.php?numeroBus=21044` | the same for one bus | 0.2 kB |
| `paradas.php?linea=E21` | stops of the line: `id`, `nombre`, `latitud`, `longitud` | 3–5 kB |
| `recorrido.php?linea=E21` | line shape as points | 80 kB |
| `buses_proximos_a_llegar.php?parada=500800` | next buses at a stop: `nombreLinea`, `nombreDestino`, `cuentaRegresiva` (text: "Llegó", "4 min", "08:24 min"), `numeroDeBus` | 0.3–0.6 kB |
| `paradas_con_buses_proximos_a_llegar.php?latitud=…&longitud=…&radio=500` | stops near a point, each with up to 5 buses: `nombreLinea`, `nombreDestino`, `tiempoEstimadoDeSalida` (epoch ms, UTC), `vehiculoId` | 3–13 kB |
| `accesibilidad.php?buses=21044,…` | per bus `acc` (wheelchair) and `wifi`, 0/1 | tiny |

- No key, no cookie. `Access-Control-Allow-Origin: *`, no cache headers,
  ~200 ms per call. robots.txt allows everything.
- **Positions** change every 10–20 s per bus (8 polls at 5 s: 3–10 of the 21
  E21 buses moved each time).
- **Predictions** have absolute times. The nearby call is capped at about
  17–20 stops whatever the radius (500 m, 3 km and 30 km give the same), so a
  full city snapshot would need one call per stop (~2,100): not practical.
  Predictions are useful per stop, not as a full TripUpdates feed.
- **Reachable from the Netherlands** (checked 26 December 2026 from our
  server): a converter can run on our own server, no relay needed (unlike
  TransMilenio).

## Ids versus our GTFS

Probe: workflow *Probe MIO realtime sources (research)*
(`.github/workflows/probe-mio-realtime.yml`, scripts `probe_mio_realtime.py`
and `probe_mio_api.py`, start by hand; pass `--gtfs /path/to/published/gtfs.zip` for a local probe).

| What | Result |
|---|---|
| stop ids (`paradas.php`, nearby call) | 100 % equal to our `stop_id` (E21 40/40, T31 55/55, nearby 23/23) |
| line names | only 20 of 85 equal to our `route_short_name`. The API has the variants (`A12A`, `A12B`, `P21A`, `P21E`, `E21`, `E37`…); our GTFS has 81 routes with base names (`A12`, `P21`) and numeric codes (`131`, `2213`…) |
| bus numbers | `numeroBus` in positions (e.g. `21044`) is not the same id as `vehiculoId`/`numeroDeBus` in predictions (e.g. `1020001`; one value can appear twice on one line at different times, so it looks like a run or task id, not a vehicle) |
| trips | the API has no trip_id. Matching would use line + `paradaInicial`/`paradaFinal` + time; `tarea`/`viaje` look like the operator's duty and trip number |

## What a converter could do

- **VehiclePositions**: every 20–30 s, `lineas_en_servicio.php` plus one
  `buses.php?linea=` per line (~85 calls, ~300 kB per round, roughly
  ~25 GB/month incoming at 30 s; the GTFS-RT output for ~400 buses is
  ~25 kB per round, ~2 GB/month). With
  `route_id` only (no trip) OTP does nothing with it, but the UI could show the
  buses on the map.
- **TripUpdates**: needs trip matching (route name variants first) and
  predictions per stop. Only realistic for a limited set of stops, or if
  UTRYT/Metrocali gives a full feed.

## Open

1. **Permission.** The API is public but undocumented and runs on UTRYT's
   server. Ask Metrocali/UTRYT before a converter polls it, and whether they
   can give GTFS-RT directly (they already feed Google and Moovit).
2. **Route names.** Our GTFS (from Metrocali's ArcGIS) has base routes; the
   service runs variants. Check whether the variants should become separate
   routes, or map variant → base route.
3. Find out what `vehiculoId`, `tarea` and `viaje` mean, and whether they link
   positions to predictions.
