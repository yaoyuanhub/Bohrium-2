"""Build an evidence-bound editable presentation. No network, external model or hidden inputs."""
import argparse
import json
from pathlib import Path
import uuid
import subprocess
import sys
import tempfile
import time
import platform
import importlib.metadata

from paper import inventory, read, save, sha, input_path
from story import compose, blank, notes, contract, merge
from publish import publish, replace_set, file_in

HERE = Path(__file__).resolve().parent


def run_checks(folder, body, work):
    commands = [
        ["validate_result.py", "result.json"],
        ["validate_pptx.py", body["deck_file"], "--result", "result.json"],
        ["validate_notes.py", "--notes", body["notes_file"], "--result", "result.json"],
    ]
    reports = []
    for line in commands:
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(HERE / line[0]), *line[1:]],
            capture_output=True,
            cwd=folder,
            encoding="utf8",
            timeout=40,
        )
        reports.append([line[0], proc.returncode, proc.stdout + proc.stderr])
        save(work / "checks.json", reports)
        if proc.returncode:
            raise ValueError(reports[-1][2][:500])


def files_for(body, plan):
    names = {"deck_file": "deck.pptx", "notes_file": "slides.md", "render_file": "deck.pdf"}
    for key, default in names.items():
        raw = plan.get("files", {}).get(key, default)
        if (
            not raw
            or Path(raw).name != raw
            or "/" in raw
            or "\\" in raw
            or ":" in raw
            or Path(raw).suffix.lower() != Path(default).suffix
        ):
            raise ValueError("use simple output filenames with correct extensions")
        names[key] = raw
    return names


def inputs(root):
    return {
        p.relative_to(root).as_posix(): sha(p)
        for p in root.rglob("*")
        if p.is_file() and p.resolve().is_relative_to(root)
    }


def build(root, case, plan_path, work, out):
    doc = blank(case)
    result = out / "result.json"
    body = doc["result"]
    t = time.perf_counter()
    run_id = uuid.uuid4().hex
    save(work / "current.json", {"run": run_id, "stage": "building"})
    with tempfile.TemporaryDirectory(dir=work) as temp:
        folder = Path(temp).resolve()
        completed = []
        try:
            plan = read(plan_path)
            before = inputs(root)
            names = files_for(body, plan)
            ev = compose(doc, root, case, plan, work)
            from deck import generate
            import fitz

            ppt = folder / names["deck_file"]
            md = folder / names["notes_file"]
            fixed, starter = generate(root, work, doc, case, plan, ev, ppt)
            md.write_text(notes(doc), encoding="utf8")
            completed.extend([ppt, md])
            body.update(names)
            body["content_map"] = [
                {
                    k: s[k]
                    for k in ("slide_id", "native_id", "layout_ref", "claim", "evidence_refs", "objects")
                }
                for s in body["slides"]
            ]
            body["runtime"] = {
                "python": platform.python_version(),
                "pptx": importlib.metadata.version("python-pptx"),
                "pdf": importlib.metadata.version("PyMuPDF"),
                "office": {},
            }
            doc["change_record"].append(
                {
                    "step": "compose",
                    "reason": "edit source deck" if starter else "build in measured layouts",
                    "protected": sorted(fixed),
                }
            )
            staged = folder / "result.json"
            save(staged, doc)
            opts = dict(case)
            if starter:
                opts["starter_path"] = starter
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                publish(doc, opts, root, folder, work, fixed, Path(tmp), staged)
            completed.append(folder / names["render_file"])
            with fitz.open(completed[-1]) as pdf:
                body["runtime"]["office"] = {"producer": pdf.metadata.get("producer", "unknown")}
            receipt = read(work / "publish.json")
            body["render_info"] = {
                "pages": receipt["pages"],
                "pdf_sha256": receipt["pdf_sha256"],
                "deck_sha256": receipt["deck_sha256"],
            }
            merge(body, plan.get("result_extra", {}))
            contract(case, doc)
            doc[
                "status_reason"
            ] = "Real export available. Review every page, source mapping and contract before approval."
            if plan.get("outstanding"):
                doc["status_reason"] += " Unresolved: " + str(plan["outstanding"])
                doc["uncertainty"]["uncertain"].append(str(plan["outstanding"]))
            save(staged, doc)
            run_checks(folder, body, work)
            if before != inputs(root):
                raise ValueError("source material changed during build")
            report = {
                "case_id": case["case_id"],
                "inputs": before,
                "plan": sha(plan_path),
                "files": {f.name: sha(f) for f in [*completed, staged]},
                "preview": receipt["preview"],
                "seconds": round(time.perf_counter() - t, 2),
                "png": {f.name: sha(f) for f in (work / receipt["preview"]).glob("page-*.png")},
            }
            report["run"] = run_id
            save(folder / "review.json", report)
            save(folder / "current.json", {"run": run_id, "stage": "ready"})
            replace_set(
                [(path, out / path.name) for path in completed]
                + [
                    (staged, result),
                    (folder / "review.json", work / "review.json"),
                    (folder / "current.json", work / "current.json"),
                ]
            )
            print(
                f"Draft ready in {out}. Review all {len(report['png'])} pages at {work/report['preview']}."
            )
            return 0
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            doc["status_reason"] = message
            doc["uncertainty"]["uncertain"].append(message)
            if not completed:
                doc["status"] = "failed" if not doc["evidence"] else "partial"
            if len(completed) < 3:
                body["render_file"] = ""
            if len(completed) < 2:
                body.update(deck_file="", notes_file="")
            # Do not mix any older output with a later failed attempt.
            save(work / "current.json", {"run": run_id, "stage": "failed", "reason": message})
            save(work / "last-error.json", doc)
            if not result.exists() or not read(result).get("result", {}).get("deck_file"):
                save(folder / "incomplete.json", doc)
                replace_set(
                    [(p, out / p.name) for p in completed] + [(folder / "incomplete.json", result)]
                )
            print(
                f"Review required: {message}. See {work/'last-error.json'}. Earlier delivered versions are retained."
            )
            return 1


def approve(root, case, plan_path, work, out, review):
    if not review or not review.strip():
        raise ValueError("describe your visual and scientific review")
    rec = read(work / "review.json")
    if read(work / "current.json") != {"run": rec["run"], "stage": "ready"}:
        raise ValueError("latest build is not ready; do not approve earlier output")
    if (
        rec["case_id"] != case["case_id"]
        or rec["inputs"] != inputs(root)
        or sha(plan_path) != rec["plan"]
    ):
        raise ValueError("case, source files or plan changed; rebuild")
    for name, digest in rec["files"].items():
        if sha(file_in(out, name)) != digest:
            raise ValueError("changed or already approved: " + name)
    for name, digest in rec["png"].items():
        if sha(file_in(work, rec["preview"] + "/" + name)) != digest:
            raise ValueError("page preview changed")
    doc = read(out / "result.json")
    if not rec["png"] or len(rec["png"]) != len(doc["result"]["slides"]):
        raise ValueError("missing page previews")
    if read(plan_path).get("outstanding"):
        raise ValueError("resolve outstanding items or retain partial")
    doc.update(status="success", status_reason="")
    doc["change_record"].append({"step": "author_review", "reason": review})
    contract(case, doc)
    save(out / "result.json", doc)
    save(work / "current.json", {"run": rec["run"], "stage": "approved"})
    print("Finalized", out / "result.json")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["inspect", "build", "approve"])
    p.add_argument("--input", type=Path, default=Path("/input"))
    p.add_argument("--work", type=Path, default=Path("/app/work"))
    p.add_argument("--output", type=Path, default=Path("/app/output"))
    p.add_argument("--plan", type=Path)
    p.add_argument("--show", nargs="*", default=[], help="document:page pairs, 1 based")
    p.add_argument("--review", help="specific observations from page and paper review")
    args = p.parse_args()
    root, work, out = [x.resolve() for x in (args.input, args.work, args.output)]
    if (
        any(a.is_relative_to(b) for a in (root, work, out) for b in (root, work, out) if a != b)
        or len({root, work, out}) < 3
    ):
        raise ValueError("use distinct non-nested input, work and output folders")
    case = read(input_path(root, "case.json"))
    if not case.get("case_id"):
        raise ValueError("missing case_id")
    work.mkdir(parents=True, exist_ok=True)
    if args.command == "inspect":
        print(json.dumps(inventory(root, work, case, args.show), ensure_ascii=False))
        return 0
    out.mkdir(parents=True, exist_ok=True)
    plan = args.plan or work / "plan.json"
    if (out / "result.json").exists() and read(out / "result.json").get("case_id") != case["case_id"]:
        raise ValueError("use a clean output folder for each case")
    if args.command == "build":
        return build(root, case, plan, work, out)
    approve(root, case, plan, work, out, args.review)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
