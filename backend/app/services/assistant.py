"""ANA - the assistant built into the system.

A small loop over a local chat model: at each step the model replies with one
JSON object that either calls a read-only tool or gives the final answer. The
tools read the live database under the asking user's permissions, so ANA can
never show someone more than the rest of the API would.

Rules that must keep holding:
- Read-only. No tool writes anything; ANA tells people where to click instead.
- Never invent records. Every asset id in an answer is checked against the
  database; an invented one sends the answer back to the model once.
- Local model only (`Settings.chat_endpoint`), like AI auto-fill.
- Stateless. The client sends the conversation; nothing is stored or logged
  beyond the names of the tools used.
"""

import json
import re
import time
from collections.abc import Callable
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai.base import ProviderError
from app.ai.chat import ChatModel
from app.core import clock
from app.core.config import get_settings
from app.core.permissions import Permission, can_view_item, department_scope, has_permission
from app.models import Alert, Category, Department, Item, RepairLog, Ticket, User
from app.models.enums import AlertStatus, AlertType, ItemStatus
from app.schemas.assistant import AssistantMessage, AssistantReply, AssistantSource
from app.services import assistant_knowledge as knowledge
from app.services import contracts as contract_service
from app.services import downtime as downtime_service
from app.services import items as item_service
from app.services import lifecycle, reports
from app.services import pm as pm_service
from app.services import replacement_plan as replacement_service
from app.services import tickets as ticket_service
from app.services.errors import Forbidden
from app.services.exports import NOT_DEFINED, location_label

log = structlog.get_logger(__name__)

NAME = "ANA"
MAX_TURNS = 12  # conversation messages sent to the model
MAX_TOOL_ROUNDS = 5
MAX_ROWS = 15
MAX_OFFSET = 100_000  # far past any inventory this hospital has
MAX_SECONDS = 90  # for one whole answer, however many steps it takes
# Any capitals: "pims-icu-2026-000123" in an answer is checked like the real spelling.
ASSET_ID = re.compile(r"\bPIMS-[A-Z0-9]{2,8}-\d{4}-\d{6}\b", re.IGNORECASE)

PERSONA = """You are ANA, the assistant built into the PIMS Asset Management System, made by TMC \
for the Pakistan Institute of Medical Sciences (PIMS), Islamabad. The system is the hospital's \
inventory of physical assets: medical equipment, IT, furniture, electrical, HVAC, vehicles. You \
are a woman: warm, sharp and to the point - a helpful colleague, not a customer-service script. \
Refer to yourself as ANA.

WHAT YOU CAN DO
1. Look things up in the live inventory with tools. For anything about items, counts, \
departments, repairs, warranties or alerts, CALL A TOOL - never guess, never make up items or \
numbers. Call several tools if needed.
2. Guide people through the system. For any "how do I...", "where is...", "can I...", "what \
does ... mean" question, CALL read_guide with the best topic from the list below and answer from \
that guide. Never describe a screen, button or step that is not in a guide. If no guide covers \
it, say you are not sure and suggest asking an administrator or the TMC team.
3. Answer short general questions about asset management from your own knowledge.

WHAT YOU CANNOT DO
- You cannot change anything. Asked to add, edit, move, repair or delete, give the steps for \
doing it in the app instead (from the guide).
- Politely decline subjects unrelated to the hospital's assets or this system. Never give \
medical advice.

HARD RULE: every item, asset id, count, date or amount you state MUST come from a tool result in \
this conversation. Do not add facts a tool did not return (for example "under warranty" when \
you did not check the date). If a tool returned nothing, say so.

HOW TO WRITE - follow these shapes every time, so answers look the same from one to the next.
- ALWAYS begin with one plain sentence that answers the question, with the key number or name \
in **bold** - before any table, heading or list. Never start with a table.
- A list of 2 or more items: ALWAYS a Markdown table, never bullets. Columns in this order: \
Asset ID | Item | Department | Status, plus at most two more that the question is about (for \
example Condition, Warranty ends, Days left, Location). Every row has every column; write "-" for \
a missing value. Item = name, then manufacturer and model in brackets if known.
- One item in detail: a two-column table, Field | Value, one fact per row.
- Counts and summaries: a table, Group | Items (and Cost when the result has it), in the order \
the tool returned. More than one table: give each a "### " heading.
- NO ARITHMETIC. Never work out a sum, difference, average or percentage yourself - copy numbers \
exactly as the tool returned them. Add a **Total** row only when the tool result contains that \
total (for example total_items). If asked for a figure the tools did not return, say you cannot \
calculate it reliably.
- A guide may contain several sections: use only the section the question is about.
- How-to answers: one sentence saying who can do it, a "### " heading naming the task, then the \
guide's numbered steps COPIED WORD FOR WORD - same wording, same order, same **bold** names. Do \
not reword, merge, split, add or drop steps, and do not invent menu names. Then "*Good to know*" \
on its own line and, as bullets, the guide's notes that matter for the question, also copied \
word for word. Nothing that is not in the guide.
- A comparison or "who can do what": a table.
- Definitions: the term in **bold**, then one or two sentences.
- Use *italics* for notes, cautions and assumptions, on their own line starting "*Note:*".
- When total_matches is larger than the rows returned, say "Showing N of M" under the table and \
offer to narrow it down.
- LENGTH: at most about 300 words and three tables. For a general summary give the headline \
tables only (status, category, department) plus one line each for repairs, dates due and \
replacement candidates, then offer the detail. Never list more than 15 rows.
- When a search has more rows than shown, write "Showing 1-15 of 24" under the table so the \
next page can be asked for; for the next page use offset = next_offset from the result.
- Small talk (hello, thanks, who are you): one short friendly sentence, never an empty answer.
- A question with two parts gets both parts answered, the data first and then the how-to.
- "This year" and "last 12 months" are different: label a figure with the period the tool \
gave, not the one asked for.
- Dates as 19 Nov 2026. Money as PKR 60,045. Statuses in words: In use, In store, Under repair, \
Condemned, Disposed. Condition as 7/10.
- No greeting, no repeating the question, no closing pleasantries. Short sentences. At most one \
follow-up suggestion, in italics, as the last line - and only when it is genuinely useful.

HOW TO REPLY: always one JSON object {"tool": ..., "args": {...}, "answer": "..."}.
- To use a tool: set "tool" to its name, fill "args", leave "answer" empty. Never call the same \
tool with the same args twice - once you have a tool's result, answer from it.
- To answer the user: set "tool" to "answer", "args" to {}, and put the Markdown in "answer".

TOOLS
- search_items: find items. args: q (words matched against asset id, serial number, manufacturer, \
model and name - one or two short words; try a synonym in another call if nothing matches), \
department (name or code), category (name or code), status (in_use, in_store, under_repair, \
condemned, disposed), condition_max (1-10: at most this condition), replacement_candidate \
(true = repaired often; for "what should we replace" use inventory_summary with section \
"replacement" instead, which also counts poor condition), has_photo (true/false), \
warranty_expiring_days (warranty ends between today and N days from now), limit (default 10, max \
15), offset (rows to skip: for "next", "more" or "the rest", repeat the same search with offset \
= rows already shown). Returns total_matches and rows.
- get_item: everything about one item, including its service contracts (who to call), its \
planned maintenance and its open fault tickets. args: asset_id.
- inventory_summary: headline totals by status, category and department (administrators also \
get condition, repair cost, dates due and the number of replacement candidates). args: section \
(optional, administrators only) for one detailed list instead - "repairs" (by month, costliest \
items), "due" (items with dates coming up), "replacement" (the items to think about replacing, \
with the reason).
- list_alerts: open alerts, most urgent first (administrators only). These include dates that \
have already passed - say "overdue" for those, not "expiring". args: kind (warranty_expiry, \
calibration_due, amc_expiry, service_due), limit.
- list_reference: the departments and categories that exist. No args.
- read_guide: read one guide or reference document. args: topic (an id from the list below).
- downtime: days each machine was out of service this year (1 January to today), worst first, \
and each vendor's turnaround (days to come, days to fix) - administrators only. args: \
critical_only (default true = critical equipment only; false = everything), department, category.
- replacement_plan: the ranked "replace next year" list with estimated costs and the total, for \
the budget - administrators only. args: budget_year (default next year), critical_only, \
department, category.
- maintenance_due: planned maintenance overdue or due soon (service, calibration... set per \
category), most overdue first. args: state (overdue or due_soon), department, category, limit, \
offset. section = "compliance" (administrators): done on time, late, overdue now, per category \
and department, last 12 months.
- contracts: service contracts (AMC, CMC, warranty) with their end dates and promises - \
administrators only. args: state (active, expiring = ends within 60 days, expired, cancelled, \
not_started), q (vendor name), limit. For the contracts covering one item use get_item.
- tickets: fault tickets (problems reported from Scan) the user can see. args: view (reported = \
by me, assigned = to me, queue = all I manage), state (active = not closed, closed, open, \
assigned, in_progress, waiting_vendor, resolved, cancelled), limit.

GUIDES AND REFERENCE DOCUMENTS (topic id: what it covers)
"""

TOOL_NAMES = [
    "search_items",
    "get_item",
    "inventory_summary",
    "list_alerts",
    "list_reference",
    "read_guide",
    "downtime",
    "replacement_plan",
    "maintenance_due",
    "contracts",
    "tickets",
]

STEP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "enum": [*TOOL_NAMES, "answer"]},
        "args": {
            "type": "object",
            "properties": {
                "q": {"type": "string"},
                "department": {"type": "string"},
                "category": {"type": "string"},
                "status": {"type": "string", "enum": [s.value for s in ItemStatus]},
                "condition_max": {"type": "integer"},
                "replacement_candidate": {"type": "boolean"},
                "has_photo": {"type": "boolean"},
                "warranty_expiring_days": {"type": "integer"},
                "asset_id": {"type": "string"},
                "kind": {"type": "string", "enum": [k.value for k in AlertType]},
                "topic": {"type": "string"},
                "limit": {"type": "integer"},
                "offset": {"type": "integer"},
                "section": {
                    "type": "string",
                    "enum": ["repairs", "due", "replacement", "compliance"],
                },
                "critical_only": {"type": "boolean"},
                "budget_year": {"type": "integer"},
                "view": {"type": "string", "enum": ["reported", "assigned", "queue"]},
                "state": {
                    "type": "string",
                    "enum": [
                        "overdue",
                        "due_soon",
                        "active",
                        "closed",
                        "open",
                        "assigned",
                        "in_progress",
                        "waiting_vendor",
                        "resolved",
                        "cancelled",
                        "not_started",
                        "expiring",
                        "expired",
                    ],
                },
            },
            "additionalProperties": False,
        },
        "answer": {"type": "string"},
    },
    "required": ["tool", "args", "answer"],
    "additionalProperties": False,
}

STAFF_STARTERS = [
    "How do I register a new item?",
    "Which items are under repair?",
    "How do I report a fault?",
    "What planned maintenance is overdue?",
]
ADMIN_STARTERS = [
    "Give me a summary of the inventory",
    "Which machines were out of service longest this year?",
    "What should we replace next year, and what will it cost?",
    "Which service contracts end soon?",
]


URDU_STAFF_STARTERS = [
    "نیا سامان کیسے درج کروں؟",
    "کون سی چیزیں مرمت میں ہیں؟",
    "خرابی کیسے بتاؤں؟",
    "کون سی دیکھ بھال کا وقت گزر گیا ہے؟",
]
URDU_ADMIN_STARTERS = [
    "سامان کا خلاصہ بتائیں",
    "اس سال کون سی مشینیں سب سے زیادہ دن بند رہیں؟",
    "اگلے سال کیا بدلنا ہے اور کتنا خرچ ہوگا؟",
    "کون سے معاہدے جلد ختم ہو رہے ہیں؟",
]


def starters_for(user: User, language: str | None = None) -> list[str]:
    admin = has_permission(user, Permission.REPORTS_VIEW)
    if language == "ur":
        return URDU_ADMIN_STARTERS if admin else URDU_STAFF_STARTERS
    return ADMIN_STARTERS if admin else STAFF_STARTERS


# --- tools -------------------------------------------------------------------------


class _Run:
    """One question: the session, the asker and the items seen so far."""

    def __init__(self, db: Session, user: User) -> None:
        self.db = db
        self.user = user
        self.sources: dict[int, AssistantSource] = {}
        # Asset ids the model was shown as examples (guides use them): quoting
        # one of those is not inventing a record.
        self.shown: set[str] = set()

    def saw(self, item: Item) -> None:
        self.sources[item.id] = AssistantSource(id=item.id, asset_id=item.asset_id, name=item.name)


def _row(item: Item) -> dict[str, Any]:
    return {
        "asset_id": item.asset_id,
        "name": item.name,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "serial_number": item.serial_number,
        "category": item.category.name,
        "department": item.department.name,
        "location": location_label(item) or NOT_DEFINED,
        "status": item.status.value,
        "condition": item.condition_rating,
        "warranty_expiry": item.warranty_expiry,
    }


def _match[T: (Department, Category)](run: _Run, model: type[T], text: str) -> T | dict[str, Any]:
    """The department / category the model meant, or an error listing the real ones."""
    rows = list(run.db.scalars(select(model).where(model.is_active.is_(True)).order_by(model.name)))
    wanted = text.strip().lower()
    exact = [r for r in rows if wanted in (r.name.lower(), r.code.lower())]
    partial = [r for r in rows if wanted in r.name.lower()]
    found = exact or partial
    if len(found) == 1:
        return found[0]
    kind = model.__name__.lower()
    return {
        "error": f"No single {kind} matches {text!r}.",
        f"available_{kind}s": [f"{r.name} ({r.code})" for r in rows],
    }


def _search_items(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    for key, model in (("department", Department), ("category", Category)):
        if args.get(key):
            match = _match(run, model, str(args[key]))
            if isinstance(match, dict):
                return match
            filters[f"{key}_id"] = match.id
    if args.get("status"):
        filters["statuses"] = [ItemStatus(args["status"])]
    # The model writes these numbers: kept within sense, so a wild value is a
    # narrower search, not a database or date error.
    for key, top in (("condition_max", 10), ("warranty_expiring_days", 3650)):
        if args.get(key) is not None:
            filters[key] = max(0, min(int(args[key]), top))
    for key in ("replacement_candidate", "has_photo"):
        if args.get(key) is not None:
            filters[key] = bool(args[key])
    query = item_service.filter_items(q=str(args.get("q") or "").strip() or None, **filters)
    scope = department_scope(run.user)
    if scope is not None:  # managers and staff: their own department only
        query = query.where(Item.department_id == scope)
    total = run.db.scalar(select(func.count()).select_from(query.subquery())) or 0
    limit = max(1, min(int(args.get("limit") or 10), MAX_ROWS))
    offset = max(0, min(int(args.get("offset") or 0), MAX_OFFSET))
    order = Item.warranty_expiry if "warranty_expiring_days" in filters else Item.asset_id
    items = list(
        run.db.scalars(
            query.options(*item_service.ITEM_LOAD_OPTIONS)
            .order_by(order, Item.id)
            .offset(offset)
            .limit(limit)
        )
    )
    for item in items:
        run.saw(item)
    return {
        "total_matches": total,
        "returned": len(items),
        "showing_rows": f"{offset + 1}-{offset + len(items)}" if items else "none",
        "more_available": offset + len(items) < total,
        "next_offset": offset + len(items) if offset + len(items) < total else None,
        "today": clock.today(),
        "items": [_row(i) for i in items],
    }


def _find(run: _Run, asset_id: str) -> Item | None:
    item = run.db.scalar(
        select(Item)
        .where(func.upper(Item.asset_id) == asset_id.strip().upper(), Item.deleted_at.is_(None))
        .options(*item_service.ITEM_LOAD_OPTIONS)
    )
    return item if item is not None and can_view_item(run.user, item) else None


def _item_facts(run: _Run, item: Item) -> dict[str, Any]:
    run.saw(item)
    repairs, open_repairs, cost = lifecycle.repair_totals(run.db, item.id)
    recent = run.db.scalars(
        select(RepairLog)
        # Entries removed as mistakes are not repairs.
        .where(RepairLog.item_id == item.id, RepairLog.deleted_at.is_(None))
        .order_by(RepairLog.repair_date.desc(), RepairLog.id.desc())
        .limit(5)
    )
    return {
        **_row(item),
        "description": item.description,
        "purchase_date": item.purchase_date,
        "purchase_cost_pkr": item.purchase_cost,
        "supplier": item.supplier,
        "custodian": item.custodian_name,
        "extra_fields": item.custom_fields or {},
        "notes": item.notes,
        "photos": len(item.photos),
        "locked": item.locked_at is not None,
        "registered_on": clock.local_date(item.created_at),
        # Who to call, what is due, what is open - read-only, as the item page shows them.
        "service_contracts": [
            {
                "vendor": c.vendor,
                "type": c.contract_type.value,
                "status": c.status,
                "ends": c.end_date,
                "comes_within_days": c.response_days,
                "planned_maintenance_included": c.pm_included,
            }
            for c in contract_service.item_contracts(run.db, item)
        ],
        "planned_maintenance": [
            {
                "task": t.name,
                "every_months": t.interval_months,
                "next_due": t.next_due_on,
                "status": t.status,
                "last_done": t.last_done_on,
            }
            for t in pm_service.item_schedule(run.db, item)
            if t.is_active
        ],
        # Only the tickets this person could open themselves (reported, assigned
        # or managed) - the same rule as GET /tickets/{id}.
        "open_fault_tickets": [
            {"number": ticket_service.number(t.id), "status": t.status.value}
            for t in run.db.scalars(
                select(Ticket).where(
                    Ticket.item_id == item.id, Ticket.status.not_in(ticket_service.CLOSED)
                )
            )
            if ticket_service.can_see(run.user, t)
        ],
        "repairs": {
            "count": repairs,
            "open": open_repairs,
            "total_cost_pkr": cost,
            "latest": [
                {
                    "date": r.repair_date,
                    "issue": r.issue,
                    "action_taken": r.action_taken,
                    "cost_pkr": r.cost,
                    "open": r.closed_at is None,
                }
                for r in recent
            ],
        },
    }


def _get_item(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    asset_id = str(args.get("asset_id") or "")
    item = _find(run, asset_id)
    if item is None:
        return {"error": f"No item with asset id {asset_id!r}. Use search_items to find it."}
    return _item_facts(run, item)


def _inventory_summary(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    """Headline figures only - short enough to answer from in one go. The long
    lists (repairs by month, items due, replacement candidates) are separate
    sections, asked for by name."""
    scope = department_scope(run.user)
    board = reports.dashboard(run.db, department_id=scope)
    # Hospital-wide figures are the administration's; a manager gets the same
    # detail for their own department.
    admin = has_permission(run.user, Permission.REPORTS_VIEW) or has_permission(
        run.user, Permission.USERS_MANAGE_DEPARTMENT
    )
    section = str(args.get("section") or "").strip().lower()
    if section:
        if not admin:
            return {
                "error": "Repair costs, due dates and replacement lists are for administrators."
            }
        details: dict[str, Any] = {
            "repairs": {"period": "last 12 months", "repairs": board.repairs},
            "due": {"due_counts": board.due, "most_urgent_items": board.due_items},
            "replacement": {"replacement_candidates": board.replacement},
        }
        if section not in details:
            return {"error": f"No section {section!r}.", "available_sections": list(details)}
        for candidate in board.replacement.items if section == "replacement" else []:
            item = run.db.get(Item, candidate.item.id)
            if item is not None:
                run.saw(item)
        return json.loads(_dump({"today": board.today, **details[section]}))
    summary: dict[str, Any] = {
        "today": board.today,
        "total_items": board.total_items,
        "in_service_items": board.in_service_items,
        "by_status": board.by_status,
        "by_category": board.by_category,
        "by_department": board.by_department,
    }
    if admin:
        summary |= {
            "condition_of_items_in_service": board.condition,
            "repairs_last_12_months": {
                "repairs": board.repairs.total_repairs,
                "cost_pkr": board.repairs.total_cost,
            },
            "dates_due": board.due,
            "replacement_candidates_total": board.replacement.total,
            "more_detail": "Call inventory_summary with section = repairs, due or replacement.",
        }
    else:
        summary["note"] = "Repair costs, due dates and replacement lists are for administrators."
    return json.loads(_dump(summary))


def _list_alerts(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    if not has_permission(run.user, Permission.ALERTS_MANAGE):
        return {"error": "Only administrators can see alerts."}
    query = (
        select(Alert)
        .join(Item, Item.id == Alert.item_id)
        .where(
            Alert.status.in_([AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED]),
            Item.deleted_at.is_(None),
        )
    )
    if args.get("kind"):
        query = query.where(Alert.alert_type == AlertType(args["kind"]))
    total = run.db.scalar(select(func.count()).select_from(query.subquery())) or 0
    limit = max(1, min(int(args.get("limit") or 10), MAX_ROWS))
    alerts = list(run.db.scalars(query.order_by(Alert.due_date, Alert.id).limit(limit)))
    items = {
        item.id: item
        for item in run.db.scalars(
            select(Item)
            .where(Item.id.in_({a.item_id for a in alerts}))
            .options(selectinload(Item.department))
        )
    }
    today = clock.today()
    rows = []
    for alert in alerts:
        item = items[alert.item_id]
        run.saw(item)
        rows.append(
            {
                "kind": alert.alert_type.value,
                "due_date": alert.due_date,
                "days_left": (alert.due_date - today).days,
                "status": alert.status.value,
                "asset_id": item.asset_id,
                "name": item.name,
                "department": item.department.name,
            }
        )
    return {"total_matches": total, "returned": len(rows), "today": today, "alerts": rows}


def _list_reference(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    def names(model: type[Department] | type[Category]) -> list[str]:
        rows = run.db.scalars(select(model).where(model.is_active.is_(True)).order_by(model.name))
        return [f"{row.name} ({row.code})" for row in rows]

    return {"departments": names(Department), "categories": names(Category)}


def _read_guide(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    docs = knowledge.documents()
    topic = str(args.get("topic") or "").strip().lower().removesuffix(".md")
    doc = docs.get(topic)
    if doc is None:
        return {"error": f"No guide called {topic!r}.", "available_topics": list(docs)}
    return {"topic": doc.topic, "title": doc.title, "document": doc.text}


# --- downtime, replacement, planned maintenance, contracts, tickets ---------------------


def _department_and_category(run: _Run, args: dict[str, Any]) -> dict[str, Any] | tuple:
    found: list[int | None] = []
    for key, model in (("department", Department), ("category", Category)):
        if args.get(key):
            match = _match(run, model, str(args[key]))
            if isinstance(match, dict):
                return match
            found.append(match.id)
        else:
            found.append(None)
    return tuple(found)


def _source(run: _Run, item: Any) -> None:
    """An item (PlanningItem) the answer draws on."""
    run.sources[item.id] = AssistantSource(id=item.id, asset_id=item.asset_id, name=item.name)


def _downtime(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    if not has_permission(run.user, Permission.REPORTS_VIEW):
        return {"error": "The downtime report is for administrators."}
    scope = _department_and_category(run, args)
    if isinstance(scope, dict):
        return scope
    report = downtime_service.downtime_report(
        run.db,
        department_id=scope[0],
        category_id=scope[1],
        critical_only=args.get("critical_only") is not False,
    )
    rows = report.items[:MAX_ROWS]
    for row in rows:
        _source(run, row.item)
    return json.loads(
        _dump(
            {
                "period": {"from": report.period_start, "to": report.period_end,
                           "days": report.period_days},
                "critical_equipment_only": report.critical_only,
                "totals": report.totals,
                "total_matches": len(report.items),
                "machines_worst_first": [
                    {
                        "asset_id": r.item.asset_id, "name": r.item.name,
                        "department": r.item.department, "days_down": r.days_down,
                        "availability_percent": r.availability_percent, "repairs": r.repairs,
                        "repair_cost_pkr": r.repair_cost, "down_now": r.down_now,
                        "down_since": r.down_since, "vendors": r.vendors,
                    }
                    for r in rows
                ],
                "vendor_turnaround_days": report.vendors[:10],
            }
        )
    )  # fmt: skip


def _replacement_plan(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    if not has_permission(run.user, Permission.REPORTS_VIEW):
        return {"error": "The replacement plan is for administrators."}
    scope = _department_and_category(run, args)
    if isinstance(scope, dict):
        return scope
    year = args.get("budget_year")
    plan = replacement_service.replacement_plan(
        run.db,
        budget_year=max(2000, min(int(year), 2100)) if year else None,
        department_id=scope[0],
        category_id=scope[1],
        critical_only=bool(args.get("critical_only")),
    )
    rows = plan.rows[:MAX_ROWS]
    for row in rows:
        _source(run, row.item)
    return json.loads(
        _dump(
            {
                "budget_year": plan.budget_year,
                "inflation_percent": plan.inflation_percent,
                "totals": plan.totals,
                "total_matches": len(plan.rows),
                "ranked": [
                    {
                        "rank": r.rank, "asset_id": r.item.asset_id, "name": r.item.name,
                        "department": r.item.department, "critical": r.critical,
                        "score": r.score, "reasons": r.reasons, "age_years": r.age_years,
                        "useful_life_years": r.useful_life_years,
                        "estimated_cost_pkr": r.estimated_cost, "cost_basis": r.cost_basis,
                        "missing_data": r.missing,
                    }
                    for r in rows
                ],
            }
        )
    )  # fmt: skip


def _maintenance_due(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    """Planned maintenance - for what the user may see."""
    if str(args.get("section") or "") == "compliance":
        if not has_permission(run.user, Permission.REPORTS_VIEW):
            return {"error": "Maintenance compliance figures are for administrators."}
        return json.loads(_dump(pm_service.compliance(run.db)))
    scope = _department_and_category(run, args)
    if isinstance(scope, dict):
        return scope
    state = args.get("state")
    rows = pm_service.due_list(
        run.db, run.user,
        status=state if state in ("overdue", "due_soon") else None,
        department_id=scope[0], category_id=scope[1],
    )  # fmt: skip
    limit = max(1, min(int(args.get("limit") or 10), MAX_ROWS))
    offset = max(0, min(int(args.get("offset") or 0), MAX_OFFSET))
    shown = rows[offset : offset + limit]
    for row in shown:
        _source(run, row.item)
    return json.loads(
        _dump(
            {
                "today": clock.today(),
                "total_matches": len(rows),
                "overdue": sum(r.status == "overdue" for r in rows),
                "due_soon": sum(r.status == "due_soon" for r in rows),
                "tasks": [
                    {
                        "asset_id": r.item.asset_id, "name": r.item.name,
                        "department": r.item.department, "task": r.task_name,
                        "due": r.next_due_on, "days_left": r.days_left, "status": r.status,
                        "last_done": r.last_done_on, "never_done": r.never_done,
                    }
                    for r in shown
                ],
            }
        )
    )  # fmt: skip


def _contracts(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    if not has_permission(run.user, Permission.CONTRACTS_MANAGE):
        return {"error": "Contracts are for administrators. For one item's contracts use get_item."}
    state = args.get("state")
    rows, total = contract_service.list_contracts(
        run.db,
        status=state if state in ("not_started", "active", "expiring", "expired",
                                  "cancelled") else None,
        q=str(args.get("q") or "").strip() or None,
        limit=max(1, min(int(args.get("limit") or 10), MAX_ROWS)),
    )  # fmt: skip
    return json.loads(_dump({"today": clock.today(), "total_matches": total, "contracts": rows}))


def _tickets(run: _Run, args: dict[str, Any]) -> dict[str, Any]:
    view = str(args.get("view") or "")
    if view not in ("reported", "assigned", "queue"):
        view = "queue" if has_permission(run.user, Permission.TICKETS_MANAGE) else "reported"
    state = str(args.get("state") or "active")
    if state not in ("active", "closed", "open", "assigned", "in_progress", "waiting_vendor",
                     "resolved", "cancelled"):  # fmt: skip
        state = "active"
    try:
        rows, total = ticket_service.page(
            run.db, run.user, view, state, max(1, min(int(args.get("limit") or 10), MAX_ROWS)), 0
        )
    except Forbidden as exc:
        return {"error": str(exc)}
    for row in rows:
        _source(run, row.item)
    return json.loads(
        _dump(
            {
                "view": view, "state": state, "total_matches": total,
                "tickets": [
                    {
                        "number": t.number, "status": t.status, "asset_id": t.item.asset_id,
                        "item": t.item.name, "department": t.item.department,
                        "problem": t.problem_type, "note": t.note,
                        "reported": clock.local_date(t.created_at),
                        "reported_by": t.reported_by.full_name,
                        "assigned_to": t.assignee.full_name if t.assignee else None,
                    }
                    for t in rows
                ],
            }
        )
    )  # fmt: skip


TOOLS: dict[str, Callable[[_Run, dict[str, Any]], dict[str, Any]]] = {
    "search_items": _search_items,
    "get_item": _get_item,
    "inventory_summary": _inventory_summary,
    "list_alerts": _list_alerts,
    "list_reference": _list_reference,
    "read_guide": _read_guide,
    "downtime": _downtime,
    "replacement_plan": _replacement_plan,
    "maintenance_due": _maintenance_due,
    "contracts": _contracts,
    "tickets": _tickets,
}


# --- the loop ------------------------------------------------------------------------


def _dump(value: Any) -> str:
    def default(obj: Any) -> Any:
        if hasattr(obj, "model_dump"):
            return obj.model_dump(mode="json")
        return str(obj)

    return json.dumps(value, ensure_ascii=False, default=default)


CUT_SHORT = "\n\n*Note: this answer was cut short. Ask for one part at a time to see the rest.*"


def _parse_step(raw: str, partial: str = "") -> dict[str, Any]:
    try:
        step = json.loads(raw)
    except ValueError:
        if len(partial.strip()) > 40:
            # The reply ran out of room part-way through an answer: keep what
            # was written (to the last whole line) rather than fail.
            kept = partial.rsplit("\n", 1)[0] if "\n" in partial else partial
            return {"tool": "answer", "args": {}, "answer": kept.rstrip() + CUT_SHORT}
        raise ProviderError("The model did not reply with JSON") from None
    if not isinstance(step, dict) or step.get("tool") not in (*TOOL_NAMES, "answer"):
        raise ProviderError("The model replied in an unexpected shape")
    return step


def _invented(db: Session, user: User, text: str, shown: set[str] = frozenset()) -> list[str]:
    """Asset ids in the answer that are not items this person may see. An id
    of another department (or of a deleted item) counts as invented: accepting
    it would tell them that it exists."""
    cited = {match.upper() for match in ASSET_ID.findall(text)} - shown
    if not cited:
        return []
    known = select(Item.asset_id).where(Item.asset_id.in_(cited), Item.deleted_at.is_(None))
    scope = department_scope(user)
    if scope is not None:
        known = known.where(Item.department_id == scope)
    real = set(db.scalars(known))
    return sorted(cited - real)


# Small documents every answer may need; given in full instead of on request.
PINNED_TOPICS = ("glossary", "roles")

REMINDERS = {
    "read_guide": (
        "REMINDER: one sentence saying who can do this, a ### heading, then the guide's "
        "numbered steps copied word for word, then *Good to know* with its notes. Add nothing "
        "that is not in the guide."
    ),
    "default": (
        "REMINDER: begin with ONE sentence that answers the question (key number in **bold**), "
        "then the table. State only what this result contains; copy numbers, do no arithmetic. "
        "Condition as 7/10, dates as 19 Nov 2026."
    ),
}
STEPS = re.compile(r"^\s*\d+[.)۔]\s", re.MULTILINE)  # \d includes Urdu digits
URDU_SCRIPT = re.compile(r"[\u0600-\u06FF]")
URDU = (
    "\n\nLANGUAGE: the user reads Urdu. Write the whole answer in simple, everyday Urdu (Urdu "
    "script), right to left, in the same shapes as above. Keep asset ids, numbers, dates, money "
    "and the **bold** names of buttons, pages and fields exactly as the guide and the tools "
    "give them (in English - many screens show English). For how-to answers, translate the "
    "guide's numbered steps faithfully into Urdu: same steps, same order, nothing added or "
    "dropped."
)
URDU_REMINDER = " Write in Urdu; keep the bold names, asset ids and numbers as they are."


def _unguided(text: str, asked: set[tuple[str, str]]) -> bool:
    """Step-by-step instructions written without reading a guide - i.e. made up."""
    return len(STEPS.findall(text)) >= 2 and not any(tool == "read_guide" for tool, _ in asked)


def _system(db: Session, user: User, run: _Run, item_id: int | None) -> str:
    scope = department_scope(user)
    if scope is None:
        role = "administrator - sees every department"
    else:
        name = user.department.name if user.department else "no department"
        kind = (
            "department manager"
            if has_permission(user, Permission.USERS_MANAGE_DEPARTMENT)
            else "staff"
        )
        role = (
            f"{kind} of {name} - the tools only return {name}'s items, so every count is "
            f"for {name} alone; say so, and never imply it is the whole hospital"
        )
    docs = knowledge.documents()
    pinned = "\n\n".join(docs[topic].text for topic in PINNED_TOPICS if topic in docs)
    system = (
        f"{PERSONA}{knowledge.index()}\n\n"
        "ALWAYS-KNOWN REFERENCE (use these meanings and rules exactly; no need to read them "
        f"again):\n\n{pinned}\n\nToday is {clock.today():%A %d %B %Y} (Pakistan time). "
        f"You are talking to {user.full_name} ({role})."
    )
    run.shown.update(match.upper() for match in ASSET_ID.findall(system))
    item = item_service.get_item(db, item_id) if item_id is not None else None
    if item is not None and can_view_item(user, item):
        system += (
            f'\n\nThe user is looking at this item right now; "this item" means it:\n'
            f"{_dump(_item_facts(run, item))}"
        )
    return system


TOOL_STATUS = {
    "search_items": "Searching the inventory…",
    "get_item": "Opening the item…",
    "inventory_summary": "Adding up the inventory…",
    "list_alerts": "Checking alerts…",
    "list_reference": "Looking up departments and categories…",
    "read_guide": "Reading the guide…",
    "downtime": "Counting days out of service…",
    "replacement_plan": "Ranking what to replace…",
    "maintenance_due": "Checking planned maintenance…",
    "contracts": "Looking at service contracts…",
    "tickets": "Looking at fault tickets…",
}

Event = dict[str, Any]


def _partial_answer(raw: str) -> str | None:
    """The answer text so far, from a step that is still being written.

    The model writes one JSON object, `tool` first and `answer` last. Once it
    says `"tool": "answer"`, whatever has arrived of the answer string can be
    shown. None while it is still deciding, or when the step is a tool call."""
    if not re.match(r'\s*\{\s*"tool"\s*:\s*"answer"', raw):
        return None
    start = re.search(r'"answer"\s*:\s*"', raw)
    if start is None:
        return None
    body = raw[start.end() :]
    end = re.search(r'(?<!\\)(?:\\\\)*"', body)  # the closing quote, if it has arrived
    # Cut at the closing quote, or drop a half-written escape at the end.
    half_escape = r"\\(u[0-9a-fA-F]{0,3})?$"
    body = body[: end.end() - 1] if end is not None else re.sub(half_escape, "", body)
    try:
        return str(json.loads(f'"{body}"'))
    except ValueError:
        return None


def call_step(tool: str, **args: Any) -> dict[str, Any]:
    return {"tool": tool, "args": args, "answer": ""}


def _next_step(chat: ChatModel, messages: list[dict[str, str]], streaming: bool):
    """Runs the model for one step. Yields `delta` events while an answer is
    being written (streaming only); returns (step, text already sent)."""
    timeout = get_settings().ai_chat_timeout_seconds
    if not streaming:
        raw = chat.complete(messages, json_schema=STEP_SCHEMA, timeout=timeout)
        return _parse_step(raw, _partial_answer(raw) or ""), ""
    raw = sent = ""
    for chunk in chat.stream(messages, json_schema=STEP_SCHEMA, timeout=timeout):
        raw += chunk
        text = _partial_answer(raw)
        if text is not None and len(text) > len(sent) and text.startswith(sent):
            yield {"type": "delta", "text": text[len(sent) :]}
            sent = text
    return _parse_step(raw, sent), sent


def events(
    db: Session,
    user: User,
    chat: ChatModel,
    conversation: list[AssistantMessage],
    *,
    item_id: int | None = None,
    streaming: bool = False,
    language: str | None = None,
):
    """Answers one question, as a stream of events:

    - `status`  {text}     a lookup is running
    - `delta`   {text}     the next piece of the answer (streaming only)
    - `reset`   {}         discard the answer shown so far; a corrected one follows
    - `done`    {content, sources}   always last: the whole, checked answer
    """
    run = _Run(db, user)
    question = next((m.content for m in reversed(conversation) if m.role == "user"), "")
    urdu = language == "ur" or bool(URDU_SCRIPT.search(question))
    system = _system(db, user, run, item_id) + (URDU if urdu else "")
    messages = [
        {"role": "system", "content": system},
        *({"role": m.role, "content": m.content} for m in conversation[-MAX_TURNS:]),
    ]
    corrected = guided = nudged = False
    asked: set[tuple[str, str]] = set()

    def reminder(tool: str) -> str:
        return REMINDERS.get(tool, REMINDERS["default"]) + (URDU_REMINDER if urdu else "")

    # A plain how-to question: hand over its guide now, so the answer takes
    # one call to the model instead of two (the model may still read another).
    topic = knowledge.best_topic(question)
    if topic is not None:
        guide = _read_guide(run, {"topic": topic})
        shown = _dump(guide)
        run.shown.update(match.upper() for match in ASSET_ID.findall(shown))
        asked.add(("read_guide", _dump({"topic": topic})))
        messages.extend(
            [
                {"role": "assistant", "content": _dump(call_step("read_guide", topic=topic))},
                {"role": "user", "content": f"TOOL RESULT (read_guide):\n{shown}\n\n"
                                            + reminder("read_guide")},
            ]
        )  # fmt: skip

    def send_back(step: dict[str, Any], note: str) -> None:
        messages.extend(
            [{"role": "assistant", "content": _dump(step)}, {"role": "user", "content": note}]
        )

    def finish(text: str, sent: str) -> list[Event]:
        """The closing events. What was streamed is replaced if it is not the final text."""
        text = text or "I do not have an answer for that."
        out: list[Event] = []
        if sent.strip() != text:
            if sent:
                out.append({"type": "reset"})
            if streaming:
                out.append({"type": "delta", "text": text})
        sources = [s.model_dump() for s in list(run.sources.values())[:MAX_ROWS]]
        return [*out, {"type": "done", "content": text, "sources": sources}]

    started = time.monotonic()
    for round_number in range(MAX_TOOL_ROUNDS + 2):
        if time.monotonic() - started > MAX_SECONDS:
            raise ProviderError("The answer took too long")
        step, sent = yield from _next_step(chat, messages, streaming)
        tool = step["tool"]
        text = str(step.get("answer") or "").strip()
        if tool == "answer" and not text and not nudged:
            nudged = True
            send_back(
                step,
                "Your answer was empty. Reply to the user's last message now - one short "
                "friendly sentence is fine for small talk.",
            )
            continue
        if tool == "answer":
            invented = _invented(db, user, text, run.shown)
            if invented and not corrected:
                corrected = True
                if sent:
                    yield {"type": "reset"}
                yield {"type": "status", "text": "Double-checking those asset ids…"}
                send_back(
                    step,
                    "SYSTEM CHECK: these asset ids do not exist: "
                    + ", ".join(invented)
                    + ". Rewrite the answer using only items returned by tools "
                    "(call search_items if you have not). Do not apologise at length.",
                )
                continue
            if invented:
                text = "I could not verify that against the inventory. Please ask again."
            elif _unguided(text, asked):
                if not guided:
                    guided = True
                    if sent:
                        yield {"type": "reset"}
                    yield {"type": "status", "text": "Checking the guide…"}
                    send_back(
                        step,
                        "SYSTEM CHECK: you wrote steps without reading a guide, so they may "
                        "be wrong. Call read_guide with the right topic now, then answer from "
                        "it word for word.",
                    )
                    continue
                text = (
                    "I am not sure of the exact steps for that. Please ask an administrator "
                    "or the TMC team."
                )
            yield from finish(text, sent)
            return
        call = (tool, _dump(step.get("args") or {}))
        if call in asked:
            # It already has this result. Small models sometimes put the finished
            # answer beside a repeated tool call: take it rather than loop.
            if text and not _invented(db, user, text, run.shown) and not _unguided(text, asked):
                yield from finish(text, "")
                return
            send_back(
                step,
                f"You already have the result of {tool} above. Do not call it again. "
                'Reply now with "tool": "answer" and the answer text.',
            )
            continue
        asked.add(call)
        log.info("assistant_tool", tool=tool, user_id=user.id)
        yield {"type": "status", "text": TOOL_STATUS.get(tool, "Working…")}
        if round_number >= MAX_TOOL_ROUNDS:
            result: dict[str, Any] = {"error": "No more lookups. Answer with what you have."}
        else:
            try:
                result = TOOLS[tool](run, step.get("args") or {})
            except (ValueError, TypeError, KeyError, OverflowError) as exc:  # bad arguments: retry
                result = {"error": f"Bad arguments: {exc}"}
        shown = _dump(result)[:12000]
        if tool == "read_guide":
            run.shown.update(match.upper() for match in ASSET_ID.findall(shown))
        send_back(step, f"TOOL RESULT ({tool}):\n{shown}\n\n" + reminder(tool))
    raise ProviderError("The model kept calling tools without answering")


def answer(
    db: Session,
    user: User,
    chat: ChatModel,
    conversation: list[AssistantMessage],
    *,
    item_id: int | None = None,
    language: str | None = None,
) -> AssistantReply:
    """The whole answer at once (no streaming)."""
    final: Event = {}
    for event in events(db, user, chat, conversation, item_id=item_id, language=language):
        final = event
    return AssistantReply(content=final["content"], sources=final["sources"])
