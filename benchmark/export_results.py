"""Validate and export reviewed WeldBench aggregates; Python 3.9+, no dependencies."""
import argparse
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

BATCH = {"schema_version", "status", "benchmark_version", "track", "runs"}
RUN = {"name", "full_record_f1", "billed_usd", "attempted_drawings", "color"}
TRACKS = {"agents", "controlled_bom"}
USD_EXPORT_UNIT = Decimal("0.000001")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def keys(value, allowed, label):
    require(isinstance(value, dict) and set(value) == allowed,
            f"{label} must contain exactly: {', '.join(sorted(allowed))}")


def scaled(value, multiplier=1, divisor=1):
    return float((value * multiplier / divisor).quantize(USD_EXPORT_UNIT, rounding=ROUND_HALF_UP))


def export(doc, allow_illustrative=False):
    keys(doc, BATCH, "batch")
    require(type(doc["schema_version"]) is int and doc["schema_version"] == 1,
            "unsupported input schema version")
    status = doc["status"]
    require(status == "reviewed" or (allow_illustrative and status == "illustrative"),
            "requires a reviewed batch (illustrative samples need --allow-illustrative)")
    version = doc["benchmark_version"]
    require(isinstance(version, str) and re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", version),
            "benchmark_version must be numeric major.minor.patch")
    track = doc["track"]
    require(isinstance(track, str) and track in TRACKS, "unsupported track")
    runs = doc["runs"]
    require(isinstance(runs, list) and 1 <= len(runs) <= 250, "expected 1–250 aggregate runs")
    names, charts = set(), []
    for row in runs:
        keys(row, RUN, "run")
        name = row["name"]
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .()+/_-]{0,63}", name)
                and name.strip() == name, "invalid public display name")
        require(name.casefold() not in names, "duplicate public display name")
        names.add(name.casefold())
        f1, billed, count, color = (row[k] for k in ("full_record_f1","billed_usd",
                                                     "attempted_drawings","color"))
        require(f1 is None or (type(f1) in (int, Decimal) and 0 <= f1 <= 1), "invalid full_record_f1")
        require(billed is None or (type(billed) in (int, Decimal) and 0 <= billed <= 1_000_000
                                   and Decimal(billed).as_tuple().exponent >= -8),
                "billed_usd must be null or a nonnegative dollar amount with up to 8 decimals")
        require(type(count) is int and 1 <= count <= 10_000_000, "invalid attempted_drawings")
        require(isinstance(color, str) and re.fullmatch(r"#[A-Fa-f0-9]{6}", color), "invalid hex color")
        charts.append(dict(name=name, full_record_f1=None if f1 is None else float(f1),
                           billed_usd=None if billed is None else float(billed),
                           attempted_drawings=count, color=color.lower(),
                           billed_usd_per_1000=None if billed is None else
                           scaled(Decimal(billed), 1000, count)))
    return dict(schema_version=1, status=status, benchmark_version=version, track=track,
                label=("Mock data, not results" if status == "illustrative" else
                       "Reviewed aggregate benchmark results"),
                metric="full_record_f1",currency="USD",charts=charts)


def read(path):
    def pairs(entries):
        combined = {}
        for k,v in entries:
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
    p.add_argument("input",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--allow-illustrative",action="store_true",
                   help="permit a mock batch; output stays explicitly illustrative")
    args=p.parse_args()
    try:
        serialized = json.dumps(export(read(args.input), args.allow_illustrative),
                                indent=2,allow_nan=False)+"\n"
        with args.output.open("x",encoding="utf-8") as f:
            f.write(serialized)
    except (ValueError,OSError,ArithmeticError) as e:
        p.error(str(e))


if __name__=="__main__":
    main()
