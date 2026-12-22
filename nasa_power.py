# -*- coding: utf-8 -*-
"""NASA POWER hourly resource data (free, no key) with a local JSON cache.

Parameters pulled (community=RE, time-standard=UTC):
    ALLSKY_SFC_SW_DWN  all-sky global horizontal irradiance, Wh/m2 per hour (= mean W/m2)
    WS50M, WS10M       wind speed at 50 m / 10 m, m/s   (MERRA-2 reanalysis)
    T2M                air temperature at 2 m, degC

Source: NASA Langley Research Center POWER Project, https://power.larc.nasa.gov/
(API v2, hourly endpoint). Cite as: NASA POWER Project (2024), Prediction Of Worldwide
Energy Resources, data accessed <date of cache file>.

    python nasa_power.py            # fetch/cache the default years for all sites
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "data", "nasa_power")
PARAMS = ["ALLSKY_SFC_SW_DWN", "WS50M", "WS10M", "T2M"]
URL = ("https://power.larc.nasa.gov/api/temporal/hourly/point?parameters={p}&community=RE"
       "&longitude={lon}&latitude={lat}&start={y}0101&end={y}1231&format=JSON&time-standard=UTC")
DEFAULT_YEARS = [2019, 2020, 2021, 2022, 2023]


def _cache_path(lat, lon, year):
    return os.path.join(CACHE, f"{lat:.4f}_{lon:.4f}_{year}.json")


def fetch(lat, lon, year, force=False):
    """Download one site-year to the cache (network). Returns the cache path."""
    import requests  # only needed when fetching
    path = _cache_path(lat, lon, year)
    if os.path.exists(path) and not force:
        return path
    os.makedirs(CACHE, exist_ok=True)
    url = URL.format(p=",".join(PARAMS), lat=lat, lon=lon, y=year)
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=120)
            r.raise_for_status()
            js = r.json()
            break
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    par = js["properties"]["parameter"]
    keys = sorted(par[PARAMS[0]].keys())          # YYYYMMDDHH
    out = {"source": "NASA POWER hourly API v2, community=RE, time-standard=UTC",
           "url": url, "retrieved": time.strftime("%Y-%m-%d"),
           "lat": lat, "lon": lon, "year": year, "timestamps": keys,
           "fill_value": js.get("header", {}).get("fill_value", -999)}
    for p in PARAMS:
        out[p] = [par[p][k] for k in keys]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return path


def load(lat, lon, year, allow_fetch=True):
    """Return dict of numpy arrays (8760 h; Feb 29 dropped in leap years) + metadata."""
    path = _cache_path(lat, lon, year)
    if not os.path.exists(path):
        if not allow_fetch:
            raise FileNotFoundError(f"no cached NASA POWER data for {lat},{lon},{year}")
        fetch(lat, lon, year)
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    ts = raw["timestamps"]
    keep = [i for i, t in enumerate(ts) if t[4:8] != "0229"]
    fill = raw.get("fill_value", -999)
    d = {"lat": raw["lat"], "lon": raw["lon"], "year": raw["year"],
         "retrieved": raw.get("retrieved"), "source": raw["source"]}
    for p in PARAMS:
        a = np.array([raw[p][i] for i in keep], dtype=float)
        bad = (a <= fill + 1e-6) | ~np.isfinite(a)
        if bad.any():   # linear gap-fill over missing hours
            idx = np.arange(a.size)
            a[bad] = np.interp(idx[bad], idx[~bad], a[~bad])
        d[p] = a
    d["month"] = np.array([int(ts[i][4:6]) - 1 for i in keep])
    d["hour_utc"] = np.array([int(ts[i][8:10]) for i in keep])
    d["doy"] = np.array([_doy(ts[i]) for i in keep])
    if d["ALLSKY_SFC_SW_DWN"].size != 8760:
        raise ValueError(f"expected 8760 h, got {d['ALLSKY_SFC_SW_DWN'].size}")
    return d


def _doy(t):
    import datetime as dt
    return dt.date(int(t[:4]), int(t[4:6]), int(t[6:8])).timetuple().tm_yday


if __name__ == "__main__":
    with open(os.path.join(HERE, "sites.json"), encoding="utf-8") as f:
        sites = json.load(f)["sites"]
    for name, s in sites.items():
        for y in DEFAULT_YEARS:
            p = fetch(s["lat"], s["lon"], y)
            print(name, y, os.path.basename(p))
