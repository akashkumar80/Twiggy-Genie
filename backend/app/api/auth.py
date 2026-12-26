from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.models.entities import User
from app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserProfileResponse,
    city_coords,
    normalize_allergens,
    normalize_diet,
)

router = APIRouter(prefix="/api", tags=["auth"])


def _to_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        diet=user.diet,
        allergens=user.allergens or [],
        city=user.city,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        budget=user.budget,
    )


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    try:
        diet = normalize_diet(payload.diet)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    lat, lng = city_coords(payload.city)
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        name=payload.name.strip(),
        diet=diet,
        allergens=normalize_allergens(payload.allergens),
        city=payload.city.strip(),
        address=payload.address.strip(),
        lat=lat,
        lng=lng,
        budget=payload.budget,
        is_eval=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id)
    return AuthResponse(token=token, user=_to_profile(user))


@router.post("/auth/login", response_model=AuthResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    email = payload.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user.id)
    return AuthResponse(token=token, user=_to_profile(user))


@router.get("/auth/me", response_model=UserProfileResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return _to_profile(current_user)


@router.patch("/auth/profile", response_model=UserProfileResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.diet is not None:
        try:
            current_user.diet = normalize_diet(payload.diet)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if payload.allergens is not None:
        current_user.allergens = normalize_allergens(payload.allergens)
    if payload.city is not None:
        current_user.city = payload.city.strip()
        current_user.lat, current_user.lng = city_coords(current_user.city)
    if payload.address is not None:
        current_user.address = payload.address.strip()
    if payload.budget is not None:
        current_user.budget = payload.budget

    await db.commit()
    await db.refresh(current_user)
    return _to_profile(current_user)


@router.post("/eval/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
async def create_eval_token(payload: EvalTokenRequest, db: AsyncSession = Depends(get_db)):
    try:
        diet = normalize_diet(payload.diet)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    lat, lng = city_coords(payload.city)
    user = User(
        email=None,
        password_hash=None,
        name="Eval User",
        diet=diet,
        allergens=normalize_allergens(payload.allergens),
        city=payload.city.strip(),
        address=payload.address.strip(),
        lat=lat,
        lng=lng,
        budget=payload.budget,
        is_eval=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id)
    return EvalTokenResponse(token=token)
