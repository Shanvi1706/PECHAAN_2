"""
Auth Router — Check In/Check Out feature's minimal real backend login.

Deliberately narrow: this exists so the new attendance-window config
endpoint can be genuinely backend-enforced. It does not replace or
change any existing page's login flow — Login.jsx keeps its own
existing client-side check for instant navigation, and additionally
calls this endpoint to obtain a real, server-verified token used only
by the new SuperAdmin config action.
"""
from fastapi import APIRouter, Body, HTTPException

from ..services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
async def login(body: dict = Body(...)):
    username = str(body.get("username", ""))
    password = str(body.get("password", ""))
    role = auth_service.authenticate(username, password)
    if role is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = auth_service.create_session(username, role)
    return {"token": token, "role": role}


@router.post("/logout")
async def logout(body: dict = Body({})):
    token = body.get("token")
    if token:
        auth_service.revoke_session(token)
    return {"status": "OK"}
