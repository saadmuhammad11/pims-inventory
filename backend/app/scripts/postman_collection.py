"""Write a Postman collection (v2.1) for the whole /api/v1 to stdout.

Built from the app's own OpenAPI document, so it always matches the code:
one folder per tag, one request per operation, example bodies from the
schemas, query parameters listed but switched off, path parameters as
Postman variables.

Auth: the collection sends `Authorization: Bearer {{accessToken}}`. Run
"Auth > Log in" first (it reads `{{username}}` / `{{password}}`); its test
script stores the access and refresh tokens in collection variables, and
"Auth > Refresh" does the same when the access token runs out (15 minutes).

    make postman
    # or, against whichever stack is running:
    docker compose exec -T backend python -m app.scripts.postman_collection \
        > docs/postman/PAMS.postman_collection.json

Needs no database: it only builds the app and reads its OpenAPI document.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")
COLLECTION_ID = "6f1e3d5c-pams-api-v1-collection"

SAVE_TOKENS = [
    "if (pm.response.code === 200) {",
    "  const body = pm.response.json();",
    "  pm.collectionVariables.set('accessToken', body.access_token);",
    "  pm.collectionVariables.set('refreshToken', body.refresh_token);",
    "}",
]


class Examples:
    """Example values built from JSON schemas (explicit examples first)."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.schemas = spec.get("components", {}).get("schemas", {})

    def resolve(self, schema: dict[str, Any]) -> dict[str, Any]:
        while "$ref" in schema:
            schema = self.schemas[schema["$ref"].rsplit("/", 1)[-1]]
        return schema

    def value(self, schema: dict[str, Any], depth: int = 0) -> Any:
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
                return self.value(options[0], depth) if options else None
        if "allOf" in schema:
            merged: dict[str, Any] = {}
            for part in schema["allOf"]:
                value = self.value(part, depth)
                if isinstance(value, dict):
                    merged.update(value)
            return merged
        kind = schema.get("type")
        if kind == "object" or "properties" in schema:
            if depth > 4:
                return {}
            return {
                name: self.value(prop, depth + 1)
                for name, prop in schema.get("properties", {}).items()
                if not self.resolve(prop).get("readOnly")
            }
        if kind == "array":
            return [self.value(schema.get("items", {}), depth + 1)] if depth <= 4 else []
        if kind == "integer":
            return schema.get("minimum", 1)
        if kind == "number":
            return schema.get("minimum", 0)
        if kind == "boolean":
            return False
        if kind == "string":
            return {
                "date": "2026-01-31",
                "date-time": "2026-01-31T09:00:00+05:00",
                "email": "someone@example.org",
                "binary": "",
            }.get(schema.get("format", ""), "")
        return None


def path_value(param: dict[str, Any], examples: Examples) -> str:
    value = param.get("example", examples.value(param.get("schema", {})))
    if value in (None, "", 0):
        value = 1 if examples.resolve(param.get("schema", {})).get("type") == "integer" else ""
    return str(value)


def request_url(path: str, params: list[dict[str, Any]], examples: Examples) -> dict[str, Any]:
    relative = path.removeprefix("/api/v1")
    postman_path = re.sub(r"\{(\w+)\}", r":\1", relative)
    url: dict[str, Any] = {
        "raw": "{{baseUrl}}" + postman_path,
        "host": ["{{baseUrl}}"],
        "path": [part for part in postman_path.split("/") if part],
    }
    variables = [
        {
            "key": p["name"],
            "value": path_value(p, examples),
            "description": p.get("description", ""),
        }
        for p in params
        if p["in"] == "path"
    ]
    if variables:
        url["variable"] = variables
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
        schema = content["application/json"].get("schema", {})
        media = content["application/json"]
        value = media.get("example", examples.value(schema))
        return _raw_json(value), [_json_header()]
    if "multipart/form-data" in content:
        schema = examples.resolve(content["multipart/form-data"].get("schema", {}))
        fields = []
        for name, prop in schema.get("properties", {}).items():
            prop = examples.resolve(prop)
            is_file = prop.get("format") == "binary" or prop.get("contentMediaType")
            if is_file:
                fields.append({"key": name, "type": "file", "src": []})
            else:
                value = examples.value(prop)
                fields.append(
                    {
                        "key": name,
                        "type": "text",
                        "value": "" if value is None else str(value),
                        "disabled": name not in schema.get("required", []),
                    }
                )
        return {"mode": "formdata", "formdata": fields}, []
    media_type = next(iter(content))
    return {"mode": "file", "file": {"src": ""}}, [
        {"key": "Content-Type", "value": media_type, "type": "text"}
    ]


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _raw_json(value: Any) -> dict[str, Any]:
    return {
        "mode": "raw",
        "raw": json.dumps(value, indent=2, ensure_ascii=False),
        "options": {"raw": {"language": "json"}},
    }


def _json_header() -> dict[str, str]:
    return {"key": "Content-Type", "value": "application/json", "type": "text"}


def build(spec: dict[str, Any]) -> dict[str, Any]:
    examples = Examples(spec)
    tag_order = [t["name"] for t in spec.get("tags", [])]
    folders: dict[str, list[dict[str, Any]]] = {}
    for path, item in spec["paths"].items():
        shared = item.get("parameters", [])
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            params = shared + operation.get("parameters", [])
            body, headers = request_body(path, operation, examples)
            request: dict[str, Any] = {
                "method": method.upper(),
                "header": headers,
                "url": request_url(path, params, examples),
                "description": "\n\n".join(
                    part
                    for part in (
                        f"`{operation.get('operationId', '')}`",
                        operation.get("description", ""),
                    )
                    if part.strip("`")
                ),
            }
            if body is not None:
                request["body"] = body
            if not operation.get("security"):
                request["auth"] = {"type": "noauth"}
            entry: dict[str, Any] = {
                "name": operation.get("summary") or f"{method.upper()} {path}",
                "request": request,
            }
            if path in ("/api/v1/auth/login", "/api/v1/auth/refresh"):
                entry["event"] = [
                    {"listen": "test", "script": {"type": "text/javascript", "exec": SAVE_TOKENS}}
                ]
            tag = (operation.get("tags") or ["other"])[0]
            folders.setdefault(tag, []).append(entry)

    def order(tag: str) -> tuple[int, str]:
        return (tag_order.index(tag) if tag in tag_order else len(tag_order), tag)

    ordered = sorted(folders, key=lambda t: (t != "auth", t != "health", order(t)))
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
                "2. Set `username` and `password`, then send **auth > Log in**: it saves "
                "`accessToken` and `refreshToken`.\n"
                "3. Every other request uses the access token (15 minutes); send "
                "**auth > Refresh** for a new one.\n\n"
                "Production uses the hospital's private certificate authority: add "
                "certs/public CA in Postman (Settings > Certificates) or switch off SSL "
                "certificate verification for this host."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{accessToken}}", "type": "string"}],
        },
        "variable": [
            {"key": "baseUrl", "value": "https://localhost:5000/api/v1"},
            {"key": "username", "value": "admin"},
            {"key": "password", "value": ""},
            {"key": "accessToken", "value": ""},
            {"key": "refreshToken", "value": ""},
        ],
        "item": [{"name": tag, "item": folders[tag]} for tag in ordered],
    }


def main() -> None:
    from app.main import create_app

    json.dump(build(create_app().openapi()), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
