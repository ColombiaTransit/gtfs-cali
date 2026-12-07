# TODO

## MIO-terminals: overstappen tussen perrons werken niet in OTP

**Gevonden 7 december 2026** bij het nakijken van OTP's data-importrapport (`StopNotLinkedForTransfers`, otp-docker, graph `20261207T095551Z`).

OTP berekent bij het bouwen van de graph loopoverstappen tussen haltes over het OSM-stratennet. Bij de MIO-terminals hieronder liggen perrons van verschillende lijnen op 0–40 m van elkaar, maar OTP vindt geen enkele looproute: de halte ligt in OSM aan de busbaan (`highway=service` + `access=no` + `bus=designated`) of aan een los stuk voetpad dat niet aan het stratennet vastzit. Gevolg: **overstappen tussen lijnen op deze terminals kan niet**, reisadviezen maken omwegen of vinden niets.

| stop_id | Halte | Coördinaat | Dichtstbijzijnde halte met andere lijnen | Dichtstbijzijnde OSM-weg |
|---|---|---|---|---|
| `500106` | Menga B3 | 3.489532, -76.508614 | Menga A4 (8 m) | way/250067084 `highway=service` `access=no` `bus=designated` (5 m) |
| `500111` | Menga A4 | 3.489622, -76.508507 | Menga B3 (8 m) | way/250067084 `highway=service` `access=no` `bus=designated` (8 m) |
| `500102` | Menga C3 | 3.489074, -76.508334 | Menga C4 (39 m) | way/250067084 `highway=service` `access=no` `bus=designated` (6 m) |
| `500159` | Andrés Sanín E2 | 3.443387, -76.483024 | Andrés Sanín D3 (7 m) | way/185542311 `highway=service` `access=no` `bus=designated` (2 m) |
| `500155` | Andrés Sanín C4 | 3.443822, -76.483314 | Andrés Sanín B3 (0 m) | way/185542320 `highway=service` `access=no` `bus=designated` (2 m) |
| `504009` | Paso del Comercio A2 | 3.490396, -76.491949 | Paso del Comercio A2 (12 m) | way/446210452 `highway=service` `access=no` `bus=designated` (7 m) |
| `504010` | Paso del Comercio A3 | 3.490048, -76.492376 | Paso del Comercio C6 (13 m) | way/446210452 `highway=service` `access=no` `bus=designated` (8 m) |
| `504006` | Paso del Comercio C6 | 3.490060, -76.492554 | Paso del Comercio A3 (13 m) | way/1299638875 `highway=service` `access=no` `bus=designated` (6 m) |
| `504004` | Paso del Comercio C4 | 3.490292, -76.492275 | Paso del Comercio C4 (16 m) | way/446210452 `highway=service` `access=no` `bus=designated` (7 m) |
| `504061` | Parada 504061 | 3.398587, -76.523338 | Cl 25 entre Kr 66 y 65 (136 m) | way/1005424258 `highway=service` `access=no` `bus=designated` (4 m) |
| `503009` | Calipso B6 | 3.427722, -76.499449 | Calipso B5 (40 m) | way/1096793891 `highway=footway`, los stuk (6 m) |
| `503010` | Calipso A1 | 3.427797, -76.499519 | Calipso A2 (41 m) | way/1096793891 `highway=footway`, los stuk (5 m) |
| `504108` | Aguablanca B4 | 3.414299, -76.481506 | Aguablanca C7 (16 m) | way/1005679358 `highway=service` `access=no` `bus=designated` (4 m) |
| `504118` | Aguablanca C9 | 3.414340, -76.481876 | Aguablanca B5 (15 m) | way/1299670400 `highway=service` `access=no` `bus=designated` (10 m) |
| `502309` | Universidades D3 | 3.366341, -76.527990 | Universidades D4 (17 m) | way/889421264 `highway=service` `access=no` `bus=designated` (3 m) |
| `502311` | Universidades D5 | 3.366231, -76.527706 | Universidades D4 (16 m) | way/889421264 `highway=service` `access=no` `bus=designated` (2 m) |
| `502303` | Universidades B2 | 3.367178, -76.529276 | Universidades B1 (36 m) | way/410591667 `highway=service` `access=no` `bus=designated` (4 m) |
| `502315` | Universidades D4 | 3.366280, -76.527846 | Universidades D5 (16 m) | way/889421264 `highway=service` `access=no` `bus=designated` (3 m) |

Het rapport toonde 1.000 van 1.256 meldingen; na de volgende graph (otp-docker `maxDataImportIssuesPerType: 5000`) kunnen er nog terminals bijkomen.

### Oplossingen

- [ ] **B (voorkeur): stations met pathways in de feed.** Per MIO-terminal een `parent_station` (`location_type=1`), de perrons als kinderen, een ingang aan de straat (`location_type=2`) en `pathways.txt` tussen perrons en ingang (zoals de vliegvelden in `Gtfs-colombia-flights`). Dan werkt overstappen los van OSM. Ingangen op een loopbare weg zetten (voetgangersbrug of voetpad van de terminal), niet op de busbaan. Eerst de zes terminals hierboven; daarna nagaan welke andere MIO-terminals en -stations hetzelfde hebben.
- [ ] A (ook goed, voor iedereen): in OSM de perrons van de terminals koppelen aan het voetpad / de voetgangersbrug, zodat OTP er na een nieuwe OSM-extract vanzelf overheen kan lopen.
- [ ] C (lapmiddel, liever niet): coördinaten van de haltes een paar meter naar het voetpad schuiven.

### Controleren

- In OTP: `{ stop(id:"cali:500106"){ transfers { distance stop { gtfsId name } } } }` op `https://apiv2.colombiatransit.co/api/otp/gtfs/v1` moet na de oplossing de andere perrons van Menga geven (nu leeg).
- Data-importrapport van de volgende graph: geen `StopNotLinkedForTransfers` meer voor deze `cali:`-haltes.
