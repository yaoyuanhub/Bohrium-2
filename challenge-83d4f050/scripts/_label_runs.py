"""Edit short SVG labels in place without flattening nested text runs."""
from difflib import SequenceMatcher


def _tag(node):
    return node.tag.split("}")[-1] if isinstance(node.tag, str) else ""


def _slots(node, depth=0):
    if depth > 32:
        raise ValueError("Deep text tree. Select a specific tspan.")
    if node.text:
        yield node, "text", node.text
    for child in node:
        if _tag(child) in ("tspan", "a", "textPath"):
            yield from _slots(child, depth + 1)
        elif _tag(child):
            raise ValueError("Non-label child. Select a specific tspan.")
        if child.tail:
            yield child, "tail", child.tail


def revise(element, label):
    """Commit only after validating every edit. Leave element.tail with its parent."""
    slots = list(_slots(element))
    if not slots:
        return False
    old = "".join(item[2] for item in slots)
    if label == old:
        return True
    if max(len(old), len(label)) > 2048:
        raise ValueError("Select a shorter tspan for a long mixed label.")
    # A single changed run is preferable to an ambiguous character alignment.
    # Test both surrounding contexts, never replace by global substring.
    start = 0
    spans, candidates = [], []
    for i, (_, _, text) in enumerate(slots):
        end = start + len(text)
        spans.append((start, end))
        right = len(label) - (len(old) - end)
        if right >= start and label.startswith(old[:start]) and label.endswith(old[end:]):
            candidates.append((i, label[start:right]))
        start = end
    values = [text for _, _, text in slots]
    if len(candidates) == 1:
        i, values_at_i = candidates[0]
        values[i] = values_at_i
    else:
        # Insertions at a style seam are ambiguous. Only extend the adjacent
        # lexical token if the other neighbour is whitespace or punctuation.
        changes = SequenceMatcher(None, old, label, autojunk=False).get_opcodes()
        for kind, a, b, x, y in reversed(changes):
            if kind == "equal":
                continue
            owners = [i for i, (lo, hi) in enumerate(spans) if lo <= a <= b <= hi]
            if len(owners) == 2 and kind == "insert":
                left, right = old[a-1].isalnum(), old[a].isalnum()
                if left != right and label[x:y].isalnum():
                    owners = [owners[0 if left else 1]]
            if len(owners) != 1:
                raise ValueError("Ambiguous style boundary. Edit specific tspans separately.")
            i = owners[0]
            lo = spans[i][0]
            values[i] = values[i][:a-lo] + label[x:y] + values[i][b-lo:]
    if "".join(values) != label:
        raise ValueError("Mixed label cannot be preserved. Edit individual spans.")
    for (node, attr, before), after in zip(slots, values):
        if before != after:
            setattr(node, attr, after)
    return True
