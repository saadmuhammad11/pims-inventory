"""Service contracts (AMC / CMC / warranty) with vendors: administrators
manage them; anyone who may see an item sees the contracts covering it."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import DbSession, require, run_service
from app.core.permissions import Permission, can_view_item, has_permission
from app.models import Contract, User
from app.schemas.common import Page
from app.schemas.contracts import (
    ContractCreate,
    ContractDetail,
    ContractItemsAdd,
    ContractRead,
    ContractUpdate,
    ItemContract,
)
from app.services import contracts as service
from app.services import items as item_service

router = APIRouter(tags=["contracts"])

ContractsManager = Annotated[User, Depends(require(Permission.CONTRACTS_MANAGE))]
Viewer = Annotated[User, Depends(require(Permission.INVENTORY_VIEW))]


def _contract(db: Session, contract_id: int) -> Contract:
    contract = db.get(Contract, contract_id)
    if contract is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Contract not found")
    return contract


@router.get("/contracts", summary="List service contracts")
def list_contracts(
    _: ContractsManager,
    db: DbSession,
    status_: Annotated[
        Literal["not_started", "active", "expiring", "expired", "cancelled"] | None,
        Query(alias="status", description="expiring = ends within 60 days"),
    ] = None,
    q: Annotated[str | None, Query(max_length=100, description="Search the vendor")] = None,
    item_id: Annotated[int | None, Query(description="Only contracts covering this item")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ContractRead]:
    """Soonest to end first."""
    rows, total = service.list_contracts(
        db, status=status_, q=q, item_id=item_id, limit=limit, offset=offset
    )
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.post("/contracts", status_code=status.HTTP_201_CREATED, summary="Add a service contract")
def create_contract(body: ContractCreate, user: ContractsManager, db: DbSession) -> ContractDetail:
    """With the items it covers (more can be added later). The promises
    (`response_days`, `uptime_percent`) are what the contract's performance
    is measured against."""
    contract = run_service(lambda: service.create(db, body, user))
    db.commit()
    return service.detail(db, contract)


@router.get("/contracts/{contract_id}", summary="A contract, its items and its performance")
def get_contract(contract_id: int, _: ContractsManager, db: DbSession) -> ContractDetail:
    """`performance`: over the contract period so far - calls answered within
    the promised days and breaches, and each covered item's availability
    against the promised uptime. Null before the contract starts."""
    return service.detail(db, _contract(db, contract_id))


@router.patch("/contracts/{contract_id}", summary="Change or cancel a contract")
def update_contract(
    contract_id: int, body: ContractUpdate, _: ContractsManager, db: DbSession
) -> ContractDetail:
    contract = _contract(db, contract_id)
    run_service(lambda: service.update(db, contract, body))
    db.commit()
    return service.detail(db, contract)


@router.post("/contracts/{contract_id}/items", summary="Add items to a contract")
def add_contract_items(
    contract_id: int, body: ContractItemsAdd, _: ContractsManager, db: DbSession
) -> ContractDetail:
    """Items already on it are left as they are."""
    contract = _contract(db, contract_id)
    run_service(lambda: service.add_items(db, contract, body.item_ids))
    db.commit()
    return service.detail(db, contract)


@router.delete(
    "/contracts/{contract_id}/items/{item_id}",
    summary="Take an item off a contract",
)
def remove_contract_item(
    contract_id: int, item_id: int, _: ContractsManager, db: DbSession
) -> ContractDetail:
    """The link is kept with the day it ended (`removed_at`); 404 if the
    item is not on the contract."""
    contract = _contract(db, contract_id)
    if not service.remove_item(db, contract, item_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="The item is not on this contract")
    db.commit()
    return service.detail(db, contract)


@router.get("/items/{item_id}/contracts", summary="Contracts covering an item")
def list_item_contracts(item_id: int, user: Viewer, db: DbSession) -> list[ItemContract]:
    """Current and past, newest end date first: who to call, and what they
    promised."""
    item = item_service.get_item(
        db, item_id, include_deleted=has_permission(user, Permission.ITEMS_DELETE)
    )
    if item is None or not can_view_item(user, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Item not found")
    return service.item_contracts(db, item)
