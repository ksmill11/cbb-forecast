"""City coordinates and elevation for travel features. Run once, and again for new cities.

Coordinates and time zones: GeoNames (CC BY 4.0) through the `geonamescache` package.
Elevation: AWS Terrain Tiles, a public dataset (https://registry.opendata.aws/terrain-tiles/).
"""

from __future__ import annotations

import io
import math
import re

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.sources.base import Source

TILES = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"
ZOOM = 11


class Terrain(Source):
    name = "terrain"
    min_interval = 0.05

    def elevation(self, latitude: float, longitude: float) -> float:
        from PIL import Image

        n = 2**ZOOM
        x = (longitude + 180) / 360 * n
        y = (1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2 * n
        tile = self.download(TILES.format(z=ZOOM, x=int(x), y=int(y)),
                             f"{ZOOM}_{int(x)}_{int(y)}.png")
        pixels = np.asarray(Image.open(io.BytesIO(tile.path.read_bytes())).convert("RGB"))
        red, green, blue = pixels[int(y % 1 * 256), int(x % 1 * 256)].astype(float)
        return red * 256 + green + blue / 256 - 32768


# Campuses that GeoNames lists under a neighbouring or differently spelled place.
SAME_AS = {
    ("University Park", "PA"): ("State College", "PA"),
    ("Villanova", "PA"): ("Bryn Mawr", "PA"),
    ("Rosemont", "PA"): ("Bryn Mawr", "PA"),
    ("Moon Township", "PA"): ("Coraopolis", "PA"),
    ("Normal", "AL"): ("Huntsville", "AL"),
    ("Lorman", "MS"): ("Port Gibson", "MS"),
    ("South Easton", "MA"): ("Brockton", "MA"),
    ("Lake Buena Vista", "FL"): ("Bay Lake", "FL"),
    ("Wilkes Barre Township", "PA"): ("Wilkes-Barre", "PA"),
    ("Pearl Harbor", "HI"): ("Honolulu", "HI"),
    ("Maui", "HI"): ("Lahaina", "HI"),
}


def _key(name: str) -> str:
    name = name.lower().replace("saint ", "st ").replace("st. ", "st ")
    return re.sub(r"[^a-z]", "", name)


def build_places(games: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Look up every US city that has hosted a game. Returns the table and the names not found."""
    import geonamescache

    lookup: dict[tuple[str, str], dict] = {}
    cache = geonamescache.GeonamesCache(min_city_population=500)
    for city in sorted(cache.get_cities().values(), key=lambda c: c["population"]):
        if city["countrycode"] == "US":
            for name in [*city["alternatenames"], city["name"]]:
                if _key(name):
                    lookup[(_key(name), city["admin1code"])] = city
    terrain = Terrain()
    rows, missing = [], []
    cities = games[["venue_city", "venue_state"]].dropna().drop_duplicates()
    for name, state in sorted(cities.itertuples(index=False, name=None)):
        listed, listed_state = SAME_AS.get((name, state), (name, state))
        found = lookup.get((_key(listed), listed_state))
        if not found:
            missing.append(f"{name}, {state}")
            continue
        rows.append({
            "city": name, "state": state, "latitude": round(found["latitude"], 4),
            "longitude": round(found["longitude"], 4), "timezone": found["timezone"],
            "elevation_m": round(terrain.elevation(found["latitude"], found["longitude"])),
        })
    return pd.DataFrame(rows), missing


def home_cities(games: pd.DataFrame) -> pd.DataFrame:
    """Each team's usual home city: where it has hosted most often."""
    home = games[~games["neutral"] & games["home_d1"]]
    counts = home.groupby(["home_id", "venue_city", "venue_state"], dropna=True).size()
    top = counts.sort_values(ascending=False).reset_index().drop_duplicates("home_id")
    return top.rename(columns={"home_id": "team_id", "venue_city": "city",
                               "venue_state": "state"})[["team_id", "city", "state"]
                                                        ].sort_values("team_id")


def write_places(games: pd.DataFrame) -> list[str]:
    places, missing = build_places(games)
    places.to_csv(config.REFERENCE / "places.csv", index=False)
    home_cities(games).to_csv(config.REFERENCE / "home_cities.csv", index=False)
    return missing
