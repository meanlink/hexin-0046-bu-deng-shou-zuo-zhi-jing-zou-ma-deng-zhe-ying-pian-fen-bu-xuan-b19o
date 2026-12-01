from core.errors import DomainError

from domain import plans


def run(conn, kind, payload):
    if kind != plans.TASK:
        raise DomainError(422, "Unknown rotor bench task")
    return plans.execute(conn, payload["scene_id"])
