# Black Star · Plot Watch

Draw a parcel on a map and monitor it for changes in vegetation, burn area or built-up ground using Sentinel-2 imagery.

![Running Black Star · Plot Watch interface](docs/interface.webp)

## Run locally

Use Python 3.12. Create and activate a virtual environment in the repository folder.

```sh
python -m pip install -r requirements.txt
python run.py
```

Open [127.0.0.1:8090](http://127.0.0.1:8090/). Stop the server with Ctrl+C before starting another tool on this port. Keep the server on loopback.

## Using Plot Watch

Use the local reviewer key printed at startup to unlock saved plots. Click at least three corners and save a polygon of up to 25 km². From the same directory and environment, run `python scan.py` for each imagery check. Reload the page to inspect alerts.

## Data and limitations

The reviewer key changes each launch. Saved plots and imagery stay in `data/`. The map requests [OpenStreetMap](https://www.openstreetmap.org/copyright) tiles. Scans require network access, clear imagery and a seasonal baseline. Run scans manually. The local package does not schedule scans or send alerts. Includes [Leaflet](static/vendor/leaflet/LICENSE).

## Browser check

Reject anonymous access, unlock the session and save and retrieve a synthetic parcel. To run the included check, install the test dependencies in a clean environment after the steps above and stop the app first.

```sh
python -m pip install playwright
python -m playwright install chromium
python test_browser.py
```

[Black Star suite](https://github.com/kozimateo/blackstar) · [AGPL-3.0](LICENSE)
