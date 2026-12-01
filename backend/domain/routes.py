from fastapi import APIRouter

from domain import assembly_routes, catalog_routes

router = APIRouter()
router.include_router(catalog_routes.router)
router.include_router(assembly_routes.router)
