# -*- coding: utf-8 -*-
"""Global Wind Atlas (GWA 3, DTU/World Bank) mean wind speed at 100 m for each site.

Downloads the free Oman country GeoTIFF once (data/gwa/), samples it at each site
(mean over a 3x3 pixel window, ~750 m, to damp single-pixel noise) and writes the value
into sites.json as gwa_ws100_ms. The engine then scales NASA POWER hourly wind so its
annual mean at 100 m matches GWA (hour-to-hour shape kept from NASA).

Source: Global Wind Atlas 3.x, Technical University of Denmark (DTU) with the World Bank
Group, https://globalwindatlas.info, country layer OMN/wind-speed/100.

    python gwa.py
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TIF = os.path.join(HERE, "data", "gwa", "OMN_wind-speed_100m.tif")
URL = "https://globalwindatlas.info/api/gis/country/OMN/wind-speed/100"


def download():
    if os.path.exists(TIF):
        return TIF
    import requests
    os.makedirs(os.path.dirname(TIF), exist_ok=True)
    r = requests.get(URL, timeout=300)
    r.raise_for_status()
    with open(TIF, "wb") as f:
        f.write(r.content)
    return TIF


def _read():
    try:
        import tifffile
        with tifffile.TiffFile(TIF) as t:
            page = t.pages[0]
            arr = page.asarray().astype(float)
            tags = {tg.name: tg.value for tg in page.tags.values()}
        scale = tags["ModelPixelScaleTag"]
        tie = tags["ModelTiepointTag"]
    except ImportError:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(TIF)
        arr = np.array(im, dtype=float)
        scale = im.tag_v2[33550]
        tie = im.tag_v2[33922]
    x0, y0 = tie[3], tie[4]          # top-left corner lon, lat
    dx, dy = scale[0], scale[1]
    return arr, x0, y0, dx, dy


def sample(arr, x0, y0, dx, dy, lat, lon, half=1):
    col = int((lon - x0) / dx)
    row = int((y0 - lat) / dy)
    win = arr[max(0, row - half):row + half + 1, max(0, col - half):col + half + 1]
    win = win[np.isfinite(win) & (win > 0) & (win < 50)]
    return float(win.mean()) if win.size else None


if __name__ == "__main__":
    download()
    arr, x0, y0, dx, dy = _read()
    path = os.path.join(HERE, "sites.json")
    with open(path, encoding="utf-8") as f:
        js = json.load(f)
    for name, s in js["sites"].items():
        v = sample(arr, x0, y0, dx, dy, s["lat"], s["lon"])
        s["gwa_ws100_ms"] = round(v, 2) if v else None
        print(f"{name}: GWA mean wind at 100 m = {v}")
    js["_gwa_source"] = (f"Global Wind Atlas 3 (DTU / World Bank), country layer OMN wind-speed 100 m, "
                         f"3x3-pixel mean at each site, downloaded {time.strftime('%Y-%m-%d')} from {URL}")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(js, f, indent=2)
