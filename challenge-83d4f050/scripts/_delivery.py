"""Project a canonical export into common case contracts, without guessing scientific values."""
from hashlib import sha256
import json
from pathlib import Path
import re

_META = {"properties", "required_fields", "required_keys", "required", "fields",
         "root_keys", "keys", "status_enum", "allowed_statuses", "statuses",
         "additionalProperties", "type", "title", "description", "$schema"}
_TYPES = {"str": "string", "path": "string", "file": "string", "dict": "object",
          "list": "array", "bool": "boolean", "float": "number", "int": "integer"}


def descriptor(value):
    if isinstance(value, str):
        match = re.fullmatch(r"(string|str|file|path|array|list|object|dict|boolean|bool|number|float|integer|int)(?:\s+path)?", value.strip().lower())
        if match:
            word = match[1]
            return {"type": _TYPES.get(word, word)}
    if isinstance(value, dict):
        if not set(value).intersection(_META | {"items","enum","pattern","format","const","oneOf","anyOf"}):
            return {"properties": value, "type": "object"}
        return value
    return {}


def properties(raw):
    if not isinstance(raw, dict):
        return {}
    if isinstance(raw.get("properties"), dict):
        return raw["properties"]
    if isinstance(raw.get("fields"), dict):
        return raw["fields"]
    return {k:v for k,v in raw.items() if k not in _META}


def keys(raw, original):
    props = properties(raw)
    direct = isinstance(raw, dict) and not any(isinstance(raw.get(k), list)
                for k in ("required_fields","required_keys","required","fields","root_keys","keys"))
    selected = list(props) if direct and props else list(original)
    # Some contracts require a subset while declaring the remaining delivery fields.
    selected.extend(k for k in props if k in ("sources","uncertainty","exceptions","change_records",
                 "editable_source","export_artifact","content_map","artifacts","compliance_checks","edit_record"))
    return list(dict.fromkeys(["case_id","status",*selected]))


def digest(path):
    h = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(directory, source, exports):
    result = {}
    if isinstance(source, dict):
        for path in [source.get("path"), source.get("drawio_path")]:
            if path:
                result[path] = digest(directory / Path(path).name)
    for key in ("png","pdf"):
        entry = (exports or {}).get(key)
        if isinstance(entry, dict) and entry.get("path"):
            result[entry["path"]] = digest(directory / Path(entry["path"]).name)
    return result


def same_snapshot(folder, evidence):
    try:
        return bool(evidence) and all(digest(folder / Path(p).name) == h for p,h in evidence.items())
    except (OSError, ValueError):
        return False


def _kind(value):
    if isinstance(value, str): return "string"
    if isinstance(value, bool): return "boolean"
    if isinstance(value, int): return "integer"
    if isinstance(value, float): return "number"
    if isinstance(value, dict): return "object"
    if isinstance(value, list): return "array"
    if value is None: return "null"
    return "unknown"


def _shape(value, spec, field, issues, depth=0):
    if depth > 12:
        issues.append(field)
        return None
    s = descriptor(spec)
    typ = s.get("type")
    expected = typ if isinstance(typ,list) else [typ] if isinstance(typ,str) else []
    if "string" in expected and "object" not in expected and isinstance(value, dict) and isinstance(value.get("path"), str):
        value = value["path"]
    if "array" in expected and "object" not in expected and isinstance(value,dict) and value.get("path"):
        value = [value]
    if isinstance(value,dict):
        children = s.get("properties")
        if isinstance(children,dict):
            required = s.get("required") if isinstance(s.get("required"), list) else []
            shaped = {} if s.get("additionalProperties") is False else dict(value)
            for key in children:
                if key in value or key in required:
                    shaped[key] = _shape(value.get(key), children[key], field+"."+key, issues, depth+1)
            for key in required:
                if key not in value:
                    issues.append(field+"."+str(key))
            value = shaped
    elif isinstance(value,list):
        if isinstance(s.get("items"),(str,dict)):
            value = [_shape(x,s["items"],f"{field}[{i}]",issues,depth+1) for i,x in enumerate(value)]
        if isinstance(s.get("minItems"),int) and len(value)<s["minItems"]:
            issues.append(field)
    if expected and _kind(value) not in expected and not ("number" in expected and _kind(value)=="integer"):
        issues.append(field)
    if isinstance(s.get("enum"), list) and value not in s["enum"]:
        issues.append(field)
    if isinstance(value,str) and isinstance(s.get("minLength"),int) and len(value)<s["minLength"]:
        issues.append(field)
    return value


def project(base, raw, names, unavailable, partial):
    props, issues = properties(raw), []
    if not base.get("case_id") or base.get("case_id") == "UNKNOWN_CASE":
        issues.append("case_id")
    if isinstance(raw,dict) and raw.get("additionalProperties") is False:
        for key in ("case_id","status"):
            if key not in props:
                issues.append(key+" excluded by closed contract")
    source = base.get("editable_source")
    exports = base.get("export_artifact")
    files = []
    if isinstance(source,dict) and source.get("path"):
        files.append(source)
        files.extend(source.get("additional_editable_sources",[]))
    for fmt in ("png","pdf"):
        data = exports.get(fmt) if isinstance(exports,dict) else None
        if isinstance(data,dict) and data.get("path"):
            files.append(dict(data,format=fmt.upper()))
    if "artifacts" in names:
        s = descriptor(props.get("artifacts"))
        item = descriptor(s.get("items"))
        if s.get("type") == "object" or "properties" in s:
            base["artifacts"] = {str(f.get("format","")).lower():f for f in files}
        elif item.get("type")=="object" or "properties" in item:
            base["artifacts"] = files
        else:
            base["artifacts"] = [f["path"] for f in files]
    result = {}
    for key in names:
        val = base.get(key)
        if not unavailable and val is None and key not in ("organizer_supplied_scope",):
            nullable = descriptor(props.get(key)).get("type")
            if not (nullable == "null" or isinstance(nullable,list) and "null" in nullable):
                issues.append(key)
        result[key] = _shape(val,props.get(key),key,issues)
    if issues or unavailable:
        details = list(dict.fromkeys(issues))
        reason = ("Unresolved delivery fields: "+", ".join(details[:12])) if details else ""
        if not unavailable and details:
            result["status"] = partial
        if reason:
            print("[CONTRACT] "+reason+"; resolve from source using --extra-json when supported.")
            if isinstance(result.get("exceptions"), list):
                result["exceptions"] = result["exceptions"]+[dict(code="OUTPUT_CONTRACT",severity="warning",detail=reason)]
        if isinstance(result.get("uncertainty"),list) and not result["uncertainty"]:
            notes = [reason] if reason else []
            if unavailable:
                notes.extend(str(e.get("detail",""))[:220] for e in base.get("exceptions",[]) if isinstance(e,dict))
            result["uncertainty"] = [s for s in notes if s][:4]
    return result


def cache(folder, work, canonical, projected, contract):
    try:
        evidence = snapshot(folder,canonical["editable_source"],canonical["export_artifact"])
        evidence["edit_record.json"] = digest(folder/"edit_record.json")
        data = dict(canonical=canonical, projected=projected, contract=contract, evidence=evidence)
        (work/".delivery.json").write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        pass


def recover(folder, work, prior, contract):
    try:
        entry = json.loads((work/".delivery.json").read_text(encoding="utf-8"))
        if (prior is not None and entry["projected"]==prior and entry["contract"]==contract
                and same_snapshot(folder,entry["evidence"])):
            return entry["canonical"]
    except (OSError,KeyError,ValueError,TypeError):
        pass
    return None
