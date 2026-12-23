"""Stateless single-pass extraction benchmark runner for OpenRouter and local OpenAI-compatible endpoints.

Supports all 5 QC Document Extraction tracks (``cal-extract``, ``mtr-extract``,
``rt-extract``, ``wps-extract``, ``pwht-extract``). Pure Python 3.9+ stdlib.

Key safety & budget invariants:
- Reads ONLY ``manifest.json``, input PDFs/PNGs, and ``schema.json`` — never
  reads or mounts ``truth/`` or ``weldpoint-hidden``.
- Checkpoints after every document and supports ``--resume``.
- Enforces a hard ``--max-usd`` spending cap (aborts cleanly before exceeding).
- Records ``json_valid``, ``schema_valid``, ``truncated`` (finish_reason ==
  "length"), elapsed latency, retries, and inline billed ``usage.cost``.
- Supports ``--dry-run`` for zero-cost offline verification.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = (
    "You are an expert document analyst for construction and industrial quality-control projects. "
    "You extract structured data from uploaded documents (PDFs, images, specifications, procedures, "
    "certificates, reports, etc.).\n\n"
    "Return ONLY a single valid JSON object matching the requested schema exactly: every key present, "
    "no extra keys, no commentary, no markdown code fences. Read the WHOLE document -- every page -- "
    "before answering; values frequently appear on later pages (tables, appendices, signature blocks). "
    "Transcribe printed identifiers, names, and measurements accurately; never invent values that are "
    "not in the document."
)

EXTRACTION_RULES = """MISSING VALUES (one policy, apply it everywhere):
- Every key in the schema MUST be present in your output.
- A scalar field whose value is not in the document or not applicable: null.
- A list field with nothing to report: an empty list [].
- Never use placeholder text such as "N/A", "none", "unknown", or "-".

FORMATTING & NORMALIZATION:
- When a field description specifies YYYY-MM-DD, convert any printed date (e.g. 03/15/26, 15-Mar-2026) to YYYY-MM-DD.
- When a field asks for a boolean or concise verdict (e.g. is_certified, pass_fail, test_results), return the requested boolean or concise verdict (Pass/Fail, Accept/Reject) rather than a long paragraph.
- When a field asks for measurements, limits, or ranges (operating range, thickness, temperatures, chemistry, mechanicals), preserve the printed numbers and units.

DISTINGUISHING PRIMARY SUBJECT VS. DISTRACTORS:
- Extract identifiers, serial numbers, and ranges for the primary inspected/calibrated item — NOT secondary reference equipment (such as calibration master standards or NDE densitometers).
- Extract the test/inspection/calibration/report date — NOT document print timestamps or unrelated instrument calibration due dates.

READING ATTACHMENTS, LISTS & TABLES:
- Consult every attached page in order.
- A list of per-item records (welds, heats, tested items, equipment, curve points) gets one entry for EVERY item in the document, including passing items. Never list only rejects or exceptions.
- Copy material and item descriptions in full (size, schedule, type, grade, identifiers). Never embed JSON inside a string value."""

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S | re.I)


def build_user_prompt(schema_doc: dict[str, Any]) -> str:
    return (
        f"Document type: {schema_doc.get('title', 'QC Document')} ({schema_doc.get('schema_id', '')})\n"
        "Analyze this document and extract all available information into the following JSON schema. "
        "Each value below is a description of what to put in that field (\"type - description\"); "
        "your output must use the real values.\n\n"
        "SCHEMA:\n"
        f"{json.dumps(schema_doc['fields'], indent=2, ensure_ascii=False)}\n\n"
        f"{EXTRACTION_RULES}\n\n"
        "Extract every piece of information you can identify from the document and return the complete JSON object."
    )


def parse_json_response(raw_text: str) -> tuple[dict[str, Any] | None, bool]:
    """Parse raw model text to a JSON dict. Returns ``(obj, json_valid_clean)``."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None, False
    text = raw_text.strip()
    try:
        obj = json.loads(text)
        return (obj, True) if isinstance(obj, dict) else (None, False)
    except json.JSONDecodeError:
        pass
    # Strip markdown code fence salvage path (counts as json_valid=False clean)
    m = _FENCE_RE.match(text)
    if m:
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                return obj, False
        except json.JSONDecodeError:
            pass
    return None, False


def validate_against_schema_fields(obj: Any, schema_fields: dict[str, Any]) -> bool:
    """Lightweight strict key & container-type validator against WeldPoint schema ``fields``."""
    if not isinstance(obj, dict):
        return False
    allowed = set(schema_fields.keys())
    if not set(obj.keys()).issubset(allowed):
        return False
    for k, spec in schema_fields.items():
        if k not in obj or obj[k] is None:
            continue
        val = obj[k]
        if isinstance(spec, dict):
            if not validate_against_schema_fields(val, spec):
                return False
        elif isinstance(spec, list):
            if not isinstance(val, list):
                return False
            if spec and isinstance(spec[0], dict):
                for row in val:
                    if not validate_against_schema_fields(row, spec[0]):
                        return False
        elif isinstance(spec, str):
            low = spec.lower()
            if low.startswith("boolean") and not isinstance(val, bool):
                return False
            if low.startswith("integer") and (isinstance(val, bool) or not isinstance(val, int)):
                return False
            if low.startswith("number") and (isinstance(val, bool) or not isinstance(val, (int, float))):
                return False
            if low.startswith("array") and not isinstance(val, list):
                return False
    return True


def _encode_file_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def build_message_content(
    pack_root: Path,
    item: dict[str, Any],
    prompt_text: str,
    *,
    input_mode: str,
) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
    if input_mode == "pdf":
        pdf_path = pack_root / item["input_pdf"]
        b64 = _encode_file_b64(pdf_path)
        content.append({
            "type": "file",
            "file": {
                "filename": pdf_path.name,
                "file_data": f"data:application/pdf;base64,{b64}",
            },
        })
    elif input_mode == "images":
        pngs = item.get("input_pngs") or []
        if not pngs:
            raise ValueError(f"Item {item['doc_id']} has no input_pngs; build pack with --include-pngs for image mode.")
        for rel in pngs:
            p = pack_root / rel
            b64 = _encode_file_b64(p)
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64}"},
            })
    else:
        raise ValueError(f"Unsupported input_mode: {input_mode}")
    return content


def call_chat_completion(
    endpoint: str,
    api_key: str | None,
    payload: dict[str, Any],
    *,
    timeout_s: int = 120,
) -> tuple[int, dict[str, Any] | str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "HTTP-Referer": "https://weldpoint.ai",
        "X-Title": "WeldPoint Benchmark Runner",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urlopen(req, timeout=timeout_s) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except URLError as e:
        return 0, str(e)


def run_extraction(
    pack_dir: Path,
    out_file: Path,
    *,
    model: str,
    endpoint: str = OPENROUTER_URL,
    api_key: str | None = None,
    input_mode: str = "pdf",
    max_tokens: int = 16384,
    temperature: float = 0.0,
    max_usd: float | None = None,
    limit: int | None = None,
    retries: int = 1,
    resume: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    schema_doc = json.loads((pack_dir / manifest["schema_file"]).read_text(encoding="utf-8"))
    prompt_text = build_user_prompt(schema_doc)
    items = manifest["items"][:limit] if limit else manifest["items"]

    out_file.parent.mkdir(parents=True, exist_ok=True)
    completed_by_id: dict[str, dict[str, Any]] = {}
    if resume and out_file.is_file():
        prev = json.loads(out_file.read_text(encoding="utf-8"))
        for rec in prev.get("predictions", []):
            completed_by_id[rec["doc_id"]] = rec

    predictions: list[dict[str, Any]] = []
    total_billed_usd = 0.0
    total_retries = 0
    started_at = datetime.now(timezone.utc).isoformat()

    for rec in completed_by_id.values():
        if rec.get("billed_usd") is not None:
            total_billed_usd += float(rec["billed_usd"])

    stopped_by_budget = False
    for item in items:
        doc_id = item["doc_id"]
        if doc_id in completed_by_id:
            predictions.append(completed_by_id[doc_id])
            continue
        if max_usd is not None and total_billed_usd >= max_usd:
            stopped_by_budget = True
            break

        t0 = time.time()
        if dry_run:
            rec = {
                "doc_id": doc_id,
                "quality_level": item.get("quality_level"),
                "prediction": {},
                "json_valid": True,
                "schema_valid": True,
                "truncated": False,
                "elapsed_seconds": round(time.time() - t0, 4),
                "retries": 0,
                "billed_usd": 0.0,
                "generation_id": None,
                "error": None,
            }
            predictions.append(rec)
            continue

        content = build_message_content(pack_dir, item, prompt_text, input_mode=input_mode)
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
        }
        if "openrouter.ai" in endpoint.lower():
            # Match qcdatabase.ai/ai/openrouter.py: enforce no-training & inline USD billing
            payload["provider"] = {"data_collection": "deny"}
            payload["usage"] = {"include": True}

        attempt = 0
        last_err: str | None = None
        parsed_obj = None
        json_clean = False
        schema_ok = False
        truncated = False
        item_cost: float | None = None
        gen_id: str | None = None

        while attempt <= retries:
            if attempt > 0:
                total_retries += 1
                time.sleep(min(2.0 * attempt, 8.0))
            status, body = call_chat_completion(endpoint, api_key, payload)
            if status == 200 and isinstance(body, dict):
                gen_id = body.get("id")
                usage = body.get("usage") or {}
                if usage.get("cost") is not None:
                    c = float(usage["cost"])
                    item_cost = (item_cost or 0.0) + c
                    total_billed_usd += c
                choices = body.get("choices") or []
                if choices:
                    choice = choices[0]
                    finish = choice.get("finish_reason")
                    truncated = finish == "length"
                    raw_msg = (choice.get("message") or {}).get("content") or ""
                    parsed_obj, json_clean = parse_json_response(raw_msg)
                    if parsed_obj is not None:
                        schema_ok = validate_against_schema_fields(parsed_obj, schema_doc["fields"])
                        last_err = None
                        break
                    last_err = "json_parse_error"
                else:
                    last_err = "empty_choices"
            else:
                last_err = f"http_{status}: {str(body)[:240]}"
            attempt += 1

        rec = {
            "doc_id": doc_id,
            "quality_level": item.get("quality_level"),
            "prediction": parsed_obj,
            "json_valid": json_clean,
            "schema_valid": schema_ok,
            "truncated": truncated,
            "elapsed_seconds": round(time.time() - t0, 4),
            "retries": attempt,
            "billed_usd": round(item_cost, 8) if item_cost is not None else None,
            "generation_id": gen_id,
            "error": last_err,
        }
        predictions.append(rec)

        # Checkpoint after every single document
        run_doc = {
            "runner_version": "0.1.0",
            "track": manifest["track"],
            "model": model,
            "endpoint": endpoint,
            "input_mode": input_mode,
            "dry_run": dry_run,
            "started_at": started_at,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "attempted_items": len(predictions),
            "total_retries": total_retries,
            "total_billed_usd": round(total_billed_usd, 8),
            "stopped_by_budget": stopped_by_budget,
            "predictions": predictions,
        }
        out_file.write_text(json.dumps(run_doc, indent=2) + "\n", encoding="utf-8")

    final_doc = {
        "runner_version": "0.1.0",
        "track": manifest["track"],
        "model": model,
        "endpoint": endpoint,
        "input_mode": input_mode,
        "dry_run": dry_run,
        "started_at": started_at,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "attempted_items": len(predictions),
        "total_retries": total_retries,
        "total_billed_usd": round(total_billed_usd, 8),
        "stopped_by_budget": stopped_by_budget,
        "predictions": predictions,
    }
    out_file.write_text(json.dumps(final_doc, indent=2) + "\n", encoding="utf-8")
    return final_doc


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack-dir", type=Path, required=True, help="Unzipped pack directory with manifest.json & schema.json")
    p.add_argument("--out", type=Path, required=True, help="Private output predictions JSON path")
    p.add_argument("--model", required=True, help="Model ID (e.g. google/gemini-3.5-flash or Qwen/Qwen3-VL-8B-Instruct)")
    p.add_argument("--endpoint", default=OPENROUTER_URL, help="OpenRouter or local OpenAI-compatible chat/completions URL")
    p.add_argument("--api-key-env", default="OPENROUTER_API_KEY", help="Env var holding API key (optional for local endpoints)")
    p.add_argument("--input-mode", choices=("pdf", "images"), default="pdf", help="Use 'pdf' for native-PDF models, 'images' for vision-only/local VLMs")
    p.add_argument("--max-tokens", type=int, default=16384)
    p.add_argument("--max-usd", type=float, default=None, help="Hard spending cap in USD")
    p.add_argument("--limit", type=int, default=None, help="Optional cap on number of documents to run")
    p.add_argument("--retries", type=int, default=1)
    p.add_argument("--resume", action="store_true", help="Resume from existing --out checkpoint")
    p.add_argument("--dry-run", action="store_true", help="Verify pack loading and output format without network calls")
    args = p.parse_args()

    api_key = os.environ.get(args.api_key_env)
    if not args.dry_run and args.endpoint == OPENROUTER_URL and not api_key:
        p.error(f"Missing API key in environment variable {args.api_key_env}")

    res = run_extraction(
        args.pack_dir,
        args.out,
        model=args.model,
        endpoint=args.endpoint,
        api_key=api_key,
        input_mode=args.input_mode,
        max_tokens=args.max_tokens,
        max_usd=args.max_usd,
        limit=args.limit,
        retries=args.retries,
        resume=args.resume,
        dry_run=args.dry_run,
    )
    print(json.dumps({
        "track": res["track"],
        "model": res["model"],
        "attempted_items": res["attempted_items"],
        "total_billed_usd": res["total_billed_usd"],
        "stopped_by_budget": res["stopped_by_budget"],
        "out": str(args.out),
    }, indent=2))


if __name__ == "__main__":
    main()
