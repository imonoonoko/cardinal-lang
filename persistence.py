"""Version 1 world files and deterministic execution-segment replay."""
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, get_args, get_origin

if __package__:
    from . import cardinal
    from .cardinal import MockProvider, Patch, Proposal, VerifyError, World
else:
    import cardinal
    from cardinal import MockProvider, Patch, Proposal, VerifyError, World


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _type(value, expected):
    if type(value) is not expected:
        raise ValueError(f"expected {expected.__name__}, got {type(value).__name__}")
    return value


def _keys(value, expected):
    if _type(value, dict).keys() != set(expected):
        raise ValueError(f"expected keys {sorted(expected)}")


def _header(doc, kind, payload):
    _keys(doc, ("format", "version", payload))
    if doc["format"] != "cardinal-lang-" + kind or _type(doc["version"], int) != (2 if kind == "world" else 1):
        raise ValueError(f"unsupported {kind} format or version")
    return doc[payload]


def _read(text):
    return json.loads(_type(text, str), object_pairs_hook=_object)


# A field schema selects the wire representation even for empty containers.
_ATOMS = {"int": int, "bool": bool, "str": str, "null": type(None)}
_PAIR = tuple[str, str]
_ROW_MAP = dict[_PAIR, dict[str, Any]]
_SNAPSHOT = dict(numbered_instances=tuple[str, ...], oppositions=dict[str, tuple[str, ...]],
                 rule_definitions=dict[str, Any], rule_dependencies=dict[str, Any], tick_count="ordinal", gate="gate", inventory=Counter[_PAIR, int], proposals=dict[str, Proposal],
                 facts=dict[str, str], errors=list[VerifyError], log=list[dict[str, Any]],
                 fact_provenance=dict[str, dict[str, Any]], resource_provenance=_ROW_MAP,
                 sources=dict[str, "source"], recipes=dict[str, "recipe"], worth=dict[str, "positive"],
                 usage="usage", rng_state=dict[str, int], rng_log=list[dict[str, Any]])
_RECORDS = {
    VerifyError: dict(code=str, proposal=str, detail=str, line="atom", column="atom", end_line="atom",
                      end_column="atom", start="atom", end="atom", excerpt="atom"),
    Proposal: dict(expression=str, actor=str, line=int, status=str, evidence=tuple[str, ...],
                   reasons=list[str], value="proposal_value", origin=str, generated=bool, provider="optional",
                   material_mentions=tuple[str, ...], generation_failed=bool),
    Patch: dict(id=str, layer=str, actor=str, origin=str, body=tuple[str, ...], status=str,
                reasons=list[str], evidence=tuple[_PAIR, ...], evidence_ids=tuple[str, ...],
                definition_changes=tuple[dict[str, "optional"], ...]),
    World: dict(_SNAPSHOT, patches=dict[str, Patch], patch_log=list[dict[str, Any]],
                snapshots=dict[str, "snapshot"]),
}


def _dynamic(value, encode):
    # Escape literal dictionaries containing the reserved tag, including nested ones.
    schemas = {"tuple": tuple[Any, ...], "error": VerifyError, "counter": Counter[Any, Any],
               "dict": dict[str, Any]}
    if encode:
        tag = {tuple: "tuple", VerifyError: "error", Counter: "counter"}.get(type(value))
        if isinstance(value, dict) and "$type" in value and tag is None:
            tag = "dict"
        if tag:
            return {"$type": tag, "data": _convert(value, schemas[tag], True)}
    elif isinstance(value, dict) and "$type" in value:
        _keys(value, ("$type", "data"))
        tag = _type(value["$type"], str)
        if tag not in schemas:
            raise ValueError("unknown dynamic type")
        return _convert(value["data"], schemas[tag], False)
    if type(value) in _ATOMS.values():
        return value
    schema = list[Any] if isinstance(value, list) else dict[str, Any]
    return _convert(value, schema, encode)


def _rows(value, schema, encode):
    kind = get_origin(schema)
    key_schema, item_schema = get_args(schema)
    pair = key_schema == _PAIR
    if encode:
        rows = []
        for key, item in _type(value, kind).items():
            key = _convert(key, key_schema, True)
            rows.append([*(key if pair else [key]), _convert(item, item_schema, True)])
        return sorted(rows, key=_json)
    result = kind()
    for row in _type(value, list):
        if len(_type(row, list)) != (3 if pair else 2):
            raise ValueError("invalid map row")
        key = _convert(row[:2] if pair else row[0], key_schema, False)
        try:
            if key in result:
                raise ValueError("duplicate map key")
            result[key] = _convert(row[-1], item_schema, False)
        except TypeError as exc:
            raise ValueError("unhashable map key") from exc
    return result


def _nested_list_elem(rows):
    # listof can project a list-valued column. Rows have already passed the
    # regular codec; empty rows contribute no constraint on the column type.
    if any(row["type"] != "list" for row in rows):
        raise ValueError("expected list rows")
    kinds = {(row["elem"], row["value"][0]["type"]) for row in rows if row["value"]}
    if len(kinds) > 1:
        raise ValueError("inconsistent list row types")
    elem = next(iter(kinds))[0] if kinds else "never"
    return f"list[{elem}]"


def _convert(value, schema, encode):
    if schema == "ordinal":
        if _type(value, int) < 0:
            raise ValueError("negative tick count")
        return value
    if schema == "gate":
        return None if value is None else _convert(value, "positive", encode)
    if schema == "positive":
        if _type(value, int) < 1:
            raise ValueError("expected positive integer")
        return value
    if schema == "source":
        _keys(value, ("budget", "drawn"))
        budget = _convert(value["budget"], "positive", encode)
        if not 0 <= _type(value["drawn"], int) <= budget:
            raise ValueError("drawn quantity outside source budget")
        return value.copy()
    if schema == "recipe":
        _keys(value, ("consumes", "produces"))
        if not all(value.values()):
            raise ValueError("recipe sides must contain resources")
        return {side: _convert(items, dict[str, "positive"], encode) for side, items in value.items()}
    if schema == "usage":
        _keys(value, cardinal.DEFAULT_LIMITS)
        for count in value.values():
            if _type(count, int) < 0:
                raise ValueError("usage counters must be nonnegative")
        return value.copy()
    if schema is Any:
        return _dynamic(value, encode)
    if schema == "optional":
        return None if value is None else _type(value, str)
    if schema == "proposal_value":
        if encode and isinstance(value, cardinal.ADT):
            return {"type": "adt", "adt": value.name, "ctor": value.ctor,
                    "fields": [[k, _convert(value.get(k), schema, True)] for k, _ in value.fields]}
        if not encode and isinstance(value, dict) and value.get("type") == "adt":
            _keys(value, ("type", "adt", "ctor", "fields"))
            fields = {}
            for pair in _type(value["fields"], list):
                if len(_type(pair, list)) != 2:
                    raise ValueError("invalid ADT field pair")
                key, item = pair
                if _type(key, str) in fields:
                    raise ValueError("duplicate ADT field")
                field_value = _convert(item, schema, False)
                if field_value is None:
                    raise ValueError("invalid null field")
                fields[key] = cardinal._freeze(field_value)
            return cardinal.ADT(_type(value["adt"], str), _type(value["ctor"], str), tuple(fields.items()))
        if encode and type(value) is list and value and isinstance(value[0], cardinal.ADT):
            if not all(isinstance(v, cardinal.ADT) and v.name == value[0].name for v in value):
                raise ValueError("invalid list elements")
            return {"type": "list", "elem": value[0].name,
                    "value": [_convert(v, schema, True) for v in value]}
        if encode and type(value) is list:
            if value and type(value[0]) is list:
                rows = [_convert(row, schema, True) for row in value]
                return {"type": "list", "elem": _nested_list_elem(rows), "value": rows}
            elem = type(value[0]).__name__ if value else "never"
            if value and (elem not in ("int", "str", "bool") or
                          any(type(item) is not _ATOMS[elem] for item in value)):
                raise ValueError("invalid list elements")
            return {"type": "list", "elem": elem,
                    "value": [_convert(item, "atom", True) for item in value]}
        if not encode and isinstance(value, dict) and value.get("type") == "list":
            _keys(value, ("type", "elem", "value"))
            items = _type(value["value"], list)
            elem = value["elem"]
            if items and isinstance(items[0], dict) and items[0].get("type") == "list":
                decoded = [_convert(row, schema, False) for row in items]
                if elem != _nested_list_elem(items):
                    raise ValueError("inconsistent outer list element type")
                return decoded
            if items and isinstance(items[0], dict) and items[0].get("type") == "adt":
                decoded = [_convert(v, schema, False) for v in items]
                if not all(isinstance(v, cardinal.ADT) and v.name == elem for v in decoded):
                    raise ValueError("inconsistent list element type")
                return decoded
            if elem not in (("int", "str", "bool") if items else ("never",)):
                raise ValueError("invalid list element type")
            for item in items:
                _keys(item, ("type", "value"))
                if item["type"] != elem:
                    raise ValueError("inconsistent list element tag")
            return [_type(item["value"], _ATOMS[elem]) for item in items]
        schema = "atom"
    if schema == "atom":
        if encode:
            for tag, kind in _ATOMS.items():
                if type(value) is kind:
                    return {"type": tag, "value": value}
        else:
            _keys(value, ("type", "value"))
            kind = _ATOMS.get(_type(value["type"], str))
            if kind:
                return _type(value["value"], kind)
        raise ValueError("unknown proposal value type")
    if schema in _RECORDS or schema == "snapshot":
        fields = _SNAPSHOT if schema == "snapshot" else _RECORDS[schema]
        if encode and schema != "snapshot":
            value = vars(_type(value, schema))
        if encode and schema in (World, "snapshot"):
            # Draw counts are derived from rng_log and omitted from format 1.
            value = {k: v for k, v in value.items() if k != "rng_draw_counts"}
        if not encode and schema is Proposal and isinstance(value, dict):
            if value.keys() == fields.keys() - {"material_mentions", "generation_failed"}:
                reasons = _type(value["reasons"], list)
                failed = value["generated"] and any(_type(r, str).startswith("generation-failed:") for r in reasons)
                value = dict(value, material_mentions=[], generation_failed=failed)
        if not encode and schema is Patch and isinstance(value, dict):
            value = {"definition_changes": [], **value}
        _keys(value, fields)
        data = {k: _convert(value[k], field, encode) for k, field in fields.items()}
        if not encode and schema in (World, "snapshot"):
            for key, quantity in data["inventory"].items():
                record = data["resource_provenance"].get(key)
                if record is None:
                    if not quantity:
                        continue
                    record = data["resource_provenance"][key] = {"source": "unknown"}
                if "lots" not in record:
                    record["lots"] = ([dict(source="legacy", quantity=quantity, last_record=record.copy())]
                                      if quantity else [])
                lots = _type(record["lots"], list)
                total = 0
                for lot in lots:
                    _type(_type(lot, dict).get("source"), str)
                    total += _convert(lot.get("quantity"), "positive", False)
                if total != quantity:
                    raise ValueError("resource lot quantity differs from inventory")
        if not encode and schema == "snapshot":
            data["rng_draw_counts"] = cardinal._rng_draw_counts(data["rng_log"])
        return schema(**data) if not encode and schema != "snapshot" else data
    kind, args = get_origin(schema), get_args(schema)
    if kind is Counter or schema == _ROW_MAP:
        return _rows(value, schema, encode)
    if kind is dict:
        return {_type(k, str): _convert(item, args[1], encode)
                for k, item in _type(value, dict).items()}
    if kind in (list, tuple):
        _type(value, kind if encode else list)
        if kind is tuple and args[-1] is not Ellipsis and len(value) != len(args):
            raise ValueError("invalid tuple length")
        items = [_convert(item, args[0], encode) for item in value]
        return tuple(items) if kind is tuple and not encode else items
    return _type(value, schema)


def serialize_world(world):
    return _json({"format": "cardinal-lang-world", "version": 2,
                  "world": _convert(world, World, True)})


def deserialize_world(text):
    return _convert(_header(_read(text), "world", "world"), World, False)


def world_hash(world):
    return hashlib.sha256(serialize_world(world).encode("utf-8")).hexdigest()


def save_world(world, path):
    Path(path).write_bytes(serialize_world(world).encode("utf-8"))


def load_world(path):
    return deserialize_world(Path(path).read_bytes().decode("utf-8"))


def _ids(values):
    if isinstance(values, (str, bytes, dict)):
        raise ValueError("expected a collection of IDs")
    return sorted({_type(item, str) for item in values})


def _binding_json(binding):
    """Normalize a registry binding to its replay-log JSON form.

    None stays None (unbound); a dict keeps a sorted ``about`` list and an
    optional expression, claim and registrar fields. Plain registrations keep the v1 string forms,
    so old replay logs remain valid (BRIEF_S1.md section 1.6)."""
    if binding is None:
        return None
    _type(binding, dict)
    about = binding.get("about", ())
    if about is None:
        about = ()
    if isinstance(about, str):
        about = (about,)
    result = {"about": sorted(_type(item, str) for item in about)}
    if "direction" in binding:
        result["direction"] = binding["direction"]
    if "registrar" in binding:
        result["registrar"] = _type(binding["registrar"], str)
    if "claim" in binding:
        cardinal._validate_claim(binding["claim"])
        result["claim"] = deepcopy(binding["claim"])
    if binding.get("expression") is not None:
        result["expression"] = _type(binding["expression"], str)
    return result


def _registry_json(values):
    if isinstance(values, dict):
        return {key: _binding_json(values[key]) for key in sorted(values)}
    return _ids(values)


def _backing_json(backing):
    result = {}
    for key in sorted(backing):
        value = backing[key]
        if isinstance(value, dict):
            entry = {"source": _type(value.get("source", key), str)}
            entry.update(_binding_json(value) or {"about": []})
            result[key] = entry
        else:
            result[key] = _type(value, str)
    return result


def _segment(source, *, witnesses=(), events=(), backing=None, numbered_instances=(), provider=None,
             limits=None, grants=None):
    if provider is not None:
        _type(provider, MockProvider)
    segment = dict(source=_type(source, str), witnesses=_registry_json(witnesses), events=_registry_json(events),
                   backing=_backing_json({} if backing is None else backing),
                   numbered_instances=_ids(numbered_instances))
    # Absence retains the historical None default; old logs cannot attest to
    # non-default grants. An explicit empty collection must survive as [].
    if grants is not None:
        segment["grants"] = _ids(grants)
    if limits is not None:
        segment["limits"] = _convert(limits, dict[str, int], True)
        for key, value in limits.items():
            cardinal._validate_limit(key, value)
    return segment


def _segments(log):
    segments = _type(_header(log, "replay", "segments"), list)
    if not segments:
        raise ValueError("missing initial segment")
    normalized = []
    for segment in segments:
        fields = {"source", "witnesses", "events", "backing", "numbered_instances"}
        if "limits" in _type(segment, dict):
            fields.add("limits")
            _type(segment["limits"], dict)
        if "grants" in segment:
            fields.add("grants")
            for name in _type(segment["grants"], list):
                if _type(name, str) not in cardinal._CAPABILITIES:
                    raise ValueError(f"unknown-capability: {name}")
        _keys(segment, fields)
        for key in ("witnesses", "events"):
            if not isinstance(segment[key], (list, dict)):
                raise ValueError(f"invalid registry: {key}")
        _type(segment["numbered_instances"], list)
        _type(segment["backing"], dict)
        normalized.append(_segment(**segment))
    return normalized


def run_with_replay(source, *, modules=None, grants=None, parallel=False, workers=None, **run_inputs):
    segment = _segment(source, grants=grants, **run_inputs)
    world = cardinal.run(**segment, modules=modules, provider=MockProvider(), parallel=parallel, workers=workers)
    return world, {"format": "cardinal-lang-replay", "version": 1, "segments": [segment]}


def resume_with_replay(world, replay_log, source, *, modules=None, grants=None, parallel=False, workers=None, **inputs):
    _segments(replay_log)
    inputs.setdefault("numbered_instances", world.numbered_instances)
    segment = _segment(source, grants=grants, **inputs)
    # A fragment may fail after executing earlier statements. Commit the world
    # and its segment together so a failed continuation remains replayable.
    candidate = deepcopy(world)
    cardinal.resume(candidate, **segment, modules=modules, provider=MockProvider(), parallel=parallel, workers=workers)
    vars(world).update(vars(candidate))
    replay_log["segments"].append(segment)
    return world


def replay_world(replay_log, *, modules=None, parallel=False, workers=None):
    first, *rest = _segments(replay_log)
    world = cardinal.run(**first, modules=modules, provider=MockProvider(), parallel=parallel, workers=workers)
    for segment in rest:
        cardinal.resume(world, **segment, modules=modules, provider=MockProvider(), parallel=parallel, workers=workers)
    return world


def serialize_replay_log(replay_log):
    return _json(dict(replay_log, segments=_segments(replay_log)))


def deserialize_replay_log(text):
    log = _read(text)
    log["segments"] = _segments(log)
    return log
