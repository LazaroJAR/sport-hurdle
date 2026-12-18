from fastapi import APIRouter

from app.api import catalog, hurdlers, races

router = APIRouter()
router.include_router(catalog.router)
router.include_router(hurdlers.router)
router.include_router(races.router)


@router.get("/")
def root():
    return {
        "module": "sport-hurdles",
        "message": "API del módulo atletismo: carreras con vallas 100 / 110 / 400 m (World Athletics)",
        "endpoints": [
            "/suite-events",
            "/categories",
            "/regulations",
            "/result-types",
            "/hurdlers",
            "/races",
            "/races/{id}/entries",
            "/races/{id}/entries/{entry_id}/splits",
            "/races/{id}/entries/{entry_id}/metrics",
        ],
    }
