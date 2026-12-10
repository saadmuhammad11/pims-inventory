"""Write a Postman collection (v2.1) for the whole /api/v1 to stdout.

Built from the app's own OpenAPI document, so it always matches the code:
one folder per tag, one request per operation, example bodies from the
schemas, query parameters listed but switched off, path parameters as
collection variables (`{{item_id}}`, `{{ticket_id}}`, ...).

Auth: the collection sends `Authorization: Bearer {{accessToken}}`. Run
"auth > Sign in" first (it reads `{{username}}` / `{{password}}`); its test
script stores the access and refresh tokens in collection variables, and
"auth > Refresh" does the same when the access token runs out (15 minutes).

Tests: one collection-level script checks every response against the
OpenAPI document - no 500, the status code is a documented one, a 2xx JSON
body matches its response schema, an error body carries `detail`, a file
download has a documented Content-Type. `make api-test` runs the whole
collection with Newman against a throw-away copy of the API
(docker-compose.apitest.yml).

    make postman
    # or, against whichever stack is running:
    docker compose exec -T backend python - < backend/app/scripts/postman_collection.py \
        > docs/postman/PAMS.postman_collection.json

Needs no database: it only builds the app and reads its OpenAPI document.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")
COLLECTION_ID = "6f1e3d5c-0a5e-4d6b-9a1e-5a3e0c1b2d40"
ID_NAMESPACE = uuid.UUID(COLLECTION_ID)

# A path parameter whose name means something else elsewhere gets its own variable.
VARIABLE_FOR = {
    ("/api/v1/area-checks/checklist/", "item_id"): "checklist_item_id",
    ("/api/v1/area-checks/photos/", "photo_id"): "area_photo_id",
}
# Formats every JSON-schema validator knows; others are dropped from the
# embedded schemas (an unknown format stops Postman's validator outright).
KNOWN_FORMATS = {"date", "date-time", "email", "uuid", "uri", "ipv4", "ipv6"}
# The auth folder in the order a person uses it; anything else after these.
AUTH_ORDER = ["login", "refresh", "me"]
AUTH_LAST = ["change_password", "logout"]

# Sample files beside the collection (docs/postman/files/) for the upload requests.
# Postman resolves them from its working directory; pick the file again if it asks.
SAMPLE_FILES = {
    "/api/v1/photos": "files/sample-photo.jpg",
    "/api/v1/area-checks/photos": "files/sample-photo.jpg",
    "/api/v1/imports": "files/sample-import.xlsx",
}

# Creates the path/schema matching cannot see (no GET reads one such record).
CREATES = {
    "/api/v1/items/{item_id}/status-changes": "request_id",
    "/api/v1/items/{item_id}/transfers": "request_id",
    "/api/v1/items/{item_id}/problems": "ticket_id",
}

SAVE_TOKENS = [
    "if (pm.response.code === 200) {",
    "  const body = pm.response.json();",
    "  pm.collectionVariables.set('accessToken', body.access_token);",
    "  pm.collectionVariables.set('refreshToken', body.refresh_token);",
    "}",
]

CONTRACT_TESTS = """
const op = CONTRACT[pm.info.requestId];
if (op) {
  const code = String(pm.response.code);
  const type = (pm.response.headers.get('Content-Type') || '').split(';')[0].trim();
  pm.test('No crash (500)', () => pm.expect(pm.response.code).to.not.equal(500));
  pm.test('Status ' + code + ' is documented', () => pm.expect(op.codes).to.include(code));
  if (pm.response.code >= 400) {
    pm.test('Error body is JSON with detail', () => {
      pm.expect(type).to.eql('application/json');
      pm.expect(pm.response.json()).to.have.property('detail');
    });
  } else if (op.json[code]) {
    pm.test('Body matches the ' + code + ' response schema', () => {
      pm.expect(type).to.eql('application/json');
      pm.response.to.have.jsonSchema({allOf: [op.json[code]], components: COMPONENTS});
    });
  } else if (op.media[code]) {
    pm.test('Content-Type is ' + op.media[code].join(' or '), () => {
      pm.expect(op.media[code]).to.include(type);
    });
  }
}
"""


class Examples:
    """Example values built from JSON schemas (explicit examples first)."""

    def __init__(self, spec: dict[str, Any], variables: set[str] | None = None) -> None:
        self.schemas = spec.get("components", {}).get("schemas", {})
        self.variables = variables or set()

    def body(self, schema: dict[str, Any], explicit: Any = None) -> Any:
        """An example body; ids named like a collection variable use that variable."""
        value = explicit if explicit is not None else self.value(schema)
        return self.link(value)

    def link(self, value: Any) -> Any:
        if isinstance(value, list):
            return [self.link(v) for v in value]
        if not isinstance(value, dict):
            return value
        return {
            key: VARIABLE_MARK.format(key)
            if key in self.variables and type(item) is int
            else self.link(item)
            for key, item in value.items()
        }

    def resolve(self, schema: dict[str, Any]) -> dict[str, Any]:
        while "$ref" in schema:
            schema = self.schemas[schema["$ref"].rsplit("/", 1)[-1]]
        return schema

    def value(self, schema: dict[str, Any], depth: int = 0, name: str = "") -> Any:
        if name in NAMED_EXAMPLES:
            return NAMED_EXAMPLES[name]
        schema = self.resolve(schema)
        if "example" in schema:
            return schema["example"]
        if schema.get("examples"):
            return schema["examples"][0]
        if "default" in schema and schema["default"] is not None:
            return schema["default"]
        if "const" in schema:
            return schema["const"]
        if schema.get("enum"):
            return schema["enum"][0]
        for key in ("anyOf", "oneOf"):
            if key in schema:
                options = [s for s in schema[key] if self.resolve(s).get("type") != "null"]
                return self.value(options[0], depth, name) if options else None
        if "allOf" in schema:
            merged: dict[str, Any] = {}
            for part in schema["allOf"]:
                value = self.value(part, depth, name)
                if isinstance(value, dict):
                    merged.update(value)
            return merged
        kind = schema.get("type")
        if kind == "object" or "properties" in schema:
            if depth > 4:
                return {}
            return {
                prop_name: self.value(prop, depth + 1, prop_name)
                for prop_name, prop in schema.get("properties", {}).items()
                if not self.resolve(prop).get("readOnly")
            }
        if kind == "array":
            return [self.value(schema.get("items", {}), depth + 1, name)] if depth <= 4 else []
        if kind == "integer":
            return schema.get("minimum", 1)
        if kind == "number":
            return schema.get("minimum", 0)
        if kind == "boolean":
            return False
        if kind == "string":
            return string_example(schema, name)
        return None


FORMAT_EXAMPLES = {
    "date": "2026-01-31",
    "time": "07:00:00",
    "date-time": "2026-01-31T09:00:00+05:00",
    "email": "someone@example.org",
    "binary": "",
}
VARIABLE_MARK = "\u0000{{{{{}}}}}\u0000"
# Example values by field name where the first enum value or `false` would make a
# poor example (an example PATCH would switch the record off).
NAMED_EXAMPLES: dict[str, Any] = {"is_active": True, "role": "staff", "expert_category_ids": []}
# Tried in order against a string's pattern; the first that fits is used.
PATTERN_CANDIDATES = ["EXMP", "EX-01", "example", "example_key", "someone@example.org", "AbC1"]


def string_example(schema: dict[str, Any], name: str) -> str:
    """A string that passes the schema's own limits, so the example can be sent as it is."""
    if schema.get("format") in FORMAT_EXAMPLES:
        return FORMAT_EXAMPLES[schema["format"]]
    low, high = schema.get("minLength", 0), schema.get("maxLength", 200)
    if "pattern" in schema:
        for candidate in PATTERN_CANDIDATES:
            if low <= len(candidate) <= high and re.search(schema["pattern"], candidate):
                return candidate
        return ""
    text = f"Example {name.replace('_', ' ')}".strip() if name else "Example"
    return text.ljust(low, ".")[:high]


def for_validation(schema: Any) -> Any:
    """A schema without what a validator does not need or cannot read."""
    if isinstance(schema, list):
        return [for_validation(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("title", "description", "example", "examples", "default", "discriminator"):
            continue
        if key == "format" and value not in KNOWN_FORMATS:
            continue
        if key in ("properties", "$defs", "patternProperties") and isinstance(value, dict):
            out[key] = {name: for_validation(prop) for name, prop in value.items()}
        else:
            out[key] = for_validation(value)
    return out


def variable_name(path: str, name: str) -> str:
    for (prefix, param), variable in VARIABLE_FOR.items():
        if path.startswith(prefix) and name == param:
            return variable
    return name


def default_value(param: dict[str, Any], examples: Examples) -> str:
    value = param.get("example", examples.value(param.get("schema", {})))
    if value in (None, "", 0):
        value = 1 if examples.resolve(param.get("schema", {})).get("type") == "integer" else ""
    return str(value)


def request_url(
    path: str,
    params: list[dict[str, Any]],
    examples: Examples,
    variables: dict[str, dict[str, str]],
) -> dict[str, Any]:
    relative = path.removeprefix("/api/v1")
    postman_path = re.sub(r"\{(\w+)\}", r":\1", relative)
    url: dict[str, Any] = {
        "raw": "{{baseUrl}}" + postman_path,
        "host": ["{{baseUrl}}"],
        "path": [part for part in postman_path.split("/") if part],
    }
    path_variables = []
    for p in params:
        if p["in"] != "path":
            continue
        name = variable_name(path, p["name"])
        variables.setdefault(
            name,
            {
                "key": name,
                "value": default_value(p, examples),
                "description": f"Path parameter {p['name']} ({relative.split('/')[1]})",
            },
        )
        path_variables.append(
            {"key": p["name"], "value": "{{" + name + "}}", "description": p.get("description", "")}
        )
    if path_variables:
        url["variable"] = path_variables
    query = []
    for p in params:
        if p["in"] != "query":
            continue
        value = p.get("example", examples.value(p.get("schema", {})))
        if isinstance(value, list):
            value = value[0] if value else ""
        query.append(
            {
                "key": p["name"],
                "value": _text(value),
                "description": p.get("description", ""),
                "disabled": not p.get("required", False),
            }
        )
    if query:
        url["query"] = query
        enabled = "&".join(f"{q['key']}={q['value']}" for q in query if not q["disabled"])
        if enabled:
            url["raw"] += "?" + enabled
    return url


def request_body(
    path: str, operation: dict[str, Any], examples: Examples
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    content = operation.get("requestBody", {}).get("content", {})
    if not content:
        return None, []
    if path == "/api/v1/auth/login":
        body = {"username": "{{username}}", "password": "{{password}}"}
        return _raw_json(body), [_json_header()]
    if path in ("/api/v1/auth/refresh", "/api/v1/auth/logout"):
        return _raw_json({"refresh_token": "{{refreshToken}}"}), [_json_header()]
    if "application/json" in content:
        media = content["application/json"]
        value = examples.body(media.get("schema", {}), media.get("example"))
        return _raw_json(value), [_json_header()]
    if "multipart/form-data" in content:
        schema = examples.resolve(content["multipart/form-data"].get("schema", {}))
        fields = []
        for name, prop in schema.get("properties", {}).items():
            prop = examples.resolve(prop)
            if _is_file(prop) or _is_file(examples.resolve(prop.get("items", {}))):
                fields.append({"key": name, "type": "file", "src": SAMPLE_FILES.get(path, [])})
            else:
                fields.append(
                    {
                        "key": name,
                        "type": "text",
                        "value": _text(examples.value(prop)),
                        "disabled": name not in schema.get("required", []),
                    }
                )
        return {"mode": "formdata", "formdata": fields}, []
    media_type = next(iter(content))
    return {"mode": "file", "file": {"src": SAMPLE_FILES.get(path, "")}}, [
        {"key": "Content-Type", "value": media_type, "type": "text"}
    ]


def _is_file(schema: dict[str, Any]) -> bool:
    return schema.get("format") == "binary" or "contentMediaType" in schema


def contract(operation: dict[str, Any]) -> dict[str, Any]:
    """What the collection's test script expects of this operation's response."""
    codes, json_schemas, media = [], {}, {}
    for code, response in operation.get("responses", {}).items():
        codes.append(code)
        content = response.get("content", {})
        if not code.startswith("2") or not content:
            continue
        if "application/json" in content and content["application/json"].get("schema"):
            json_schemas[code] = for_validation(content["application/json"]["schema"])
        else:
            media[code] = sorted(content)
    return {"codes": codes, "json": json_schemas, "media": media}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _raw_json(value: Any) -> dict[str, Any]:
    return {
        "mode": "raw",
        # A linked id is written bare ({{item_id}}): Postman fills it in before sending.
        "raw": re.sub(
            r'"\\u0000(\{\{\w+\}\})\\u0000"', r"\1", json.dumps(value, indent=2, ensure_ascii=False)
        ),
        "options": {"raw": {"language": "json"}},
    }


def _json_header() -> dict[str, str]:
    return {"key": "Content-Type", "value": "application/json", "type": "text"}


def _auth_position(entry: dict[str, Any]) -> tuple[int, int]:
    name = entry["_operation"]
    if name in AUTH_ORDER:
        return (0, AUTH_ORDER.index(name))
    if name in AUTH_LAST:
        return (2, AUTH_LAST.index(name))
    return (1, 0)


def path_variables(spec: dict[str, Any]) -> set[str]:
    return {
        variable_name(path, p["name"])
        for path, item in spec["paths"].items()
        for operation in item.values()
        if isinstance(operation, dict)
        for p in operation.get("parameters", [])
        if p["in"] == "path"
    }


def _schema_ref(response: dict[str, Any]) -> str | None:
    schema = response.get("content", {}).get("application/json", {}).get("schema", {})
    schema = schema.get("items", schema) if schema.get("type") == "array" else schema
    return schema.get("$ref")


def created_variables(spec: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Where a created record's id goes: by path (`POST /x` -> `GET /x/{id}`), and,
    for records created under another resource, by the schema `GET /y/{id}` returns."""
    by_path: dict[str, str] = {}
    by_schema: dict[str, str] = {}
    for path in sorted(spec["paths"], key=len):
        match = re.search(r"^(.*)/\{(\w+)\}$", path)
        if not match:
            continue
        variable = variable_name(path, match.group(2))
        by_path.setdefault(match.group(1), variable)
        if path.count("{") == 1:
            item = spec["paths"][path]
            for method in ("get", "patch", "put"):
                ref = _schema_ref(item.get(method, {}).get("responses", {}).get("200", {}))
                if ref:
                    by_schema.setdefault(ref, variable)
    return by_path, by_schema


def created_variable(
    path: str,
    operation: dict[str, Any],
    by_path: dict[str, str],
    by_schema: dict[str, str],
) -> str | None:
    """The variable a POST's answer fills: what it created (201), or a record of
    another kind than its own path's (a status change answers its change request)."""
    if path in CREATES:
        return CREATES[path]
    responses = operation.get("responses", {})
    if "201" in responses:
        ref = _schema_ref(responses["201"]) or ""
        return by_path.get(path) or by_schema.get(ref)
    ref = _schema_ref(responses.get("200", {})) or ""
    variable = by_schema.get(ref)
    own = {variable_name(path, name) for name in re.findall(r"\{(\w+)\}", path)}
    return variable if variable and variable not in own else None


def save_created(variable: str) -> list[str]:
    """Keep the new record's id (and a ticket or repair opened with it) for later requests."""
    return [
        "if (pm.response.code === 200 || pm.response.code === 201) {",
        "  const body = pm.response.json();",
        "  const created = Array.isArray(body) ? body[0] : body;",
        "  if (created && created.id) {",
        f"    pm.collectionVariables.set('{variable}', String(created.id));",
        "    if (created.ticket_id) {",
        "      pm.collectionVariables.set('ticket_id', String(created.ticket_id));",
        "    }",
        "    if (created.repair && created.repair.id) {",
        "      pm.collectionVariables.set('repair_id', String(created.repair.id));",
        "    }",
        "  }",
        "}",
    ]


def build(spec: dict[str, Any]) -> dict[str, Any]:
    examples = Examples(spec, path_variables(spec))
    created_by_path, created_by_schema = created_variables(spec)
    tag_order = [t["name"] for t in spec.get("tags", [])]
    folders: dict[str, list[dict[str, Any]]] = {}
    variables: dict[str, dict[str, str]] = {}
    contracts: dict[str, dict[str, Any]] = {}
    for path, item in spec["paths"].items():
        shared = item.get("parameters", [])
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            operation_id = operation.get("operationId", f"{method} {path}")
            request_id = str(uuid.uuid5(ID_NAMESPACE, operation_id))
            params = shared + operation.get("parameters", [])
            body, headers = request_body(path, operation, examples)
            request: dict[str, Any] = {
                "method": method.upper(),
                "header": headers,
                "url": request_url(path, params, examples, variables),
                "description": "\n\n".join(
                    part for part in (f"`{operation_id}`", operation.get("description", "")) if part
                ),
            }
            if body is not None:
                request["body"] = body
            if not operation.get("security"):
                request["auth"] = {"type": "noauth"}
            entry: dict[str, Any] = {
                "id": request_id,
                "name": operation.get("summary") or f"{method.upper()} {path}",
                "request": request,
                "_operation": operation_id,
            }
            script = None
            if path in ("/api/v1/auth/login", "/api/v1/auth/refresh"):
                script = SAVE_TOKENS
            elif method == "post":
                variable = created_variable(path, operation, created_by_path, created_by_schema)
                if variable:
                    script = save_created(variable)
            if script:
                entry["event"] = [
                    {"listen": "test", "script": {"type": "text/javascript", "exec": script}}
                ]
            contracts[request_id] = contract(operation)
            tag = (operation.get("tags") or ["other"])[0]
            folders.setdefault(tag, []).append(entry)

    folders.get("auth", []).sort(key=_auth_position)
    for entries in folders.values():
        for entry in entries:
            del entry["_operation"]

    def order(tag: str) -> tuple[bool, bool, int, str]:
        position = tag_order.index(tag) if tag in tag_order else len(tag_order)
        return (tag != "auth", tag != "health", position, tag)

    components = for_validation(spec.get("components", {}).get("schemas", {}))
    test_script = (
        "// Generated: checks every response against the API's OpenAPI document.\n"
        f"const COMPONENTS = {{schemas: {json.dumps(components, separators=(',', ':'))}}};\n"
        f"const CONTRACT = {json.dumps(contracts, separators=(',', ':'))};\n" + CONTRACT_TESTS
    )
    info = spec.get("info", {})
    return {
        "info": {
            "_postman_id": COLLECTION_ID,
            "name": info.get("title", "PAMS API"),
            "description": (
                f"{info.get('description', '')}\n\n"
                "Generated from /api/v1/openapi.json by app/scripts/postman_collection.py "
                "(`make postman`) - do not edit by hand.\n\n"
                "1. Pick an environment (production: https://<host>:5000/api/v1, "
                "development: http://localhost:8000/api/v1) or edit `baseUrl`.\n"
                "2. Set `username` and `password`, then send **auth > Sign in**: it saves "
                "`accessToken` and `refreshToken`.\n"
                "3. Every other request uses the access token (15 minutes); send "
                "**auth > Refresh** for a new one.\n"
                "4. Path parameters are collection variables (`item_id`, `ticket_id`, ...): "
                "set one once and every request that takes it uses it.\n\n"
                "Every response is checked against the OpenAPI document (see the Tests "
                "tab of the collection): no 500, a documented status code, a body that "
                "matches the documented schema.\n\n"
                "Production uses the hospital's private certificate authority: add "
                "its CA certificate in Postman (Settings > Certificates) or switch off SSL "
                "certificate verification for this host."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{accessToken}}", "type": "string"}],
        },
        "event": [
            {
                "listen": "test",
                "script": {"type": "text/javascript", "exec": test_script.splitlines()},
            }
        ],
        "variable": [
            {"key": "baseUrl", "value": "https://localhost:5000/api/v1"},
            {"key": "username", "value": "admin"},
            {"key": "password", "value": ""},
            {"key": "accessToken", "value": ""},
            {"key": "refreshToken", "value": ""},
            *sorted(variables.values(), key=lambda v: v["key"]),
        ],
        "item": [{"name": tag, "item": folders[tag]} for tag in sorted(folders, key=order)],
    }


def main() -> None:
    from app.main import create_app

    json.dump(build(create_app().openapi()), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
