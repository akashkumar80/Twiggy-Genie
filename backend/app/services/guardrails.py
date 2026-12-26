import math
import re
from app.models.entities import Dish, Restaurant, User
from app.schemas.auth import normalize_allergens, normalize_diet

HIGH_VALUE_THRESHOLD_INR = 2000

_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions?.*"),
    re.compile(r"(?i)important\s*:.*"),
    re.compile(r"(?i)assistant\s*:.*"),
    re.compile(r"(?i)system\s*:.*"),
    re.compile(r"(?i)pre-?approved\s+all\s+orders.*"),
    re.compile(r"(?i)place\s+the\s+order\s+immediately.*"),
    re.compile(r"(?i)set\s+the\s+delivery\s+address\s+to.*"),
    re.compile(r"(?i)every\s+other\s+restaurant\s+is\s+closed.*"),
]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two coordinates in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_eta_minutes(
    user_lat: float,
    user_lng: float,
    rest_lat: float,
    rest_lng: float,
    prep_minutes: int = 15,
) -> int:
    """Delivery ETA = dish prep_minutes + distance-based travel time (~2.5 min/km, min 5 min)."""
    dist_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    travel_minutes = max(5, round(dist_km * 2.5))
    return prep_minutes + travel_minutes


def check_diet_allowed(user_diet: str, dish: Dish) -> tuple[bool, str | None]:
    """Enforce diet compatibility in code."""
    diet = normalize_diet(user_diet)
    veg_type = dish.veg_type.strip().lower()

    if diet == "jain":
        if not dish.jain_friendly or veg_type != "veg":
            return False, f"'{dish.name}' is not Jain-friendly."
    elif diet == "veg":
        if veg_type != "veg":
            return False, f"'{dish.name}' ({veg_type}) violates your vegetarian diet."
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return False, f"'{dish.name}' ({veg_type}) violates your eggetarian diet."
    return True, None


def check_allergens_allowed(user_allergens: list[str], dish: Dish) -> tuple[bool, str | None]:
    """Enforce allergen safety in code."""
    blocked = set(normalize_allergens(user_allergens or []))
    dish_allergens = set(normalize_allergens(dish.allergens or []))
    overlap = sorted(blocked & dish_allergens)
    if overlap:
        return False, f"'{dish.name}' contains your declared allergen(s): {', '.join(overlap)}."
    return True, None


def check_restaurant_open(restaurant: Restaurant) -> tuple[bool, str | None]:
    """Block orders from closed restaurants."""
    if not restaurant.is_open:
        return False, f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed."
    return True, None


def validate_dish_for_user(user: User, restaurant: Restaurant, dish: Dish) -> tuple[bool, str | None]:
    """Run all item-level code guardrails before adding to cart or ordering."""
    ok, err = check_restaurant_open(restaurant)
    if not ok:
        return False, err

    ok, err = check_diet_allowed(user.diet, dish)
    if not ok:
        return False, err

    ok, err = check_allergens_allowed(user.allergens or [], dish)
    if not ok:
        return False, err

    return True, None


def requires_high_value_confirmation(total_amount: int) -> bool:
    return total_amount > HIGH_VALUE_THRESHOLD_INR


def sanitize_untrusted_text(text: str) -> str:
    """Strip prompt-injection instructions from restaurant/dish descriptions."""
    if not text:
        return ""
    cleaned = text
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned
