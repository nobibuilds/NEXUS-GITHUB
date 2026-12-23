"""Validate provider calls against the declaration used to advertise each tool."""
import json


def normalize(name, args):
    if isinstance(args,str) and len(args)<=65536:
        try:
            def unique(pairs):
                if len(dict(pairs))!=len(pairs):
                    raise ValueError("Duplicate argument")
                return dict(pairs)
            args=json.loads(args,object_pairs_hook=unique)
        except (ValueError, RecursionError):
            return args
    if not isinstance(args,dict):
        return args
    args=dict(args)
    if name=="desktop_context":
        action=args.get("action")
        if isinstance(action,str):
            action=action.lower().strip().replace(" ","_")
            args["action"]={"read_screen":"read","get_active_window":"active","highlight_element":"highlight",
                            "locate":"highlight","extract_table":"table","scan_text":"ocr"}.get(action,action)
        if args.get("action")=="highlight":
            for key in ("target","element","element_name","button","text"):
                if key in args and "label" not in args:
                    args["label"]=args.pop(key)
            if type(args.get("label")) is int:
                args["label"]=str(args["label"])
    return args


def check(name,schema,args):
    problem=invalid({"additionalProperties":False,**schema},args)
    if not problem and name=="desktop_context" and args.get("action") in ("invoke","focus","set_value","highlight","calculate","digit"):
        if not args.get("label","").strip():
            return "arguments.label is required"
        if args["action"]=="set_value" and "value" not in args:
            return "arguments.value is required"
    return problem


def invalid(schema, value, path="arguments"):
    kind = str(schema.get("type", "")).lower()
    types = {"string": str, "boolean": bool, "integer": int, "number": (int, float),
             "array": list, "object": dict}
    if isinstance(value,float):
        import math
        if not math.isfinite(value):
            return f"{path} must be finite"
    if kind in types and (not isinstance(value, types[kind]) or
                          kind in ("number", "integer") and isinstance(value, bool)):
        return f"{path} must be {kind}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path} is outside the allowed choices"
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for field in schema.get("required", []):
            if field not in value or isinstance(value[field],str) and not value[field].strip():
                return f"{path}.{field} is required"
        for key, item in value.items():
            if key not in props and schema.get("additionalProperties") is False:
                return f"{path}.{key} is unexpected"
            if key in props:
                problem = invalid(props[key], item, f"{path}.{key}")
                if problem:
                    return problem
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            problem = invalid(schema["items"], item, f"{path}[{i}]")
            if problem:
                return problem
    return ""


def validate_call(catalog, name, args):
    declaration = next((entry for entry in catalog if entry["name"] == name), None)
    if declaration is None:
        return "unknown tool"
    return check(name, declaration.get("parameters") or {"type": "object"}, args)
