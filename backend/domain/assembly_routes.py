from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import plan_store, plans, readback
from domain.contracts import ArrangementInput, SegmentReading, Signoff

router = APIRouter(tags=["Fitting plan and bright window readback"])


@router.post("/scenes/{scene_id}/arrangements", status_code=202)
def arrange(scene_id: int, body: ArrangementInput, user=Depends(allow("operator"))):
    with transaction() as conn:
        return plans.open_plan(conn, scene_id, body.placements, user["id"])


@router.get("/arrangements/{arrangement_id}")
def detail(arrangement_id: int, _user=Depends(allow())):
    with transaction() as conn:
        return plan_store.detail(conn, arrangement_id)


@router.post("/arrangements/{arrangement_id}/return")
def abandon(arrangement_id: int, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return plans.release(conn, arrangement_id)


@router.post("/arrangements/{arrangement_id}/readback/segments", status_code=201)
def record(arrangement_id: int, body: SegmentReading, user=Depends(allow("admin"))):
    with transaction() as conn:
        return readback.record_segment(conn, arrangement_id, body, user["id"])


@router.post("/arrangements/{arrangement_id}/readback/sign", status_code=201)
def sign_off(arrangement_id: int, body: Signoff, user=Depends(allow("admin"))):
    with transaction() as conn:
        return readback.sign(conn, arrangement_id, body.segments, user["id"])
