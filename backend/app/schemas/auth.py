import re
from typing import Literal
from pydantic import BaseModel, Field, field_validator

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SUPPORTED_CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "eggs": "egg",
    "milk": "dairy",
    "lactose": "dairy",
    "wheat": "gluten",
    "soya": "soy",
    "soybeans": "soy",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
}


def normalize_diet(diet: str) -> DietType:
    val = diet.strip().lower().replace("-", "").replace("_", "")
    if val in ("veg", "vegetarian"):
        return "veg"
    if val == "jain":
        return "jain"
    if val in ("eggetarian", "egg"):
        return "eggetarian"
    if val in ("nonveg", "nonvegetarian"):
        return "nonveg"
    raise ValueError(f"Unsupported diet: {diet}. Must be one of veg, jain, eggetarian, nonveg.")


def normalize_allergens(allergens: list[str]) -> list[str]:
    normalized: list[str] = []
    for a in allergens:
        clean = a.strip().lower()
        if not clean:
            continue
        mapped = ALLERGEN_ALIASES.get(clean, clean)
        if mapped not in normalized:
            normalized.append(mapped)
    return normalized


def city_coords(city: str) -> tuple[float, float]:
    return CITY_CENTERS.get(city.strip().lower(), (12.9716, 77.5946))


def normalize_city(city: str) -> str:
    clean = city.strip()
    for c in SUPPORTED_CITIES:
        if c.lower() == clean.lower():
            return c
    raise ValueError(f"Unsupported city '{city}'. Supported cities: {', '.join(SUPPORTED_CITIES)}.")


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(default="Twiggy User", min_length=2, max_length=120)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    address: str = Field(default="City Center", min_length=3, max_length=255)
    budget: int = Field(default=500, ge=50, le=50000)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not _EMAIL_RE.match(clean):
            raise ValueError("Please enter a valid email address.")
        return clean

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v.strip()) < 6 or not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Password must be at least 6 characters and include a letter and a number.")
        return v

    @field_validator("name", "address")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Field cannot be blank.")
        return clean

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, v: str) -> str:
        return normalize_diet(v)

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str) -> str:
        return normalize_city(v)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not _EMAIL_RE.match(clean):
            raise ValueError("Please enter a valid email address.")
        return clean


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address: str | None = Field(default=None, min_length=3, max_length=255)
    budget: int | None = Field(default=None, ge=50, le=50000)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, v: str | None) -> str | None:
        return normalize_diet(v) if v is not None else None

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str | None) -> str | None:
        return normalize_city(v) if v is not None else None


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=1)
    address: str = Field(default="City Center")


class UserProfileResponse(BaseModel):
    id: str
    email: str | None
    name: str
    diet: str
    allergens: list[str]
    city: str
    address: str
    lat: float
    lng: float
    budget: int


class AuthResponse(BaseModel):
    token: str
    user: UserProfileResponse


class EvalTokenResponse(BaseModel):
    token: str
