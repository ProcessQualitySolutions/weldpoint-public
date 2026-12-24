"""Validate and export reviewed WeldPoint benchmark aggregates; Python 3.9+, no dependencies."""
import argparse
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

BATCH_V1 = {"schema_version", "status", "benchmark_version", "track", "runs"}
RUN_V1 = {"name", "full_record_f1", "billed_usd", "attempted_drawings", "color"}
TRACKS_V1 = {"agents", "controlled_bom"}

BATCH_V2 = {"schema_version", "status", "benchmark_version", "track", "runs"}
RUN_V2_REQUIRED = {"name", "primary_score", "billed_usd", "attempted_items", "color"}
RUN_V2_OPTIONAL = {"median_seconds", "p90_seconds", "total_elapsed_seconds", "runtime_type", "wh_per_item", "run_id"}
RUN_V2_ALLOWED = RUN_V2_REQUIRED | RUN_V2_OPTIONAL

TRACK_META_V2 = {
    "weldbench-agents": {"suite": "weldbench", "unit": "drawings", "metric": "full_record_f1"},
    "weldbench-maploupe": {"suite": "weldbench", "unit": "drawings", "metric": "full_record_f1"},
    "weldbench-oneshot": {"suite": "weldbench", "unit": "drawings", "metric": "full_record_f1"},
    "weldbench-grounding": {"suite": "weldbench", "unit": "drawings", "metric": "placement_f1"},
    "qvdbench-mtr": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "qvdbench-wps": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "qvdbench-rt": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "qvdbench-pwht": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "qvdbench-cal": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    # Legacy aliases kept for compatibility
    "mtr-extract": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "wps-extract": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "rt-extract": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "pwht-extract": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
    "cal-extract": {"suite": "documents", "unit": "documents", "metric": "extraction_f1"},
}

USD_EXPORT_UNIT = Decimal("0.000001")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .()+/_-]{0,63}")
VERSION_RE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}")
HEX_COLOR_RE = re.compile(r"#[A-Fa-f0-9]{6}")
RUN_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def keys(value, allowed, label):
    require(isinstance(value, dict) and set(value) == allowed,
            f"{label} must contain exactly: {', '.join(sorted(allowed))}")


def keys_subset(value, required, allowed, label):
    require(isinstance(value, dict), f"{label} must be an object")
    present = set(value)
    missing = required - present
    extra = present - allowed
    require(not missing, f"{label} missing required keys: {', '.join(sorted(missing))}")
    require(not extra, f"{label} contains disallowed keys: {', '.join(sorted(extra))}")


def scaled(value, multiplier=1, divisor=1):
    return float((value * multiplier / divisor).quantize(USD_EXPORT_UNIT, rounding=ROUND_HALF_UP))


def _check_name(name, seen):
    require(isinstance(name, str) and NAME_RE.fullmatch(name) and name.strip() == name,
            "invalid public display name")
    require(name.casefold() not in seen, "duplicate public display name")
    seen.add(name.casefold())


def _check_unit_score(score, field_name):
    require(score is None or (type(score) in (int, Decimal) and 0 <= score <= 1),
            f"invalid {field_name}")


def _check_billed_usd(billed):
    require(billed is None or (type(billed) in (int, Decimal) and 0 <= billed <= 1_000_000
                               and Decimal(billed).as_tuple().exponent >= -8),
            "billed_usd must be null or a nonnegative dollar amount with up to 8 decimals")


def _check_nonneg_metric(val, field_name, upper=1_000_000):
    require(val is None or (type(val) in (int, Decimal) and 0 <= val <= upper),
            f"invalid {field_name}")


def _export_v1(doc, allow_illustrative):
    keys(doc, BATCH_V1, "batch")
    status = doc["status"]
    require(status == "reviewed" or (allow_illustrative and status == "illustrative"),
            "requires a reviewed batch (illustrative samples need --allow-illustrative)")
    version = doc["benchmark_version"]
    require(isinstance(version, str) and VERSION_RE.fullmatch(version),
            "benchmark_version must be numeric major.minor.patch")
    track = doc["track"]
    require(isinstance(track, str) and track in TRACKS_V1, "unsupported track")
    runs = doc["runs"]
    require(isinstance(runs, list) and 1 <= len(runs) <= 250, "expected 1–250 aggregate runs")
    names, charts = set(), []
    for row in runs:
        keys(row, RUN_V1, "run")
        name = row["name"]
        _check_name(name, names)
        f1, billed, count, color = (row[k] for k in ("full_record_f1", "billed_usd",
                                                     "attempted_drawings", "color"))
        _check_unit_score(f1, "full_record_f1")
        _check_billed_usd(billed)
        require(type(count) is int and 1 <= count <= 10_000_000, "invalid attempted_drawings")
        require(isinstance(color, str) and HEX_COLOR_RE.fullmatch(color), "invalid hex color")
        charts.append(dict(
            name=name,
            full_record_f1=None if f1 is None else float(f1),
            billed_usd=None if billed is None else float(billed),
            attempted_drawings=count,
            color=color.lower(),
            billed_usd_per_1000=None if billed is None else scaled(Decimal(billed), 1000, count),
        ))
    return dict(
        schema_version=1,
        status=status,
        benchmark_version=version,
        track=track,
        label=("Mock data, not results" if status == "illustrative"
               else "Reviewed aggregate benchmark results"),
        metric="full_record_f1",
        currency="USD",
        charts=charts,
    )


def _export_v2(doc, allow_illustrative):
    keys(doc, BATCH_V2, "batch")
    status = doc["status"]
    require(status == "reviewed" or (allow_illustrative and status == "illustrative"),
            "requires a reviewed batch (illustrative samples need --allow-illustrative)")
    version = doc["benchmark_version"]
    require(isinstance(version, str) and VERSION_RE.fullmatch(version),
            "benchmark_version must be numeric major.minor.patch")
    track = doc["track"]
    require(isinstance(track, str) and track in TRACK_META_V2, "unsupported v2 track")
    meta = TRACK_META_V2[track]
    runs = doc["runs"]
    require(isinstance(runs, list) and 1 <= len(runs) <= 250, "expected 1–250 aggregate runs")
    names, run_ids, charts = set(), set(), []
    for row in runs:
        keys_subset(row, RUN_V2_REQUIRED, RUN_V2_ALLOWED, "run")
        name = row["name"]
        _check_name(name, names)
        score = row["primary_score"]
        billed = row["billed_usd"]
        count = row["attempted_items"]
        color = row["color"]
        _check_unit_score(score, "primary_score")
        _check_billed_usd(billed)
        require(type(count) is int and 1 <= count <= 10_000_000, "invalid attempted_items")
        require(isinstance(color, str) and HEX_COLOR_RE.fullmatch(color), "invalid hex color")

        runtime_type = row.get("runtime_type", "hosted")
        require(runtime_type in ("hosted", "local"), "runtime_type must be hosted or local")
        median_seconds = row.get("median_seconds")
        _check_nonneg_metric(median_seconds, "median_seconds", upper=86_400)
        p90_seconds = row.get("p90_seconds")
        _check_nonneg_metric(p90_seconds, "p90_seconds", upper=86_400)
        total_elapsed_seconds = row.get("total_elapsed_seconds")
        _check_nonneg_metric(total_elapsed_seconds, "total_elapsed_seconds", upper=10_000_000)
        wh_per_item = row.get("wh_per_item")
        _check_nonneg_metric(wh_per_item, "wh_per_item", upper=100_000)
        if wh_per_item is not None:
            require(runtime_type == "local", "wh_per_item is only allowed for local runs")
        run_id = row.get("run_id")
        if run_id is not None:
            require(isinstance(run_id, str) and RUN_ID_RE.fullmatch(run_id), "invalid run_id")
            require(run_id not in run_ids, "duplicate run_id")
            run_ids.add(run_id)

        entry = dict(
            name=name,
            primary_score=None if score is None else float(score),
            billed_usd=None if billed is None else float(billed),
            attempted_items=count,
            color=color.lower(),
            billed_usd_per_1000=None if billed is None else scaled(Decimal(billed), 1000, count),
            runtime_type=runtime_type,
        )
        if median_seconds is not None:
            entry["median_seconds"] = float(median_seconds)
        if p90_seconds is not None:
            entry["p90_seconds"] = float(p90_seconds)
        if total_elapsed_seconds is not None:
            entry["total_elapsed_seconds"] = float(total_elapsed_seconds)
        if wh_per_item is not None:
            entry["wh_per_item"] = float(wh_per_item)
        if run_id is not None:
            entry["run_id"] = run_id
        charts.append(entry)

    return dict(
        schema_version=2,
        status=status,
        benchmark_version=version,
        suite=meta["suite"],
        track=track,
        unit=meta["unit"],
        label=("Mock data, not results" if status == "illustrative"
               else "Reviewed aggregate benchmark results"),
        metric=meta["metric"],
        currency="USD",
        charts=charts,
    )


def export(doc, allow_illustrative=False):
    require(isinstance(doc, dict), "batch must be an object")
    schema_version = doc.get("schema_version")
    if type(schema_version) is int and schema_version == 1:
        return _export_v1(doc, allow_illustrative)
    if type(schema_version) is int and schema_version == 2:
        return _export_v2(doc, allow_illustrative)
    raise ValueError("unsupported input schema version")


def read(path):
    def pairs(entries):
        combined = {}
        for k, v in entries:
            require(k not in combined, "duplicate JSON key")
            combined[k] = v
        return combined

    def bad_constant(_):
        raise ValueError("non-finite number")

    with path.open(encoding="utf-8") as f:
        return json.load(f, parse_float=Decimal, parse_constant=bad_constant,
                         object_pairs_hook=pairs)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--allow-illustrative", action="store_true",
                   help="permit a mock batch; output stays explicitly illustrative")
    args = p.parse_args()
    try:
        serialized = json.dumps(export(read(args.input), args.allow_illustrative),
                                indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8") as f:
            f.write(serialized)
    except (ValueError, OSError, ArithmeticError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
