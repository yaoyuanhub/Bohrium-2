"""Validate talk inputs and build native PowerPoint and evidence companions."""

import argparse
import json
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from common import load, normalized, publish, sha256, write, write_json
from editorial import VISUAL_FIELDS, build_matrix, bullets_of, narrative_audit, number_index, select_numbers, title_of, validate_plan

CHECKS = ["fixed_count_time", "action_titles", "audience_goal_fit", "evidence_coverage",
          "visual_locator_binding", "key_number_coverage", "forward_reverse_coverage",
          "non_paper_section_narrative", "inclusion_exclusion", "qa_backup_answerability"]


class BuildError(Exception):
    pass


def read_json(path):
    try:
        return load(path)
    except (OSError, ValueError) as exc:
        raise BuildError(f"cannot read {path}: {exc}") from exc


def select_layout(presentation, page, index):
    from pptx.enum.shapes import PP_PLACEHOLDER
    layouts = [layout for master in presentation.slide_masters for layout in master.slide_layouts]
    wanted = page.get("layout")
    if wanted:
        part = str(wanted).lstrip("/")
        matching = [layout for layout in layouts if str(layout.part.partname).lstrip("/") == part]
        matching = matching or [layout for layout in layouts if layout.name == wanted]
        if len(matching) == 1:
            return matching[0]
        if matching:
            raise BuildError(f"layout {wanted!r} is ambiguous across slide masters; specify its part name")
        raise BuildError(f"slide {index} requests absent template layout {wanted!r}")
    if not layouts:
        raise BuildError("template has no slide layouts")
    if index == 1:
        cover = next((layout for layout in layouts if "title" in layout.name.lower() and "content" not in layout.name.lower()), None)
        if cover is not None:
            return cover
    return next((layout for layout in layouts if any(
        ph.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT} for ph in layout.placeholders
    )), layouts[min(6, len(layouts) - 1)])


def canonicalize_zip(path):
    target = path.with_suffix(".stable")
    with zipfile.ZipFile(path) as package, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as result:
        for filename in sorted(package.namelist()):
            info = zipfile.ZipInfo(filename)
            info.create_system = 0
            info.external_attr = 0o600 << 16
            result.writestr(info, package.read(filename), compress_type=zipfile.ZIP_DEFLATED)
    target.replace(path)


def set_size(paragraph, point_size):
    from pptx.util import Pt
    paragraph.font.size = Pt(point_size)
    for run in paragraph.runs:
        run.font.size = Pt(point_size)


def put_text(frame, lines, points):
    from pptx.util import Pt
    frame.clear()
    frame.word_wrap = True
    for index, line in enumerate(lines or [""]):
        paragraph = frame.add_paragraph() if index else frame.paragraphs[0]
        paragraph.text = str(line)
        paragraph.space_after = Pt(6)
        set_size(paragraph, points)


def textbox(slide, bounds, lines, points):
    shape = slide.shapes.add_textbox(*bounds)
    put_text(shape.text_frame, lines, points)
    return shape


def speaker_notes(page, evidence):
    visual = page.get("visual")
    caveat = str(page.get("uncertainty") or " ".join(row["uncertainty"] for row in evidence)).strip()
    sections = [
        str(page.get("speaker_notes", page.get("notes", ""))).strip(),
        f"Delivery claim: {page.get('claim', '')}" if page.get("kind") != "administrative" else "",
        f"Audience purpose: {page['audience_reason'].strip()}",
        f"Timing: {page['planned_seconds']} seconds; reserve time for the stated transition.",
    ]
    if isinstance(visual, dict):
        pointer = visual.get("pointer", visual.get("use", visual.get("locator")))
        if pointer:
            sections.append(f"Point at: {pointer}")
    sections.extend((f"Caveat: {caveat or 'No additional caveat beyond the cited source scope.'}",
                     f"Transition: {page['transition'].strip()}"))
    return "\n".join(filter(None, sections))


def photo_box(slide, path, bounds):
    from PIL import Image
    with Image.open(path) as image:
        image_w, image_h = image.size
    left, top, width, height = bounds
    scale = min(width / image_w, height / image_h)
    new_w, new_h = int(image_w * scale), int(image_h * scale)
    return slide.shapes.add_picture(str(path), left + (width - new_w) // 2,
                                    top + (height - new_h) // 2, new_w, new_h)


def add_page(presentation, page, index, ledger, numbers):
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.util import Inches
    inch = Inches
    master_layout = select_layout(presentation, page, index)
    slide = presentation.slides.add_slide(master_layout)
    width, height = presentation.slide_width, presentation.slide_height
    title = title_of(page)
    placeholder = slide.shapes.title
    if placeholder is None:
        textbox(slide, (inch(.55), inch(.30), width - inch(1.10), inch(.65)), [title], 28)
    else:
        put_text(placeholder.text_frame, [title], 28)
    sources = [ledger[key] for key in page["evidence_ids"]]
    visual = page.get("visual") or {}
    image_path = Path(visual["path"]) if visual.get("path") else None
    if image_path is not None and not image_path.is_file():
        raise BuildError(f"slide {index} visual is missing: {image_path}")
    left, top = inch(.65), inch(1.30)
    content_w, content_h = width - inch(1.30), height - inch(2.05)
    bounds = left, top, int(content_w * .5) if image_path else content_w, content_h - inch(.35)
    body = next((ph for ph in slide.placeholders if ph.placeholder_format.type in {
        PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE
    }), None)
    lines = bullets_of(page, ledger)
    if body is None:
        textbox(slide, bounds, lines, 18)
    else:
        body.left, body.top, body.width, body.height = bounds
        put_text(body.text_frame, lines, 18)
    if image_path is not None:
        picture = photo_box(slide, image_path, (left + int(content_w * .54), top, int(content_w * .46), content_h - inch(.25)))
        picture.name = f"Source visual slide {index:03d}"
    if sources:
        cites = " | ".join(f"{row['evidence_id']}: {row['source_id']} — {row['locator']}" for row in sources)
        textbox(slide, (left, height - inch(.62), content_w, inch(.35)), ["Sources: " + cites], 12)
    notes = speaker_notes(page, sources)
    notes_frame = slide.notes_slide.notes_text_frame
    if notes_frame is None:
        raise BuildError(f"slide {index} notes relationship has no notes placeholder")
    notes_frame.text = notes
    for paragraph in notes_frame.paragraphs:
        set_size(paragraph, 12)
    _, selected = select_numbers(page, numbers)
    evidence_map = {name: page.get(name) for name in ("claim", "story_role", "evidence_strength", "planned_seconds")}
    evidence_map.update(
        slide=index, kind=page.get("kind", "evidence"), action_title=title,
        evidence=[dict(evidence_id=row["evidence_id"], source_id=row["source_id"], locator=row["locator"], supports=row["proposition"]) for row in sources],
        key_numbers=[numbers[key] for key in selected], speaker_notes=notes,
        visual={key: visual[key] for key in VISUAL_FIELDS if key in visual} or None,
        uncertainty=str(page.get("uncertainty") or " ".join(e["uncertainty"] for e in sources)).strip()
        or "No additional uncertainty stated for this administrative page.",
    )
    receipt = dict(slide=index, title=title, layout=master_layout.name,
                   layout_part=str(master_layout.part.partname).lstrip("/"),
                   native_text_shapes=sum(1 for shape in slide.shapes if shape.has_text_frame and shape.text.strip()),
                   pictures=sum(1 for shape in slide.shapes if shape.shape_type == 13),
                   notes_characters=len(notes), evidence_ids=page["evidence_ids"])
    return evidence_map, receipt


def cover_docs(output, plan, qa, mapped):
    write(output / "speaker_notes.md", "# Speaker notes\n\n" + "\n\n".join(
        f"## Slide {row['slide']} — {row['action_title']}\n\n{row['speaker_notes']}" for row in mapped) + "\n")
    decisions = ["# Editorial decisions"]
    for row in plan["decisions"]:
        decisions.extend(["", f"## {row['candidate']}", row["decision"], row["rationale"], row["disposition"],
                          ", ".join(row.get("evidence_ids", [])) or "No assigned evidence ID."])
    write(output / "editorial_decisions.md", "\n".join(decisions) + "\n")
    if qa is None:
        return
    questions, backups = ["# Source-bound Q&A"], ["# Backup specifications"]
    for row in qa["questions"]:
        sources = " | ".join(f"{s['source_id']} — {s['locator']}" for s in row["sources"])
        questions.extend(["", f"## {row['id']} — {row['question']}", row["challenge_type"], row["answerability"],
                          " ".join(row["answer_points"]), sources, row["uncertainty"], f"Backup {row['backup_slide']}"])
    for row in qa["backup_slides"]:
        sources = " | ".join(f"{s['source_id']} — {s['locator']}" for s in row["sources"])
        backups.extend(["", f"## {row['id']} — {row['claim']}", row["speaker_notes"], sources, row["uncertainty"]])
    write(output / "qa.md", "\n".join(questions) + "\n")
    write(output / "backup_slides.md", "\n".join(backups) + "\n")


def build_deck(plan, ledger, template, output, qa=None):
    try:
        import pptx
        from PIL import Image  # verify builder's image dependency before starting
    except ImportError as exc:
        raise BuildError(f"python-pptx or Pillow unavailable: {exc}") from exc
    if template and not template.is_file():
        raise BuildError(f"actual template is missing: {template}")
    presentation = pptx.Presentation(str(template)) if template else pptx.Presentation()
    slide_ids = presentation.slides._sldIdLst
    for original in list(slide_ids):
        presentation.part.drop_rel(original.rId)
        slide_ids.remove(original)
    props = presentation.core_properties
    props.created = props.modified = datetime(2000, 1, 1)
    props.revision = 1
    props.last_modified_by = ""
    props.title = str(plan.get("case_id", "Research talk"))
    props.subject = "Talk plan and source evidence"
    props.comments = "Editable slide objects with source scope recorded in speaker notes."
    numbers = number_index(ledger, [])
    mapped, receipts = [], []
    for index, page in enumerate(plan["slides"], 1):
        evidence, receipt = add_page(presentation, page, index, ledger, numbers)
        mapped.append(evidence)
        receipts.append(receipt)
    path = output / "presentation.pptx"
    presentation.save(path)
    canonicalize_zip(path)
    write_json(output / "evidence_map.json", {"slides": mapped})
    write_json(output / "evidence_matrix.json", build_matrix(plan, ledger, qa, mapped))
    cover_docs(output, plan, qa, mapped)
    return dict(status="pass", pptx=path.name, pptx_sha256=sha256(path), slides=receipts,
                slide_count=len(mapped), total_seconds=plan["constraints"]["total_seconds"],
                template_mode="actual_template" if template else "library_default_noncompliant_if_template_required",
                template_sha256=sha256(template) if template else None,
                environment={"python": sys.version.split()[0], "python-pptx": pptx.__version__},
                scope="Editable build only. Export and source review are separate checks.")


def check_inputs(args):
    plan, ledger = read_json(args.plan), read_json(args.ledger)
    qa = read_json(args.qa) if args.qa else None
    errors, warnings, records = validate_plan(plan, ledger, qa)
    narrative = narrative_audit(plan)[0] if isinstance(plan, dict) else {}
    report = dict(status="fail" if errors else "pass", errors=errors, warnings=warnings, narrative_audit=narrative)
    return plan, records, qa, report


def command_check(args):
    _, _, _, report = check_inputs(args)
    report["checks"] = CHECKS
    write_json(args.report, report)
    for error in report["errors"]:
        print(f"FAIL: {error}", file=sys.stderr)
    return int(bool(report["errors"]))


def command_build(args):
    plan, records, qa, report = check_inputs(args)
    output = args.output_dir
    inputs = {"plan": args.plan, "ledger": args.ledger, "qa": args.qa}
    report["inputs"] = {key: str(path) if path else None for key, path in inputs.items()}
    report["input_sha256"] = {key: sha256(path) if path else None for key, path in inputs.items()}
    if report["errors"]:
        write_json(output / "build_report.json", report)
        for error in report["errors"]:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".deck-") as directory:
            stage = Path(directory)
            report.update(build_deck(plan, records, args.template, stage, qa))
            write_json(stage / "build_report.json", report)
            log = Path("versions/change_log.jsonl")
            (stage / log).parent.mkdir()
            if (output / log).is_file():
                shutil.copyfile(output / log, stage / log)
            record = dict(version="deterministic-build", change="Built editable pages and evidence companions",
                          reason="Apply the fixed audience plan", files=["presentation.pptx", "evidence_map.json",
                          "evidence_matrix.json", "speaker_notes.md", "build_report.json"],
                          affected_slides=list(range(1, len(plan["slides"]) + 1)), status="built_export_pending")
            with (stage / log).open("a", encoding="utf-8", newline="\n") as writer:
                writer.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            members = sorted(file for file in stage.rglob("*") if file.is_file())
            publish([(file, output / file.relative_to(stage)) for file in members])
    except BuildError:
        raise
    except Exception as exc:
        raise BuildError(f"build could not publish the deck: {exc}") from exc
    print(f"PASS: built {len(plan['slides'])} editable slides")
    return 0


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="operation", required=True)
    for name, action in (("editorial-check", command_check), ("build", command_build)):
        sub = commands.add_parser(name)
        sub.add_argument("--plan", required=True, type=Path)
        sub.add_argument("--ledger", required=True, type=Path)
        sub.add_argument("--qa", type=Path)
        if name == "build":
            sub.add_argument("--template", type=Path)
            sub.add_argument("--output-dir", required=True, type=Path)
        else:
            sub.add_argument("--report", required=True, type=Path)
        sub.set_defaults(action=action)
    args = cli.parse_args()
    try:
        return args.action(args)
    except (OSError, ValueError, BuildError) as exc:
        if getattr(args, "output_dir", None):
            write_json(args.output_dir / "build_report.json", dict(status="fail", errors=[str(exc)], warnings=[]))
        print(f"BUILD ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
