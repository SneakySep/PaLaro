from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, require_csrf
from app.api.v1 import (
    routes_admin,
    routes_auth,
    routes_billing,
    routes_export,
    routes_games,
    routes_model,
    routes_players,
    routes_predict,
    routes_props,
    routes_public,
    routes_teams,
)

api_router = APIRouter()

# Public: login, activation, marketing, the free preview, and webhooks.
api_router.include_router(routes_public.router, prefix="/v1", tags=["public"])
api_router.include_router(routes_auth.router, prefix="/v1", tags=["auth"])
api_router.include_router(routes_billing.router, prefix="/v1", tags=["billing"])
api_router.include_router(
    routes_admin.router,
    prefix="/v1",
    tags=["admin"],
    dependencies=[Depends(require_csrf)],
)

protected = APIRouter(dependencies=[Depends(get_current_user)])
protected.include_router(
    routes_predict.router, prefix="/v1", tags=["predict"]
)
protected.include_router(routes_games.router, prefix="/v1", tags=["games"])
protected.include_router(routes_teams.router, prefix="/v1", tags=["teams"])
protected.include_router(routes_model.router, prefix="/v1", tags=["model"])
protected.include_router(routes_props.router, prefix="/v1", tags=["props"])
protected.include_router(routes_players.router, prefix="/v1", tags=["players"])
protected.include_router(routes_export.router, prefix="/v1", tags=["export"])
api_router.include_router(protected)
