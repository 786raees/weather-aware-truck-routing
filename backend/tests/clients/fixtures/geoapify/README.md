# Geoapify fixtures

Real responses from `GET https://api.geoapify.com/v1/geocode/autocomplete`, recorded
2026-12-06 with `format=json` and the filter and limit shown below. The files are
unmodified; the request URL (and its `apiKey`) is not part of a response. The client now
sends `filter=countrycode:us&limit=8` ("us, 8"); files marked "lower-48, 5" were recorded
with the earlier `countrycode:us|rect:…&limit=5`, which only narrowed the same answers.

| File | `text` | filter, limit | Why |
|---|---|---|---|
| `honolulu.json` | `honolulu` | us, 8 | four Hawaii results and Honolulu, NC: the lower-48 one is kept |
| `kaneohe.json` | `kaneohe` | us, 8 | Hawaii only: no results |
| `anchorage.json` | `anchorage` | us, 8 | Alaska dropped, Anchorage, KY kept |
| `dallas.json`, `boise.json` | the city | us, 8 | a city and the county of the same name (`name` "Dallas", `address_line1` "Dallas County") |
| `100_main_st.json` | `100 main st` | us, 8 | 8 street addresses (one without a city); 5 distinct ones kept |
| `dall.json` | `dall` | lower-48, 5 | Dallas, TX first |
| `chicago.json`, `denver.json`, `phoenix.json`, `el_paso.json` | the city | lower-48, 5 | timezones (Phoenix: no DST; El Paso: Mountain, unlike the rest of Texas) |
| `toronto.json` | `toronto` | none, 5 | Canadian results inside the lower-48 rectangle mixed with Toronto, IA and KS |
| `boston_tx.json`, `tijuana.json`, `1600_pennsylvania.json` | `boston tx`, `tijuana`, `1600 pennsylvania` | lower-48, 5 | labels: `formatted` names the enclosing town ("Boston, New Boston, TX") or hides the place ("San Diego, CA" for Tijuana River Valley); points of interest; street addresses |
| `brooklyn.json` | `brooklyn` | lower-48, 5 | a suburb whose `name` is its parent city ("New York"); the same Ohio and Connecticut towns twice at identical coordinates |
| `walmart_dallas.json` | `walmart dallas` | lower-48, 5 | points of interest that share a name and a city |
| `new_york.json`, `texas.json`, `washington.json`, `nevada.json` | the state | lower-48, 5 | a whole state comes back as one `result_type: state` result |
| `new_york__city.json`, `texas__city.json`, `washington__city.json`, `nevada__city.json` | the state | lower-48, 5, plus `type=city` | the follow-up call that finds New York City, Texas City, Washington, DC |
| `new_mexico.json`, `new_mexico__city.json` | `new mexico` | us, 8 (and `type=city`) | the state alone, and a city call that finds only "New, KY" |
| `west_virginia.json`, `west_virginia__city.json` | `west virginia` | us, 8 (and `type=city`) | the state alone; the city call finds Detroit's West Virginia Park, a suburb whose `suburb` is "New Center" |
| `new_mex.json`, `north_caro.json`, `west_virg.json` | the partial name | us, 8 | a partly typed state name: the state with points of interest, or streets only |

Place data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
(ODbL), served by [Geoapify](https://www.geoapify.com/).
