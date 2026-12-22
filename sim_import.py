# -*- coding: utf-8 -*-
"""Read simulation results (Aspen HYSYS workbook / stream table exported to .xlsx, .xls or .csv,
or the tool's own template CSV) and map them onto the six values of the hand-calculation check
(design_checks.balance_check): mass_in, mass_out, h2 (kg/h), power_el, power_loop, loop_heat (MW).

Internal module: callers use feasibility.parse_simulation() / feasibility.simulation_template().
Deterministic, no network. It never invents a number: every value is a cell of the file, converted
to the check's unit, and the mapping (which streams were summed) is returned so the user can
correct it. Tolerant by design:

  * template CSV: rows of key, value, unit (comment lines start with #)
  * HYSYS-style workbook copy: stream names across a row, property labels down the first column
    ("Mass Flow [kg/h]", "Heat Flow (kJ/h)", "Power", "Duty"), units in the label or in the next cell;
    also the transposed layout (one stream per row, properties as column headers)
  * every sheet of a workbook is scanned; HYSYS exports usually come as "Material Streams" and
    "Energy Streams" sheets

Auto-mapping is a name heuristic (water/H2O, N2/nitrogen, NH3/ammonia, O2/oxygen, H2/hydrogen;
electrolyser, compressor/ASU/pump, reactor/converter) and is always shown for checking.
"""
import csv
import io
import math
import re

KEYS = [
    {"key": "mass_in", "kind": "mass", "unit": "kg/h", "label": "Mass in (water + N2)",
     "desc": "Total mass IN: external water feed + N2 feed"},
    {"key": "mass_out", "kind": "mass", "unit": "kg/h", "label": "Mass out (NH3 + O2)",
     "desc": "Total mass OUT: NH3 product + O2 by-product"},
    {"key": "h2", "kind": "mass", "unit": "kg/h", "label": "Hydrogen to the loop",
     "desc": "H2 from the electrolysers to the synthesis loop"},
    {"key": "power_el", "kind": "energy", "unit": "MW", "label": "Electrolyser power",
     "desc": "Electrolyser electrical power"},
    {"key": "power_loop", "kind": "energy", "unit": "MW", "label": "Synthesis loop + ASU power",
     "desc": "Compressors, pumps and air separation unit (sum)"},
    {"key": "loop_heat", "kind": "energy", "unit": "MW", "label": "Heat released by NH3 synthesis",
     "desc": "Reactor / converter duty (sign ignored)"},
]
KEY_BY_ID = {k["key"]: k for k in KEYS}

# unit -> factor to kg/h (mass) or MW (energy). Keys are normalised (lower case, no spaces).
MASS_UNITS = {"kg/h": 1.0, "kg/hr": 1.0, "kgh": 1.0, "kg/s": 3600.0, "kg/sec": 3600.0, "kg/d": 1 / 24.0,
              "kg/day": 1 / 24.0, "t/h": 1000.0, "t/hr": 1000.0, "tonne/h": 1000.0, "tonne/hr": 1000.0,
              "tonnes/h": 1000.0, "te/h": 1000.0, "t/d": 1000 / 24.0, "t/day": 1000 / 24.0, "tonne/d": 1000 / 24.0,
              "tonne/day": 1000 / 24.0, "tonnes/day": 1000 / 24.0, "tpd": 1000 / 24.0, "g/s": 3.6,
              "lb/h": 0.45359237, "lb/hr": 0.45359237, "lbm/h": 0.45359237, "lbm/hr": 0.45359237}
ENERGY_UNITS = {"w": 1e-6, "kw": 1e-3, "mw": 1.0, "gw": 1e3, "kj/h": 1 / 3.6e6, "kj/hr": 1 / 3.6e6,
                "mj/h": 1 / 3600.0, "mj/hr": 1 / 3600.0, "gj/h": 1 / 3.6, "gj/hr": 1 / 3.6, "kj/s": 1e-3,
                "mj/s": 1.0, "j/s": 1e-6, "btu/h": 2.9307107e-7, "btu/hr": 2.9307107e-7,
                "mmbtu/h": 0.29307107, "mmbtu/hr": 0.29307107, "hp": 7.4569987e-4, "kcal/h": 1.163e-6,
                "kcal/hr": 1.163e-6, "gcal/h": 1.163}

MASS_LABEL = re.compile(r"^\s*mass\s*flow", re.I)
ENERGY_LABEL = re.compile(r"^\s*(heat\s*flow|duty|power|energy|work|electric)", re.I)
SKIP_LABEL = re.compile(r"comp|frac|std|ideal|liq\s*vol|molar|per\s", re.I)

PATTERNS = {   # stream-name heuristics (lower-case names)
    "water": re.compile(r"\bh2o\b|water|\bdm\b|demin"),
    "n2": re.compile(r"\bn2\b|nitrogen"),
    "nh3": re.compile(r"nh3|ammonia"),
    "o2": re.compile(r"\bo2\b|oxygen"),
    "h2": re.compile(r"\bh2\b|hydrogen"),
    "el": re.compile(r"electroly|\bstack|\bel\b|\bely\b|pem\b|alk\b|soec"),
    "heat": re.compile(r"react|\brx|\br-?\d|convert|synth|haber|\bhb\b|\bq-?r|\bpfr|\bcrv|\bgbr|\berv"),
    "loop": re.compile(r"comp|\bk-?\d|\basu\b|air\s*sep|pump|\bp-?\d|refrig|chill|loop|syngas|blower|fan"),
}
EXCLUDE = re.compile(r"recy|\brec\b|cool|\bcw\b|steam|\bbfw\b|purge|flare"   # utilities, recycles, purges
                     r"|of which|\btotal\b|specific")                       # sub-totals / grand totals (key_results)
# heat rows are not electrical power: HYSYS energy streams Q-* are duties (W-* are shaft work)
NOT_POWER = re.compile(r"\bduty\b|enthalpy|reaction|waste|heat")


def _norm_unit(u):
    return re.sub(r"\s+", "", str(u or "")).lower().replace("hour", "h").replace("sec", "s").replace("tonnes", "tonne")


def unit_factor(kind, unit):
    """Factor to kg/h (mass) or MW (energy); None if the unit is unknown."""
    t = MASS_UNITS if kind == "mass" else ENERGY_UNITS
    u = _norm_unit(unit)
    if u in t:
        return t[u]
    return t.get(u.rstrip("."))


def _num(s):
    if s is None:
        return None
    if isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return float(s) if math.isfinite(float(s)) else None
    t = str(s).strip().replace("−", "-").replace(" ", "")
    if not t or t in ("<empty>", "---", "-", "*"):
        return None
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?([eE][-+]?\d+)?", t):   # 1,234.5 thousands separators
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _unit_in_label(label):
    m = re.search(r"[\[(]\s*([^\])]+?)\s*[\])]\s*$", str(label))
    if m:
        return m.group(1)
    m = re.search(r"_(kg_h|kg_s|t_h|t_d|kw|mw|gw|kj_h|gj_h)$", str(label), re.I)   # 'duty_kW', 'flow_kg_h'
    return m.group(1).replace("_", "/") if m else None


def _is_unit(s, kind=None):
    if s is None or _num(s) is not None:
        return False
    kinds = [kind] if kind else ["mass", "energy"]
    return any(unit_factor(k, str(s).strip("[]() ")) is not None for k in kinds)


# ------------------------------------------------------------------ reading
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024   # zip-bomb guard for .zip and .xlsx (both are zip containers)


def _check_unzipped(data):
    import zipfile
    try:
        total = sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist())
    except zipfile.BadZipFile:
        return
    if total > MAX_UNZIPPED_BYTES:
        raise ValueError("the file expands to more than 50 MB; upload a smaller export")


def _grids(data, filename):
    """[(sheet name, rows as lists of cell values)]."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm", ".zip")):
        _check_unzipped(data)
    if name.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError:
            raise ValueError("reading .xlsx needs openpyxl (pip install openpyxl); or save the sheet as .csv")
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        out = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
        wb.close()
        return out
    if name.endswith(".xls"):
        try:
            import xlrd
        except ImportError:
            raise ValueError("reading old .xls files needs xlrd; save the sheet as .xlsx or .csv instead")
        book = xlrd.open_workbook(file_contents=data)
        return [(sh.name, [sh.row_values(i) for i in range(sh.nrows)]) for sh in book.sheets()]
    if name.endswith(".zip"):
        # 2026-11-11: the FYP HYSYS hand-over is a zip of CSVs (data/key_results.csv, stream_table_all.csv,
        # energy_streams.csv, ...). Read every csv/xlsx inside; key_results first (it is the summary).
        import zipfile
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ValueError("the .zip file could not be opened")
        names = [n for n in zf.namelist() if n.lower().endswith((".csv", ".xlsx", ".xls"))
                 and not n.startswith("__MACOSX")]
        names.sort(key=lambda n: (0 if "key_results" in n.lower() else 1, n))
        out = []
        for n in names[:40]:
            for sheet, rows in _grids(zf.read(n), n.rsplit("/", 1)[-1]):
                out.append((n.rsplit("/", 1)[-1] + ("" if sheet == "csv" else ":" + sheet), rows))
        if not out:
            raise ValueError("the .zip has no .csv / .xlsx files")
        return out
    if name.endswith((".csv", ".txt", ".tsv")) or not name:
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        sample = "\n".join(lines[:20])
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            delim = dialect.delimiter
        except csv.Error:
            delim = "\t" if "\t" in sample else ("," if sample.count(",") >= sample.count(";") else ";")
        rows = list(csv.reader(lines, delimiter=delim))
        return [("csv", rows)]
    raise ValueError("unsupported file type: use .xlsx, .xls, .csv or the template CSV")


def _cell(rows, r, c):
    if r < 0 or r >= len(rows) or c < 0 or c >= len(rows[r]):
        return None
    v = rows[r][c]
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _template(rows):
    """Template CSV: a header row with 'key' and 'value' (and optional 'unit')."""
    for hi, row in enumerate(rows[:10]):
        low = [str(x or "").strip().lower() for x in row]
        if "key" in low and "value" in low:
            ki, vi = low.index("key"), low.index("value")
            ui = low.index("unit") if "unit" in low else None
            items = []
            for r in rows[hi + 1:]:
                k = str(_cell([r], 0, ki) or "").strip().lower()
                if k not in KEY_BY_ID:
                    continue
                raw = _num(_cell([r], 0, vi))
                if raw is None:
                    continue
                spec = KEY_BY_ID[k]
                unit = (_cell([r], 0, ui) if ui is not None else None) or spec["unit"]
                f = unit_factor(spec["kind"], unit)
                if f is None:
                    raise ValueError(f"template row '{k}': unknown unit '{unit}' for a {spec['kind']} value")
                items.append({"id": f"template!{k}", "stream": k, "kind": spec["kind"], "property": "template",
                              "raw": raw, "unit": str(unit), "value": abs(raw * f), "sheet": "template",
                              "assumed_unit": False, "template_key": k})
            return items
    return None


def _scan(sheet, rows):
    """Property rows (label + unit + values to the right) with stream names above each value."""
    items, warnings = [], []
    width = max((len(r) for r in rows), default=0)
    for r, row in enumerate(rows):
        for c in range(len(row)):
            label = _cell(rows, r, c)
            if not isinstance(label, str):
                continue
            kind = "mass" if MASS_LABEL.search(label) else ("energy" if ENERGY_LABEL.search(label) else None)
            if kind is None or SKIP_LABEL.search(label):
                continue
            unit = _unit_in_label(label)
            start = c + 1
            nxt = _cell(rows, r, c + 1)
            if unit is None and _is_unit(nxt, kind):
                unit, start = str(nxt).strip("[]() "), c + 2
            assumed = False
            if unit is None or unit_factor(kind, unit) is None:
                if unit is not None:
                    warnings.append(f"{sheet}: unknown unit '{unit}' in '{label}'; row skipped")
                    continue
                low = label.lower()
                unit = "kg/h" if kind == "mass" else ("kW" if ("power" in low or "electric" in low or "work" in low) else "kJ/h")
                assumed = True
            f = unit_factor(kind, unit)
            for j in range(start, width):
                raw = _num(_cell(rows, r, j))
                if raw is None:
                    continue
                name = None
                for up in range(r - 1, -1, -1):          # nearest text cell above that is not a unit/label
                    s = _cell(rows, up, j)
                    if isinstance(s, str) and _num(s) is None and not _is_unit(s):
                        name = s
                        break
                if not name:
                    continue
                items.append({"id": f"{sheet}!{name}|{kind}", "stream": name, "kind": kind, "property": label,
                              "raw": raw, "unit": unit, "value": abs(raw * f), "sheet": sheet,
                              "assumed_unit": assumed})
            if assumed and any(i["property"] == label and i["sheet"] == sheet for i in items):
                warnings.append(f"{sheet}: no unit on '{label}'; assumed {unit} (HYSYS SI default). Check it.")
    return items, warnings


def _hdr_unit(h):
    """'kg_h' -> 'kg/h', 'kW' -> 'kW', 'Mass flow (kg/h)' -> 'kg/h'; None if not a unit header."""
    s = str(h or "").strip()
    u = _unit_in_label(s) or s
    u = u.replace("_", "/") if re.fullmatch(r"[A-Za-z]+_[A-Za-z]+", u) else u
    for kind in ("mass", "energy"):
        if unit_factor(kind, u) is not None:
            return kind, u
    return None


def _columns(sheet, rows):
    """Table layout: one stream / result per row, a name in the first column, and either
    (a) columns whose header is a unit (kg_h, kW, MW, 'Mass flow (kg/h)') or
    (b) 'value' + 'unit' columns (the unit decides mass vs energy; other units are skipped)."""
    items = []
    for hi, row in enumerate(rows[:6]):
        low = [str(x or "").strip().lower() for x in row]
        unit_cols = [(c, _hdr_unit(h)) for c, h in enumerate(row) if c > 0 and _hdr_unit(h)]
        vu = ("value" in low and "unit" in low)
        if not unit_cols and not vu:
            continue
        for r in rows[hi + 1:]:
            name = _cell([r], 0, 0)
            if not isinstance(name, str) or _num(name) is not None:
                continue
            if vu:
                raw = _num(_cell([r], 0, low.index("value")))
                unit = _cell([r], 0, low.index("unit"))
                k = _hdr_unit(unit) if unit else None
                if raw is None or not k:
                    continue
                cols = [(k[0], k[1], raw)]
            else:
                cols = [(k[0], k[1], _num(_cell([r], 0, c))) for c, k in unit_cols]
            for kind, unit, raw in cols:
                if raw is None:
                    continue
                items.append({"id": f"{sheet}!{name}|{kind}", "stream": name, "kind": kind,
                              "property": f"column [{unit}]", "raw": raw, "unit": unit,
                              "value": abs(raw * unit_factor(kind, unit)), "sheet": sheet, "assumed_unit": False})
        return items
    return items


def _transpose(rows):
    width = max((len(r) for r in rows), default=0)
    return [[(r[c] if c < len(r) else None) for r in rows] for c in range(width)]


def _dedupe(items):
    seen, out = set(), []
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        out.append(it)
    return out


def _classes(name):
    n = str(name).lower()
    out = {k for k, p in PATTERNS.items() if p.search(n)}
    if "water" in out or "h2o" in n:
        out.discard("h2")
    if "nh3" in out:
        out.discard("n2")
        out.discard("h2")
    return out


def auto_map(items):
    """{key: {"items": [ids], "status", "note"}} from stream names."""
    # A hand-over zip carries the same flows in several files (summary + stream table); summing across
    # them double-counts. If the summary (key_results) is there, map from it alone.
    kr = [i for i in items if "key_results" in str(i.get("sheet", "")).lower()]
    if kr:
        items = kr
    mass = [i for i in items if i["kind"] == "mass"]
    # energy streams only: a material stream's "Heat Flow" is its enthalpy flow, not a duty or a power
    material = {i["stream"] for i in mass}
    energy = [i for i in items if i["kind"] == "energy" and i["stream"] not in material]
    tmpl ={i["template_key"]: i for i in items if i.get("template_key")}
    out = {}
    if tmpl:
        for k in KEY_BY_ID:
            out[k] = ({"items": [tmpl[k]["id"]], "status": "auto", "note": "template row"} if k in tmpl
                      else {"items": [], "status": "missing", "note": "not in the file"})
        return out

    def pick(pool, cls, exclude_cls=()):
        c = [i for i in pool if cls in _classes(i["stream"]) and not (set(exclude_cls) & _classes(i["stream"]))
             and not EXCLUDE.search(str(i["stream"]).lower())]
        return c

    def comp(key, groups, pool):
        ids, notes, amb = [], [], False
        for cls, excl in groups:
            c = pick(pool, cls, excl)
            if not c:
                notes.append(f"no {cls.upper()} stream found")
                continue
            if len(c) > 1:
                amb = True
                notes.append(f"{len(c)} {cls.upper()} streams summed: " + ", ".join(i["stream"] for i in c))
            ids += [i["id"] for i in c]
        status = "missing" if not ids else ("check" if (amb or len(notes) and any(n.startswith("no ") for n in notes)) else "auto")
        out[key] = {"items": ids, "status": status, "note": "; ".join(notes)}

    comp("mass_in", [("water", ()), ("n2", ())], mass)
    comp("mass_out", [("nh3", ()), ("o2", ())], mass)
    h2 = pick(mass, "h2", ("o2", "n2"))
    if len(h2) > 1:   # prefer a stream that goes to the loop / is the electrolyser product
        pref = [i for i in h2 if re.search(r"loop|feed|to|make|prod|out", str(i["stream"]).lower())]
        h2 = pref[:1] if pref else h2[:1]
        out["h2"] = {"items": [h2[0]["id"]], "status": "check", "note": "several H2 streams; picked " + h2[0]["stream"]}
    else:
        out["h2"] = {"items": [i["id"] for i in h2], "status": "auto" if h2 else "missing",
                     "note": "" if h2 else "no H2 stream found"}
    el = [i for i in energy if "el" in _classes(i["stream"]) and not NOT_POWER.search(str(i["stream"]).lower())
          and not EXCLUDE.search(str(i["stream"]).lower())]
    out["power_el"] = {"items": [i["id"] for i in el], "status": "auto" if len(el) == 1 else ("check" if el else "missing"),
                       "note": "" if len(el) <= 1 else f"{len(el)} electrolyser streams summed"}
    heat = [i for i in energy if "heat" in _classes(i["stream"]) and "el" not in _classes(i["stream"])
            and "loop" not in _classes(i["stream"])]
    out["loop_heat"] = {"items": [i["id"] for i in heat], "status": "auto" if len(heat) == 1 else ("check" if heat else "missing"),
                        "note": "" if len(heat) <= 1 else f"{len(heat)} reactor duties summed"}
    used = {x for v in out.values() for x in v["items"]}
    loop = [i for i in energy if "loop" in _classes(i["stream"]) and i["id"] not in used
            and not EXCLUDE.search(str(i["stream"]).lower()) and not NOT_POWER.search(str(i["stream"]).lower())]
    out["power_loop"] = {"items": [i["id"] for i in loop], "status": "auto" if loop else "missing",
                         "note": (f"{len(loop)} compressor/pump/ASU streams summed: " + ", ".join(i["stream"] for i in loop)) if len(loop) > 1 else ""}
    return out


# ------------------------------------------------------------------ public
def parse(data, filename, mapping=None):
    """Read a file and map it. mapping (optional) = {key: [item ids]} replaces the automatic mapping
    for those keys ([] = leave that value empty). Returns a JSON-serialisable dict; raises ValueError
    on unreadable input (feasibility.parse_simulation wraps it)."""
    if not data:
        raise ValueError("the file is empty")
    grids = _grids(data, filename)
    items, warnings, fmt = [], [], "workbook"
    for sheet, rows in grids:
        t = _template(rows)
        if t is not None:
            items += t
            fmt = "template"
            continue
        a, w = _scan(sheet, rows)
        if not a:
            a, w = _scan(sheet + " (transposed)", _transpose(rows))
        if not a:
            a, w = _columns(sheet, rows), []
        items += a
        warnings += w
    items = _dedupe(items)
    if not items:
        raise ValueError("no mass-flow or power/heat-flow values found. Use the template CSV, or a HYSYS workbook "
                         "copy with stream names in one row and 'Mass Flow' / 'Heat Flow' / 'Power' labels in the first column.")
    auto = auto_map(items)
    by_id = {i["id"]: i for i in items}
    rows = []
    for spec in KEYS:
        k = spec["key"]
        m = auto[k]
        user = mapping is not None and k in mapping
        ids = list(mapping[k]) if user else m["items"]
        for x in ids:
            if x not in by_id:
                raise ValueError(f"mapping for '{k}': unknown item '{x}'")
            if by_id[x]["kind"] != spec["kind"]:
                raise ValueError(f"mapping for '{k}': '{by_id[x]['stream']}' is a {by_id[x]['kind']} value, "
                                 f"'{k}' needs a {spec['kind']} value")
        val = sum(by_id[x]["value"] for x in ids) if ids else None
        rows.append({"key": k, "label": spec["label"], "kind": spec["kind"], "unit": spec["unit"],
                     "items": ids, "value": val,
                     "status": ("user" if ids else "missing") if user else m["status"],
                     "note": "set by you" if user else m["note"]})
    return {"format": fmt, "file": filename, "sheets": [g[0] for g in grids],
            "items": items, "mapping": rows,
            "values": {r["key"]: r["value"] for r in rows if r["value"] is not None},
            "warnings": warnings,
            "method": ("Values are the file's cells converted to kg/h or MW (sign ignored). Streams are matched by name "
                       "(water/H2O, N2, NH3, O2, H2; electrolyser; compressor/pump/ASU; reactor) and summed per value. "
                       "Check every mapping before using the % differences.")}


def template_csv():
    lines = ["# Feasibility Desk - simulation values (CHPE5412 hand calculation check, section 14).",
             "# Fill the value column from your HYSYS results. Allowed units: kg/h, kg/s, t/h, t/d, lb/h (mass);",
             "# kW, MW, kJ/h, GJ/h, Btu/h, hp (energy). Leave a value empty to skip it. Lines starting with # are ignored.",
             "key,value,unit,description"]
    for k in KEYS:
        lines.append(f"{k['key']},,{k['unit']},\"{k['desc']}\"")
    return "\n".join(lines) + "\n"
