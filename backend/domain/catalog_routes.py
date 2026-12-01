from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import library, scenes
from domain.contracts import SceneInput

router = APIRouter(tags=["Paper scenes and demonstrator stock"])


@router.get("/rotors")
def rotors(_user=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM lantern_rotors ORDER BY code").fetchall()


@router.get("/rotors/{rotor_id}/shade-stock")
def stock(rotor_id: int, _user=Depends(allow())):
    with transaction() as conn:
        return library.list_stock(conn, rotor_id)


@router.post("/rotors/{rotor_id}/scenes", status_code=201)
def add_scene(rotor_id: int, body: SceneInput, _user=Depends(allow("operator"))):
    with transaction() as conn:
        return scenes.open_scene(conn, rotor_id, body)


@router.get("/scenes/{scene_id}")
def scene(scene_id: int, _user=Depends(allow())):
    with transaction() as conn:
        return scenes.get(conn, scene_id)
