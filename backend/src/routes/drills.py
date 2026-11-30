from fastapi import APIRouter, Depends, HTTPException, Query

from src.schemas.drills import CopySubmit, DrillCreate
from src.security.access import Actor, actor, can_write
from src.services import acceptance
from src.services.drill_errors import DrillError


router = APIRouter(prefix="/api/restore-drills", tags=["restore-drills"])


@router.get("", dependencies=[Depends(actor)])
def index(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    instance: str | None = Query(None, max_length=45),
):
    items = acceptance.list_drill_orders(limit, offset, instance)
    return {"items": items, "limit": limit, "offset": offset}


@router.post("", status_code=201)
def open_drill(body: DrillCreate, current: Actor = Depends(can_write)):
    try:
        return acceptance.open_drill(body.drill_no, body.instance, body.label, current.email)
    except DrillError as error:
        raise HTTPException(error.status_code, error.detail) from error


@router.get("/{drill_no}", dependencies=[Depends(actor)])
def detail(drill_no: str):
    try:
        return acceptance.get_drill_detail(drill_no)
    except DrillError as error:
        raise HTTPException(error.status_code, error.detail) from error


@router.post("/{drill_no}/copies")
def submit_copy(drill_no: str, body: CopySubmit, current: Actor = Depends(can_write)):
    try:
        outcome = acceptance.submit_copy(
            drill_no, body.kind, body.content, current.email, instance=body.instance,
        )
    except DrillError as error:
        raise HTTPException(error.status_code, error.detail) from error
    return {
        "drill_no": drill_no,
        "kind": str(body.kind),
        "deduped": outcome["deduped"],
        "conflict": outcome["conflict"],
        "already_concluded": outcome.get("already_concluded", False),
        "drill": outcome["drill"],
    }


@router.post("/{drill_no}/verify")
def verify(drill_no: str, current: Actor = Depends(can_write)):
    try:
        outcome = acceptance.retry_verification(drill_no, current.email)
    except DrillError as error:
        raise HTTPException(error.status_code, error.detail) from error
    return {
        "drill_no": drill_no,
        "already_concluded": outcome["already_concluded"],
        "drill": outcome["drill"],
    }
