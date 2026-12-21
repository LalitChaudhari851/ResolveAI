"""Run bounded, resumable offline or explicit local paired experiments."""

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx

from eval.experiment import DATA, catalog, trial
from src.workflows import prompts
from src.workflows.inference import Settings

ROOT = Path(__file__).resolve().parents[1]


def local_model(cfg):
    with httpx.Client(base_url=f"http://127.0.0.1:{cfg.port}", trust_env=False, timeout=90) as c:
        installed = c.get("/api/tags").raise_for_status().json()["models"]
        row = next((x for x in installed if x["name"] in (cfg.model, cfg.model + ":latest")), None)
        if not row or row.get("remote_host") or row.get("remote_model"):
            raise ValueError("Local model unavailable")
        info = c.post("/api/show", json={"model": row["name"]}).raise_for_status().json()
        if (
            info.get("remote_host")
            or info.get("remote_model")
            or "completion" not in info.get("capabilities", [])
        ):
            raise ValueError("Local chat model required")
        if cfg.structured == "tools" and "tools" not in info["capabilities"]:
            raise ValueError("Tool calling unavailable")
        return dict(
            tag=row["name"],
            digest=row["digest"],
            capabilities=info["capabilities"],
            server=c.get("/api/version").json()["version"],
        )


def atomic(path, text):
    tmp = path.with_suffix("." + uuid4().hex + ".tmp")
    tmp.write_text(text, encoding="utf8")
    tmp.replace(path)


def execute(args):
    # Confine local fixture configuration to this invocation.
    old = dict(os.environ)
    disabled = logging.root.manager.disable
    try:
        return _execute(args)
    finally:
        for key in (
            "RESOLVE_PROVIDER",
            "RESOLVE_FALLBACK",
            "RESOLVE_CUMULATIVE_POLICY",
            "RESOLVE_APPROVAL_SECONDS",
            "RESOLVE_CONFIRM_BELOW",
            "RESOLVE_SUPPORT_THROUGH",
            "RESOLVE_ENV",
            "RESOLVE_OFFLINE_FIXTURES",
            "LANGSMITH_TRACING",
            "LANGCHAIN_TRACING_V2",
        ):
            if key in old:
                os.environ[key] = old[key]
            else:
                os.environ.pop(key, None)
        logging.disable(disabled)


def _execute(args):
    logging.disable(logging.WARNING)
    os.environ.update(
        RESOLVE_PROVIDER="offline",
        RESOLVE_FALLBACK="",
        RESOLVE_CUMULATIVE_POLICY="outstanding",
        RESOLVE_APPROVAL_SECONDS="86400",
        RESOLVE_CONFIRM_BELOW="25",
        RESOLVE_SUPPORT_THROUGH="100",
        RESOLVE_ENV="evaluation",
        RESOLVE_OFFLINE_FIXTURES="0",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    if args.split in {"test", "all"} and not args.dry_run and not args.unlock_test:
        raise ValueError("Reserved test split locked")
    rows = [
        c
        for c in catalog()
        if (args.split == "all" or args.split == c.split)
        and (not args.category or c.category == args.category)
    ][: args.limit]
    if not rows or args.budget <= 0 or args.limit is not None and args.limit <= 0:
        raise ValueError("Invalid selection or budget")
    modes = ["single", "multi"] if args.mode == "both" else [args.mode]
    if args.dry_run:
        print(f"Validated {len(rows)} cases x {len(modes)} modes. No requests.")
        return
    if args.provider != "offline" and not args.model:
        raise ValueError("Provide an explicit model")
    if args.provider == "groq" and not args.allow_hosted:
        raise ValueError("Hosted requests disabled")
    cfg = Settings(
        provider=args.provider,
        model=args.model or "offline",
        port=args.port,
        temperature=args.temperature,
        version=args.version,
        routing=args.routing,
        structured=args.structured,
        max_tokens=args.max_tokens,
        timeout=args.timeout,
        retries=args.retries,
    )
    directory = Path(args.output).resolve()
    if (
        not directory.is_relative_to((ROOT / ".local").resolve())
        or directory == (ROOT / ".local").resolve()
    ):
        raise ValueError("Choose a new output below .local")
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "manifest.json"
    if any(directory.iterdir()) and not (manifest.exists() and args.resume):
        raise ValueError("Use a fresh output or --resume")
    config = dict(
        settings=cfg.model_dump(),
        budget=args.budget,
        implementation=sha256(
            b"".join(
                (ROOT / path).read_bytes()
                for path in (
                    "src/workflows/hybrid.py",
                    "src/workflows/inference.py",
                    "src/workflows/planner.py",
                    "src/workflows/graph.py",
                    "src/workflows/verification.py",
                    "eval/experiment.py",
                    "eval/metrics.py",
                )
            )
        ).hexdigest(),
        order=[c.id for c in rows],
        modes=modes,
        dataset=sha256(DATA.read_bytes()).hexdigest(),
        prompt=sha256(
            (
                prompts.VERSIONS[cfg.version] + prompts.response(cfg.version) + prompts.ESCALATION
            ).encode()
        ).hexdigest(),
        model=local_model(cfg) if cfg.provider == "ollama" else None,
    )
    config["configuration"] = sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    if manifest.exists() and json.loads(manifest.read_text(encoding="utf8")) != config:
        raise ValueError("Resume manifest differs")
    atomic(manifest, json.dumps(config, indent=2))
    records = []
    started = time.monotonic()
    if args.batch_seconds is not None and args.batch_seconds <= 0:
        raise ValueError("Positive batch duration required")
    for i, case in enumerate(rows):
        for mode in modes[::-1] if i % 2 else modes:
            path = directory / f"{case.id}-{mode}.json"
            if path.exists():
                row = json.loads(path.read_text(encoding="utf8"))
                if (row["mode"], row["id"]) != (mode, case.id):
                    raise ValueError("Mismatched saved result")
            else:
                if cfg.provider == "ollama" and free_mib() < args.min_free_mib:
                    print("Paused for memory pressure. Resume after memory recovers.")
                    return records
                if args.batch_seconds and time.monotonic() - started >= args.batch_seconds:
                    print("Batch budget reached. Resume with the same selection and --resume.")
                    return records
                with tempfile.TemporaryDirectory(dir=directory) as scratch:
                    row = trial(case, mode, cfg, Path(scratch) / "fixture.db", args.budget)
                atomic(path, json.dumps(row, indent=2))
                print(
                    case.id,
                    mode,
                    row["actual"],
                    row["error"],
                    len(row["calls"]),
                    row["latency_ms"],
                    flush=True,
                )
            records.append(row)
    from eval.metrics import export

    export(records, config, directory)
    return records


def free_mib():
    if sys.platform != "win32":
        return float("inf")
    import ctypes

    class Memory(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32),
            ("load", ctypes.c_uint32),
            ("total", ctypes.c_uint64),
            ("available", ctypes.c_uint64),
            ("remaining", ctypes.c_uint64 * 5),
        ]

    info = Memory()
    info.length = ctypes.sizeof(info)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        raise OSError("Memory information unavailable")
    return info.available / (1024**2)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provider", choices=["offline", "ollama", "groq"], default="offline")
    p.add_argument("--model")
    p.add_argument("--mode", choices=["single", "multi", "both"], default="both")
    p.add_argument("--category")
    p.add_argument("--split", choices=["dev", "validation", "test", "all"], default="dev")
    p.add_argument("--limit", type=int)
    p.add_argument("--output", default=".local/eval/phase55")
    p.add_argument("--port", type=int, default=11434)
    p.add_argument("--budget", type=int, default=180, help="Per scenario workflow seconds")
    p.add_argument(
        "--batch-seconds", type=int, help="Stop dispatching new runs after this many seconds"
    )
    p.add_argument("--max-tokens", type=int, default=192)
    p.add_argument("--timeout", type=float, default=75)
    p.add_argument("--temperature", type=float, default=0)
    p.add_argument("--retries", type=int, default=0)
    p.add_argument("--version", choices=["v1", "v2", "v3"], default="v1")
    p.add_argument("--structured", choices=["schema", "json", "tools"], default="schema")
    p.add_argument("--routing", choices=["supervised", "hybrid"], default="supervised")
    p.add_argument("--min-free-mib", type=int, default=768)
    for name in ("unlock-test", "resume", "dry-run", "allow-hosted"):
        p.add_argument("--" + name, action="store_true")
    return p


if __name__ == "__main__":
    try:
        execute(parser().parse_args())
    except Exception as exc:
        print("Evaluation stopped:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
