# Geoapify fixtures

Real responses from `GET https://api.geoapify.com/v1/geocode/autocomplete`, recorded
2026-12-06 with `limit=5&format=json` and the filter shown below. The files are unmodified;
the request URL (and its `apiKey`) is not part of a response.

| File | `text` | `filter` | Why |
|---|---|---|---|
| `dall.json` | `dall` | lower-48 (the one `truckwx/clients/geoapify.py` sends) | Dallas, TX first |
| `chicago.json`, `denver.json`, `phoenix.json`, `el_paso.json` | the city | lower-48 | timezones (Phoenix: no DST; El Paso: Mountain, unlike the rest of Texas) |
| `honolulu.json` | `honolulu` | `countrycode:us` only | US results outside the lower 48, to prove the client drops them |
| `toronto.json` | `toronto` | none | Canadian results inside the lower-48 rectangle mixed with Toronto, IA and KS |
| `boston_tx.json`, `tijuana.json`, `1600_pennsylvania.json` | `boston tx`, `tijuana`, `1600 pennsylvania` | lower-48 | labels: `formatted` names the enclosing town ("Boston, New Boston, TX") or hides the place ("San Diego, CA" for Tijuana River Valley); points of interest; street addresses |
| `brooklyn.json` | `brooklyn` | lower-48 | a suburb whose `name` is its parent city ("New York"); the same Ohio and Connecticut towns twice at identical coordinates |
| `walmart_dallas.json` | `walmart dallas` | lower-48 | points of interest that share a name and a city |
| `new_york.json`, `texas.json`, `washington.json`, `nevada.json` | the state | lower-48 | a whole state comes back as one `result_type: state` result |
| `new_york__city.json`, `texas__city.json`, `washington__city.json`, `nevada__city.json` | the state | lower-48, plus `type=city` | the follow-up call that finds New York City, Texas City, Washington, DC |

Place data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
(ODbL), served by [Geoapify](https://www.geoapify.com/).
