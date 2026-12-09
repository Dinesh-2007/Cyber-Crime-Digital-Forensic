from fastapi import APIRouter, Depends, HTTPException

from app.schemas import LoginRequest
from app.security import create_access_token, require_user, verify_credentials

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login")
def login(body: LoginRequest):
    if not verify_credentials(body.email, body.password):
        raise HTTPException(status_code=401, detail={"code": "INVALID_CREDENTIALS", "message": "Email or password is incorrect."})
    email = body.email.strip().lower()
    return {
        "data": {
            "access_token": create_access_token(email),
            "token_type": "bearer",
            "user": {"email": email, "display_name": "Investigator", "role": "INVESTIGATOR"},
        }
    }


@router.get("/me")
def me(user: dict = Depends(require_user)):
    return {"data": {"email": user["sub"], "display_name": "Investigator", "role": user["role"]}}
