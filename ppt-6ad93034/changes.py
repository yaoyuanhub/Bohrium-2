"""Apply explicit changes to a single in-memory copy; never search other pages."""
from pathlib import Path
from pptx import Presentation
from deckio import categories, series, distinct, digest, dump, load
from compose import table, chart, shape_box, chart_data


def select(slide, action, fits):
    matches = [shape for i, shape in enumerate(slide.shapes)
               if ("shape_index" not in action or i == action["shape_index"]) and fits(shape)]
    if len(matches) != 1:
        raise ValueError(f"expected one matching top-level object, got {len(matches)}")
    return matches[0]


def splice(frame, before, after):
    if not before:
        raise ValueError("before cannot be empty")
    hits = []
    for p in frame.paragraphs:
        text = "".join(run.text for run in p.runs)
        if before in text:
            hits.append((p, text))
    if len(hits) != 1 or hits[0][1].count(before) != 1:
        raise ValueError("need one non-overlapping match in exactly one paragraph")
    p, text = hits[0]
    start = text.index(before)
    end = start + len(before)
    pos = 0
    for run in p.runs:
        value = run.text
        nxt = pos + len(value)
        if value and pos < end and nxt > start:
            prefix = value[:start - pos] + after if pos <= start else ""
            suffix = value[end - pos:] if nxt > end else ""
            run.text = prefix + suffix
        pos = nxt


def apply(deck, action):
    number, kind = action["page"], action["type"]
    if not isinstance(number, int) or not 1 <= number <= len(deck.slides):
        raise ValueError(f"invalid page: {number!r}")
    slide = deck.slides[number - 1]
    if kind == "replace_text":
        before = action["before"]
        shape = select(slide, action, lambda s: s.has_text_frame and before in s.text)
        splice(shape.text_frame, before, action["after"])
    elif kind == "table_cell":
        obj = select(slide, action, lambda s: s.has_table)
        cell = obj.table.cell(action["row"], action["column"])
        if cell.text != action["before"]:
            raise ValueError("old value must match the entire cell")
        splice(cell.text_frame, action["before"], action["after"])
    elif kind == "notes":
        frame = slide.notes_slide.notes_text_frame
        before = action.get("before")
        if before and before not in frame.text:
            raise ValueError("notes do not contain before")
        frame.text = frame.text.replace(before, action["after"]) if before else action["after"]
    elif kind == "chart_data":
        obj = select(slide, action, lambda s: s.has_chart).chart
        old_labels, old_series = action["before_categories"], action["before_series"]
        if categories(obj) != old_labels or series(obj) != old_series:
            raise ValueError("ordered chart snapshot does not match")
        if len(action["series"]) != len(old_series):
            raise ValueError("cannot change the series count")
        obj.replace_data(chart_data(action))
    elif kind in ("add_table", "add_bar"):
        box = shape_box(action.get("box", [7.0, 1.6, 5.0, 4.5]))
        if kind == "add_table":
            table(slide, box, action["rows"])
        else:
            chart(slide, box, "bar", action)
    else:
        raise ValueError(f"unsupported action {kind!r}")


def revise(source, edits, output):
    distinct(output, source, edits)
    report = Path(str(output) + ".report.json")
    distinct(report, source, edits)
    deck = Presentation(str(source))
    actions = load(edits)
    if not isinstance(actions, list):
        raise TypeError("edits must be a JSON array")
    changes = []
    for i, action in enumerate(actions, 1):
        try:
            apply(deck, action)
        except Exception as error:
            raise ValueError(f"action {i}: {type(error).__name__}: {error}") from error
        changes.append({k: action.get(k) for k in ("page", "type", "evidence")})
    output.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(output))
    dump(report, dict(start_sha256=digest(source), updated_sha256=digest(output),
                      edits_sha256=digest(edits), changes=changes, slide_count=len(deck.slides)))
    return dict(status="revised", changes=len(changes), output=str(output))

