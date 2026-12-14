"""Start a case clock and check a complete candidate in bounded local subprocesses."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        name = handle.name
        try:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        except BaseException:
            handle.close()
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def phase(script, args, timeout):
    if timeout < 1:
        return {"exit": 124, "message": "No case time remaining for this stage"}
    started = time.monotonic()
    try:
        command = [sys.executable, str(HERE / script), *map(str, args)]
        result = subprocess.run(command, capture_output=True, timeout=timeout, encoding="utf-8",
                                errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
        message = (result.stderr or result.stdout)[-1200:].strip()
        return {"exit": result.returncode, "seconds": round(time.monotonic() - started, 2), "message": message}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"exit": 124, "seconds": round(time.monotonic() - started, 2), "message": str(error)}


def begin(case, out, work):
    case_key = sha(case)
    clock = work / "case-clock.json"
    if clock.exists():
        state = load(clock)
        if state["case_sha256"] != case_key:
            raise ValueError("Choose a separate work directory for this case version.")
    else:
        write_json(clock, {"case_sha256": case_key, "started_epoch": time.time()})
    stage = phase("delivery.py", ["init", case, out], 15)
    print(json.dumps(stage, ensure_ascii=False))
    return stage["exit"]


def check(args):
    clock = load(args.work / "case-clock.json")
    if clock["case_sha256"] != sha(args.case):
        raise ValueError("Input case changed after begin.")
    budget = min(args.seconds_left, 900 - max(0, time.time() - clock["started_epoch"]))
    deadline = time.monotonic() + max(0, budget)
    remaining = lambda: max(0, deadline - time.monotonic())
    out, deck = args.out.resolve(), args.deck.resolve()
    out.mkdir(parents=True, exist_ok=True)
    # Invalidate stale success even when the time allowance is already exhausted.
    # This is a small metadata checkpoint, without opening Office or starting a worker.
    import delivery
    refresh = {"exit": delivery.run(argparse.Namespace(mode="init", case=args.case, out=out, refresh=True))}
    def stop(code, reason):
        audit = {"case_id": load(args.case)["case_id"], "status": "partial", "blockers": [reason]}
        result_path = out / "result.json"
        if result_path.is_file():
            result = load(result_path)
            if isinstance(result.get("delivery_check"), dict) and "blockers" in result["delivery_check"]:
                result["delivery_check"]["blockers"] = [reason]
                write_json(result_path, result)
            audit["result_sha256"] = sha(result_path)
        write_json(out / "delivery-audit.json", audit)
        write_json(out / "workflow-run.json", {"case_sha256": clock["case_sha256"], "status": "partial",
                   "stages": {"checkpoint": refresh}, "exit": code, "reason": reason,
                   "budget_left_at_start_s": round(budget, 2), "model_requests_by_scripts": 0})
        return code

    if refresh["exit"]:
        return stop(refresh["exit"], "Unable to initialize the delivery checkpoint")
    if remaining() < 1:
        return stop(124, "Case time exhausted; the editable file and previews have not been rechecked")
    if out not in deck.parents:
        return stop(1, "Place the final editable presentation inside the case output directory")
    try:
        ref = sha(deck)
    except OSError as error:
        return stop(1, "Editable presentation unavailable: " + str(error))
    proof = out / "page-evidence.json"
    audit = out / "deck-audit.json"
    rendered = out / "previews" / "render-report.json"
    stages = {"checkpoint": refresh}
    for name, script, argv, target in [
        ("evidence", "evidence.py", ["check", args.index, args.plan, deck, proof], proof),
        ("structure", "deckcheck.py", [deck, out], audit),
    ]:
        target.unlink(missing_ok=True)
        stages[name] = phase(script, argv, min(120, remaining() - 10))
        if not target.exists():
            write_json(target, {"deck_sha256": ref, "ok": False, "status": "failed",
                                "issues": [stages[name]["message"]], "hard_defects": [name + " unavailable"]})
    if args.reuse_render:
        stages["render"] = {"mode": "reuse; delivery revalidates source and artifact hashes"}
    else:
        allowance = int(min(120, remaining() - 18))
        rendered.unlink(missing_ok=True)
        if allowance > 0:
            stages["render"] = phase("slides.py", ["render", deck, rendered.parent, "--timeout", allowance],
                                     remaining() - 10)
        else:
            stages["render"] = {"exit": 124, "message": "Insufficient time for a new Office export"}
        if not rendered.exists():
            write_json(rendered, {"status": "failed", "presentation_sha256": ref, "artifact_sha256": {},
                                  "error": stages["render"]["message"], "pdf": None, "pngs": []})
    command = ["audit", args.case, out, "--deck", deck, "--render-report", rendered,
               "--audit-report", audit, "--evidence-report", proof, "--plan", args.plan]
    if args.draft:
        command.extend(["--draft", args.draft])
    if args.review:
        command.extend(["--review", args.review])
    stages["delivery"] = phase("delivery.py", command, remaining())
    if stages["delivery"]["exit"] == 124:
        return stop(124, "Time expired before the delivery audit could finish")
    record = {"case_sha256": clock["case_sha256"], "deck_sha256": ref, "stages": stages,
              "budget_left_at_start_s": round(budget, 2), "model_requests_by_scripts": 0}
    write_json(out / "workflow-run.json", record)
    print(json.dumps({k: v.get("exit", v.get("mode")) for k, v in stages.items()}, ensure_ascii=False))
    return stages["delivery"]["exit"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    start = modes.add_parser("begin")
    review = modes.add_parser("check")
    for command in (start, review):
        command.add_argument("case", type=Path)
        command.add_argument("out", type=Path)
        command.add_argument("--work", type=Path, default=Path("/app/work"))
    for key in ("index", "plan", "deck"):
        review.add_argument("--" + key, type=Path, required=True)
    review.add_argument("--draft", type=Path)
    review.add_argument("--review", type=Path)
    review.add_argument("--reuse-render", action="store_true")
    review.add_argument("--seconds-left", type=int, default=900,
                        help="remaining harness seconds if the harness started before begin")
    args = parser.parse_args()
    if args.action == "begin":
        return begin(args.case, args.out, args.work)
    return check(args)


if __name__ == "__main__":
    raise SystemExit(main())
