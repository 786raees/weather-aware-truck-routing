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

Place data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
(ODbL), served by [Geoapify](https://www.geoapify.com/).
