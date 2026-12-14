"""Source-to-slide planning, DrawingML construction and presentation inspection."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape


_SCHEMA = "http://schemas.openxmlformats.org/"
NS_A = _SCHEMA + "drawingml/2006/main"
NS_R = _SCHEMA + "officeDocument/2006/relationships"
NS_P = _SCHEMA + "presentationml/2006/main"
NSD = " ".join(f'xmlns:{prefix}="{url}"' for prefix, url in zip("arp", (NS_A, NS_R, NS_P)))
LADDER = (24, 20, 18, 16, 14, 12)
CJK = re.compile("[一-鿿]")
KEYH = set("""abstract acknowledgements approach background conclusion conclusions discussion
evaluation experiments futurework introduction limitations materialsandmethods methodology
methods motivation references relatedwork result results summary""".split())
_NUMBERING = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s+|[IVXLC]+\.\s+)")


def clip(s, n=200):
    line = " ".join(str(s).split())
    if len(line) > n:
        return line[:n-1] + "…"
    return line


def nk(k):
    return "".join(re.findall("[a-z0-9]+", str(k).lower()))


def xesc(s):
    return escape(str(s))


def pdf_text(p):
    converter = shutil.which("pdftotext")
    if converter:
        try:
            run = subprocess.run([converter, "-layout", str(p), "-"], capture_output=True, timeout=150)
            text = run.stdout.decode(errors="replace")
            if len(text.strip()) >= 201:
                return text.replace("\x0c", "\n<<P>>\n"), "pdftotext"
        except Exception:
            pass
    return "", "no-pdf-text-tool"


def read_any(p):
    path = Path(p)
    ext = path.suffix.casefold()
    if ext == ".pdf":
        return pdf_text(path)
    if ext == ".docx":
        try:
            with zipfile.ZipFile(path) as doc:
                xml = doc.read("word/document.xml").decode(errors="replace")
            return re.sub("<[^>]+>", "", xml.replace("</w:p>", "\n")), "docx"
        except Exception:
            return "", "unreadable"
    for codec in ["utf-8", "latin-1"]:
        try:
            return path.read_text(encoding=codec, errors="replace"), f"text-{codec}"
        except Exception:
            continue
    return "", "unreadable"


def is_head(s):
    s = s.strip()
    if not 0 < len(s) <= 96 or s[-1] in ".;,。；，:":
        return False
    words = len(s.split())
    return (s.startswith("#") or bool(_NUMBERING.match(s) and words <= 12)
            or nk(s) in KEYH or s.isupper() and 1 <= words <= 8)


def sents(t):
    line = " ".join(str(t).split())
    pieces = re.split(r"(?<=[。！？.!?])\s+", line)
    return [p for p in pieces if len(p) >= 18 and not re.fullmatch(r"[%\d.\s]+", p)]


def outline(text):
    sections = []
    for page, text_page in enumerate(text.split("<<P>>"), 1):
        for block in re.split(r"\n\s*\n", text_page):
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if not lines:
                continue
            heading = ""
            if is_head(lines[0]):
                heading = clip(_NUMBERING.sub("", lines.pop(0).lstrip("#").strip()), 70)
            sentences = sents(" ".join(lines))
            if heading or not sections:
                inferred = not bool(heading)
                label = heading or clip(next(iter(sentences), "Overview"), 60)
                sections.append(dict(title=label, inferred=inferred, units=[]))
            if sentences:
                units = sections[-1]["units"]
                units.append(dict(page=page, para=len(units)+1, sents=sentences))
    return [section for section in sections if section["units"]]


_SCORE_RULES = [
    (2, re.compile(r"\d")),
    (2, re.compile(r"[%±×]|p\s*[<=]|CI|n\s*=|mmol|(?:mg|nm)\b")),
    (1, re.compile(r"\b(?:we|our|this study|significant|increas|decreas|report)\w*\b", re.I)),
    (2, re.compile(r"(?:fig(?:ure)?\.?|table)\s*\d", re.I)),
]


def score(t):
    return sum(points for points, pattern in _SCORE_RULES if pattern.search(t)) - int(len(t) > 260)


def pick_bullets(units, cap=5, ml=210, exclude=None):
    candidates = [(quote, section["title"], unit) for section, unit in units for quote in unit["sents"]]
    candidates.sort(key=lambda row: score(row[0]), reverse=True)
    seen = set(exclude or [])
    selected = []
    for quote, heading, unit in candidates:
        key = nk(quote)[:60]
        if key in seen:
            continue
        seen.add(key)
        page, para = unit["page"], unit["para"]
        selected.append(dict(text=clip(quote, ml), quote=quote, sec=heading, page=page,
                             locator=f"§{heading} ¶{int(para)} / p.{int(page)}"))
        if len(selected) >= cap:
            break
    return selected


def fit(items, rect, min_pt, nominal):
    if not rect:
        return nominal, items, False
    left, top, right, bottom = rect
    width = (right-left) / 12700 * .90
    height = (bottom-top) / 12700 * .86
    maximum = max(min_pt, nominal)
    sizes = [pt for pt in LADDER if min_pt <= pt <= maximum] or [max(14, min_pt)]

    def occupied(words, columns):
        return sum(max(1, math.ceil(len(word) / columns)) for word in words)

    for pt in sizes:
        columns = max(8, int(width / (pt * .92)))
        rows = max(2, int(height / (pt * 1.32)))
        if occupied(items, columns) <= rows:
            return pt, items, False
    total = sum(map(len, items)) or 1
    trimmed = [clip(word, max(24, int(columns*rows*len(word)/total))) for word in items]
    return pt, trimmed, occupied(trimmed, columns) > rows


def _xml(tag, child=None, **attrs):
    first = "<" + tag + "".join(f' {key}="{val}"' for key,val in attrs.items())
    return first + ("/>" if child is None else f">{child}</{tag}>")


def _paragraph_settings(bullets):
    return _xml("a:pPr", "" if bullets else _xml("a:buNone"), lvl=0)


def run_xml(t, sz=None, b=False):
    properties = dict(lang="zh-CN" if CJK.search(str(t)) else "en-US", dirty=0)
    if sz:
        properties["sz"] = int(sz*100)
    if b:
        properties["b"] = 1
    return _xml("a:r", _xml("a:rPr", **properties) + _xml("a:t", xesc(t)))


def body_xml(items, sz=None, bullet=True):
    blocks = [_xml("a:p", _paragraph_settings(bullet) + run_xml(t, sz)) for t in items]
    return "".join(blocks) or _xml("a:p")


def pnum_p(n):
    token = hashlib.sha256(f"pnum{int(n)}".encode()).digest()[:16]
    field_id = "{" + str(uuid.UUID(bytes=token)).upper() + "}"
    content = _xml("a:rPr", lang="en-US") + _xml("a:t", str(int(n)))
    return _xml("a:p", _paragraph_settings(False) + _xml("a:fld", content, id=field_id, type="slidenum"))


def ph_attr(ph):
    if not ph:
        return ""
    options = {"type": ph["type"]}
    if ph["idx"] not in [None, "0", ""]:
        options["idx"] = ph["idx"]
    return _xml("p:ph", **options)


def _identity(sid, name):
    return _xml("p:cNvPr", id=int(sid), name=name)


def _shape_body(properties, inner):
    return _xml("p:txBody", properties + _xml("a:lstStyle") + inner)


def _transform(rect):
    x, y, x2, y2 = rect
    anchor = _xml("a:off", x=int(x), y=int(y))
    size = _xml("a:ext", cx=int(x2-x), cy=int(y2-y))
    return _xml("a:xfrm", anchor+size)


def _box_geometry(rect):
    return _transform(rect) + _xml("a:prstGeom", _xml("a:avLst"), prst="rect")


def sp(sid, ph, inner):
    meta = _identity(sid, ph["type"] if ph else "TextBox")
    meta += _xml("p:cNvSpPr", _xml("a:spLocks", noGrp=1)) + _xml("p:nvPr", ph_attr(ph))
    return _xml("p:sp", _xml("p:nvSpPr", meta) + _xml("p:spPr") + _shape_body(_xml("a:bodyPr"), inner))


def tb(sid, rect, inner):
    meta = _identity(sid, f"TextBox {int(sid)}") + _xml("p:cNvSpPr", txBox=1) + _xml("p:nvPr")
    geometry = _xml("p:spPr", _box_geometry(rect) + _xml("a:noFill"))
    style = _xml("a:bodyPr", _xml("a:normAutofit"), wrap="square")
    return _xml("p:sp", _xml("p:nvSpPr", meta) + geometry + _shape_body(style, inner))


def pic(sid, rect, rid, ph, name="Figure"):
    meta = _identity(sid, xesc(name).replace('"', ''))
    meta += _xml("p:cNvPicPr", _xml("a:picLocks", noChangeAspect=1)) + _xml("p:nvPr", ph_attr(ph))
    fill = _xml("a:blip", **{"r:embed":rid}) + _xml("a:stretch", _xml("a:fillRect"))
    return _xml("p:pic", _xml("p:nvPicPr", meta) + _xml("p:blipFill", fill) + _xml("p:spPr", _box_geometry(rect)))


def _group():
    meta = _identity(1, "") + _xml("p:cNvGrpSpPr") + _xml("p:nvPr")
    frames = "".join(_xml("a:"+part, **attrs) for part, attrs in
                     [("off", dict(x=0, y=0)), ("ext", dict(cx=0, cy=0)),
                      ("chOff", dict(x=0, y=0)), ("chExt", dict(cx=0, cy=0))])
    return _xml("p:nvGrpSpPr", meta) + _xml("p:grpSpPr", _xml("a:xfrm", frames))


GRP = _group()


def sld_xml(shapes):
    content = _xml("p:cSld", _xml("p:spTree", GRP+shapes))
    color = _xml("p:clrMapOvr", _xml("a:masterClrMapping"))
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n' + f"<p:sld {NSD}>{content}{color}</p:sld>"


def img_dims(b):
    number = lambda pos, length: int.from_bytes(b[pos:pos+length], "big")
    if b.startswith(bytes.fromhex("89504E470D0A1A0A")):
        return number(16, 4), number(20, 4)
    if not b.startswith(b"\xff\xd8"):
        return None
    cursor = 2
    while cursor + 9 < len(b):
        if b[cursor] != 255:
            cursor += 1
            continue
        marker = b[cursor+1]
        if marker in range(192, 195):
            return number(cursor+7, 2), number(cursor+5, 2)
        cursor += 2 + (0 if marker in {1, *range(208, 218)} else number(cursor+2, 2))
    return None


def fit_rect(rect, iw, ih):
    x, y, right, bottom = rect
    width, height = right-x, bottom-y
    if iw and ih:
        scale = min(width/float(iw), height/float(ih))
        target = int(iw*scale), int(ih*scale)
    else:
        target = int(width*.9), int(height*.9)
    w, h = target
    return x+(width-w)//2, y+(height-h)//2, x+(width+w)//2, y+(height+h)//2


def labels(cn):
    names = ("汇报大纲", "结论与展望") if cn else ("Outline", "Conclusions")
    return dict(zip(("outline", "closing"), names))


def build_plan(secs, n, nfig):
    pool = [(s,u) for s in secs for u in s["units"]]
    total = len(pool)
    if not total:
        return [dict(role="title"), dict(role="closing")]
    figure = bool(nfig and n >= 6)
    count = max(1, min(total, n-3-int(figure)))

    def assemble(include_fig):
        body = [dict(role="content", sec=pool[i*total//count:(i+1)*total//count]) for i in range(count)]
        return ([dict(role="title"), dict(role="outline")] + body
                + ([dict(role="picture")] if include_fig else []) + [dict(role="closing")])

    slides = assemble(figure)
    for optional in ("outline", "picture"):
        if len(slides) > n:
            slides = [s for s in slides if s["role"] != optional]
    while count > 1 and len(slides) > n:
        count -= 1
        slides = assemble(False)
    while count < total and len(slides) < n:
        count += 1
        slides = assemble(figure)
    spare = n-len(slides)
    output, dividers = [], set()
    for item in slides:
        if item["role"] == "content" and len(dividers) < spare:
            section = item["sec"][0][0]
            if section["title"] not in dividers:
                dividers.add(section["title"])
                output.append(dict(role="section", sec=[section]))
        output.append(item)
    return output[:n]


def fig_caption(txt):
    figure = r"(?:Fig(?:ure|\.)?|图)\s*\d+"
    for expression in [r"(?m)^\s*"+figure+r"[.:]?\s*.{10,300}$", figure+r"[^.\n]{5,240}"]:
        m = re.search(expression, txt)
        if m:
            return clip(m[0], 210)
    return ""


def _section_record(section):
    title = section["title"]
    page = section["units"][0]["page"]
    return dict(quote=title, locator=f"§{title} p.{int(page)}", kind="section_heading")


def _populate_sentences(page, choices, default=None):
    page["claim"] = choices[0]["quote"] if choices else (default or "")
    page["bullets"] = [c["text"] for c in choices] or ([default] if default is not None else [])
    page["evidence"] = [dict(quote=c["quote"], locator=c["locator"], kind="sentence") for c in choices]


def _conclusion_choices(sections, used):
    preferred = [s for s in sections if re.search("discussion|conclusion|summary|outlook|结论|总结|展望", s["title"], re.I)]
    first = sections[:1]
    for section in preferred + first + sections[-1:]:
        choices = pick_bullets([(section,u) for u in section["units"]], cap=3, exclude=used)
        if choices:
            return choices
    return pick_bullets([(s,u) for s in ((preferred+first) or sections) for u in s["units"]], cap=3)


def page_specs(d, wo, txt, title, lb):
    sections = outline(txt)
    plan = build_plan(sections, int(wo["slides"] or 10), bool(d["figures"]))
    result, used = [], set()
    for number, entry in enumerate(plan, 1):
        role = entry["role"]
        page = dict(n=number, role=role, title="", sub="", bullets=[], evidence=[], notes=[],
                    fig=None, layout=None, deviation=None, claim="")
        if role == "title":
            page.update(title=title, claim=title, sub=clip(wo.get("audience") or
                        (Path(d["paper"]).name if d["paper"] else ""), 80))
        elif role == "outline":
            page.update(title=lb["outline"], claim="按正文章节顺序展开",
                        bullets=[f"{n}. {s['title']}" for n,s in enumerate(sections[:7], 1)],
                        evidence=[_section_record(s) for s in sections[:7]])
        elif role == "section":
            section = entry["sec"][0]
            page.update(title=clip(section["title"],60), claim=section["title"],
                        evidence=[_section_record(section)] if section.get("units") else [])
        elif role == "content":
            page["title"] = clip(" / ".join(dict.fromkeys(s["title"] for s,u in entry["sec"])), 70)
            _populate_sentences(page, pick_bullets(entry["sec"]))
        elif role == "picture":
            caption, asset = fig_caption(txt), d["figures"][0]
            file = Path(asset)
            page.update(fig=asset, title=clip(caption,70) if caption else f"{lb['closing']} · {file.stem}",
                        claim=caption or file.name, bullets=[caption] if caption else [],
                        evidence=[dict(quote=caption, locator=f"caption in text; file {file.name}",
                                       kind="figure_caption")] if caption else [],
                        deviation=None if caption else "figure_embedded_without_verbatim_caption")
        else:
            page["title"] = lb["closing"]
            _populate_sentences(page, _conclusion_choices(sections, used), lb["closing"])
        evidence = page["evidence"]
        used.update(nk(x["quote"])[:60] for x in evidence if x["quote"])
        refs = "、".join(dict.fromkeys(x["locator"] for x in evidence))[:150]
        note = "封面页：口头介绍题目与本次汇报的主线。"
        if refs:
            prefix = "封面页。" if role == "title" else ""
            note = f"讲稿：{prefix}本页要点逐字引自 {refs}；先给结论再指向证据。"
        page["notes"] = [note]
        result.append(page)
    return result, sections


def rels_of(zf, part):
    directory, file = part.rsplit("/", 1)
    path = f"{directory}/_rels/{file}.rels"
    if path not in zf.namelist():
        return {}
    xml = zf.read(path).decode(errors="replace")
    result = {}
    for fields in re.findall(r"<Relationship\b([^>]*)/>", xml):
        row = dict(re.findall(r'(\w+)="([^"]*)"', fields))
        result[row.get("Id")] = row.get("Type",""), row.get("Target","")
    return result


def pdf_pages(p):
    try:
        data = Path(p).read_bytes()
    except Exception:
        return 0, False
    if not data.startswith(b"%PDF"):
        return 0, False
    counts = map(int, re.findall(rb"/Count\s+(\d+)", data))
    leaves = len(re.findall(rb"/Type\s*/Page[^s]", data))
    return max([leaves, *counts]), True


def _check_slides(archive, names):
    slides = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                    key=lambda name: int(re.search(r"(\d+)\.xml$",name)[1]))
    no_rel, missing, untitled = [], [], []
    used = available = 0
    for index, member in enumerate(slides, 1):
        target = next((target for kind,target in rels_of(archive, member).values()
                       if kind.endswith("/slideLayout")), None)
        if target is None:
            no_rel.append(index)
        elif target.replace("../","ppt/") not in names:
            missing.append(index)
        text = archive.read(member).decode(errors="replace")
        placeholders = len(re.findall(r"<p:ph\b", text))
        used += min(placeholders,len(re.findall(r"<a:t>[^<]",text)))
        available += max(1,placeholders)
        if not re.search(r'type="(?:title|ctrTitle)"', text):
            untitled.append(index)
    details = dict(slides_with_layout_ref=len(slides)-len(no_rel), missing_layout_rel=no_rel,
                   layout_parts_missing=missing, layout_ids_exist=not missing)
    return len(slides), details, round(used/available,3) if available else None, untitled


def _batch(pages, titles_missing):
    numbers = [str(p.get("page_number_text") or "") for p in pages]
    rendered = any(numbers)
    footers = sorted({p["footer"] for p in pages if p.get("footer")})
    pts = sorted({p["body_pt"] for p in pages if p.get("body_pt")})
    return dict(footer_texts=footers, footer_uniform=len(footers)<=1,
                page_numbers_sequential=(numbers == list(map(str,range(1,len(pages)+1)))) if rendered else None,
                page_numbers_rendered=rendered,
                note="" if rendered else "page numbers need a sldNum placeholder in the template layout",
                title_placeholder_all_slides=not titles_missing, font_scale_levels=pts,
                freetext_boxes=sum(int(p.get("freetext") or 0) for p in pages))


def check(out, ctx):
    folder = Path(out)
    deck = folder / "presentation.pptx"
    def error(detail):
        return {"failures":[detail], "warnings":[], "pass":False}

    if not deck.exists():
        return error("presentation.pptx missing")
    try:
        opened = zipfile.ZipFile(deck)
    except Exception as exc:
        return error(f"pptx unreadable: {exc}")

    failures = []
    with opened as archive:
        names = archive.namelist()
        n, inheritance, rate, untitled = _check_slides(archive, names)
        for key in ("master_sha256", "theme_sha256"):
            for member, digest in (ctx.get(key) or {}).items():
                if member not in names:
                    failures.append(member+" absent")
                elif hashlib.sha256(archive.read(member)).hexdigest() != digest:
                    failures.append(member+" modified")
        inheritance.update(master_sha256_unchanged=all("master" not in f for f in failures),
                           theme_sha256_unchanged=all("theme" not in f for f in failures),
                           media_parts=sum(part.startswith("ppt/media/") for part in names))
    count = ctx.get("required_slides")
    if count and int(count) != n:
        failures.append(f"slide count {n} != required {count}")
    npdf, has_pdf = pdf_pages(folder/"presentation.pdf")
    pages = ctx.get("pages") or []
    return {"failures":failures,"warnings":[] if has_pdf else ["no inspectable PDF export"],
            "slide_count":n, "template_inheritance":inheritance, "placeholder_fill_rate":rate,
            "slides_without_title_placeholder":untitled,
            "overflow_slides":[p["n"] for p in pages if p.get("overflow")],
            "batch_consistency":_batch(pages, untitled),
            "pptx_pdf_consistency":dict(pdf_present=has_pdf,pdf_pages=npdf,pptx_pages=n,
                                        pages_match=bool(has_pdf and npdf==n)),
            "fonts":ctx.get("fonts") or {}, "pass":not failures}


def main(argv=None):
    cli = argparse.ArgumentParser(description="slides-04 verifier: re-read an emitted deck and report conformance.")
    cli.add_argument("--out", default=".", help="directory holding presentation.pptx/.pdf/run_context.json")
    cli.add_argument("--ctx", help="builder context json (default <out>/run_context.json)")
    args = cli.parse_args(argv)
    context = {}
    for candidate in [args.ctx, Path(args.out)/"run_context.json"]:
        if candidate:
            try:
                context = json.loads(Path(candidate).read_text(encoding="utf-8"))
                break
            except Exception:
                continue
    print(json.dumps(check(args.out, context), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
