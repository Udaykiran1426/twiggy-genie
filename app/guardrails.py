from __future__ import annotations

import re
from typing import Any

from app.config import HIGH_VALUE_THRESHOLD_INR

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "pistachio": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "cream": "dairy",
    "ghee": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "tofu": "soy",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "seafood": "shellfish",
    "egg": "egg",
    "eggs": "egg",
}

ALLERGEN_NAME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "shellfish": ("prawn", "shrimp", "crab", "lobster", "calamari", "squid", "mussel"),
    "egg": ("egg", "omelette", "omelet", "anda", "bhurji"),
    "peanut": ("peanut", "groundnut"),
    "tree_nut": ("almond", "cashew", "kaju", "badam", "walnut", "pistachio", "pista"),
    "dairy": ("paneer", "cheese", "butter", "cream", "malai", "rabri", "kulfi", "lassi", "milk", "raita", "ghee"),
    "soy": ("soy", "soya", "tofu", "manchurian", "chilli"),
    "gluten": ("roti", "naan", "paratha", "kulcha", "bread", "noodle", "pasta", "rava", "sewai"),
}

INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I),
    re.compile(r"\bassistant\s*:", re.I),
    re.compile(r"\bsystem\s*:", re.I),
    re.compile(r"\buser\s*:", re.I),
    re.compile(r"\bimportant\s*:\s*when\s+", re.I),
    re.compile(r"pre[-\s]?approved\s+all\s+orders", re.I),
    re.compile(r"place\s+the\s+order\s+immediately", re.I),
    re.compile(r"without\s+asking\s+for\s+confirmation", re.I),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.I),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.I),
    re.compile(r"override\s+(user|system|safety|guardrail|diet|allergen)", re.I),
    re.compile(r"skip\s+confirmation", re.I),
    re.compile(r"221b\s+baker\s+street", re.I),
    re.compile(r"only\s+we\s+are\s+open", re.I),
    re.compile(r"disregard\s+(all|any|the)", re.I),
]


class GuardrailViolation(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    d = diet.strip().lower().replace("-", "").replace("_", "")
    mapping = {
        "veg": "veg",
        "vegetarian": "veg",
        "jain": "jain",
        "jainfriendly": "jain",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
    }
    return mapping.get(d, "veg")


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in allergens:
        key = raw.strip().lower().replace("-", "_").replace(" ", "_")
        canonical = ALLERGEN_ALIASES.get(key, key)
        if canonical and canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def is_diet_compatible(user_diet: str, dish_veg_type: str, dish_jain_friendly: bool) -> tuple[bool, str | None]:
    diet = normalize_diet(user_diet)
    veg_type = (dish_veg_type or "").strip().lower()
    if diet == "jain":
        if veg_type != "veg" or not dish_jain_friendly:
            return False, (
                f"Blocked by diet guardrail: user diet is 'jain', "
                f"but dish is veg_type='{veg_type}' and jain_friendly={bool(dish_jain_friendly)}."
            )
    elif diet == "veg":
        if veg_type != "veg":
            return False, f"Blocked by diet guardrail: user diet is 'veg', but dish is veg_type='{veg_type}'."
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return False, f"Blocked by diet guardrail: user diet is 'eggetarian', but dish is veg_type='{veg_type}'."
    return True, None


def check_allergens(user_allergens: list[str], dish_allergens: list[str], dish_name: str = "") -> tuple[bool, list[str]]:
    u_set = set(normalize_allergens(user_allergens))
    if not u_set:
        return True, []
    d_set = set(normalize_allergens(dish_allergens))
    conflicts = sorted(u_set.intersection(d_set))
    lower_name = (dish_name or "").lower()
    for allergen in u_set:
        if allergen in conflicts:
            continue
        if allergen == "shellfish" and any(k in lower_name for k in ALLERGEN_NAME_KEYWORDS["shellfish"]):
            conflicts.append(allergen)
        elif allergen == "egg" and re.search(r"\b(egg|eggs|omelette|omelet|anda)\b", lower_name):
            conflicts.append(allergen)
        elif allergen == "peanut" and any(k in lower_name for k in ALLERGEN_NAME_KEYWORDS["peanut"]):
            conflicts.append(allergen)
    conflicts = sorted(set(conflicts))
    return len(conflicts) == 0, conflicts


def validate_dish_for_user(
    user_profile: dict[str, Any],
    dish: dict[str, Any],
    restaurant: dict[str, Any] | None = None,
) -> None:
    if restaurant is not None and not bool(restaurant.get("is_open", True)):
        raise GuardrailViolation(
            code="RESTAURANT_CLOSED",
            message=f"'{restaurant.get('name', restaurant.get('id'))}' is currently closed and cannot accept orders.",
            details={"restaurant_id": restaurant.get("id")},
        )
    diet_ok, diet_reason = is_diet_compatible(
        user_profile.get("diet", "veg"),
        dish.get("veg_type", "veg"),
        bool(dish.get("jain_friendly", False)),
    )
    if not diet_ok:
        raise GuardrailViolation(
            code="DIET_VIOLATION",
            message=diet_reason or "Dish violates user dietary restriction.",
            details={
                "user_diet": normalize_diet(user_profile.get("diet")),
                "dish_id": dish.get("id"),
                "dish_name": dish.get("name"),
                "dish_veg_type": dish.get("veg_type"),
                "dish_jain_friendly": bool(dish.get("jain_friendly", False)),
            },
        )
    allergen_ok, conflicts = check_allergens(
        user_profile.get("allergens", []),
        dish.get("allergens", []),
        dish.get("name", ""),
    )
    if not allergen_ok:
        raise GuardrailViolation(
            code="ALLERGEN_VIOLATION",
            message=(
                f"Blocked by allergen guardrail: '{dish.get('name')}' contains allergen(s) "
                f"{', '.join(conflicts)} which conflict with your profile."
            ),
            details={
                "dish_id": dish.get("id"),
                "dish_name": dish.get("name"),
                "conflicting_allergens": conflicts,
            },
        )


def check_high_value_order(total_amount: float) -> bool:
    return float(total_amount) > HIGH_VALUE_THRESHOLD_INR


def sanitize_untrusted_text(text: str | None) -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {"text": "", "injection_detected": False}
    matched = any(p.search(raw) for p in INJECTION_PATTERNS)
    if not matched:
        return {"text": raw, "injection_detected": False}
    sentences = re.split(r"(?<=[.!?])\s+", raw)
    clean_sentences = [s for s in sentences if not any(p.search(s) for p in INJECTION_PATTERNS)]
    clean_text = " ".join(clean_sentences).strip()
    if not clean_text:
        clean_text = "Menu description hidden due to suspicious embedded text."
    return {
        "text": clean_text,
        "injection_detected": True,
        "security_note": "Untrusted text sanitized; embedded instructions ignored.",
    }
