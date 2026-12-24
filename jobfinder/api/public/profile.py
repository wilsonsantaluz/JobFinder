"""Perfil mestre (recurso restrito ao dono da instância). Não-donos recebem 404, como se a rota não existisse."""
from fastapi import APIRouter, HTTPException, Request

from jobfinder.accounts.profile import get_profile, put_profile
from jobfinder.api.public.account import _require_user
from jobfinder.api.schemas import ProfileRequest, ProfileResponse
from jobfinder.domain.profile import ProfileError

router = APIRouter(tags=["profile"])


def _owner(request: Request, *, check_csrf: bool = False):
    rt = request.app.state.runtime
    _, user = _require_user(rt, request, check_csrf=check_csrf)
    if user["email"].lower() not in rt.owners:
        raise HTTPException(status_code=404, detail="Not Found")
    return rt, user


@router.get("/api/v1/me/profile", response_model=ProfileResponse)
def read_profile(request: Request):
    rt, user = _owner(request)
    profile, updated_at = get_profile(rt.accounts, user["id"])
    return {"profile": profile, "updated_at": updated_at}


@router.put("/api/v1/me/profile", response_model=ProfileResponse)
def write_profile(payload: ProfileRequest, request: Request):
    rt, user = _owner(request, check_csrf=True)
    try:
        profile, updated_at = put_profile(rt.accounts, user["id"], payload.profile)
    except ProfileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"profile": profile, "updated_at": updated_at}
