"""The ten demo canteens: their accounts, menus, prices and food photos.

Replaces the old demo cafeterias (Central Canteen, Faculty Café, The Burger
Lab, Slice Society, Green Bowl Café, ...) with exactly these ten:

    Open Canteen, Raahula Canteen, Aluth Kalekade Canteen, Gym Canteen,
    Sky Canteen, Walla Canteen, Suziko, Green Cafe Canteen,
    StartupHub Grind Cafe, Hela Bojuna Canteen

Usage (from the backend/ folder, with the same .env Flask uses, AFTER
`python migrate.py`, which adds vendors.archived_at in migration 019):

    python demo_canteens.py            # set up the ten canteens (safe to run again)
    python demo_canteens.py --check    # only report what is there, change nothing
    python demo_canteens.py --reset-passwords   # also set every canteen password back to demo123

What it does, in one transaction:

* Adds each canteen (vendors), its sign-in account (users, role cafeteria,
  password demo123 hashed with Werkzeug like every other account) and its menu
  (menu_items, with opening stock recorded in inventory_movements and dietary
  labels in menu_item_tags). Rows that already exist are left as they are, so
  running it again creates no duplicates and keeps any price, stock or photo a
  canteen changed. Bundled photos are filled in where an item has none yet.
* Retires the OLD DEMO cafeterias from seed.sql (Central Canteen, Faculty
  Café, The Burger Lab, Slice Society, Green Bowl Café) and cafeterias left
  behind by the automated end-to-end tests ("E2E Cafe ..."), instead of
  deleting them: vendors.archived_at is set, it is switched closed, its menu
  items are hidden, and its cafeteria sign-in accounts are suspended (an account whose cafeteria still has open
  orders stays usable until they are finished; run the script again then). Their orders, payments, reviews and ledger
  rows are not touched, so order history and the finance pages stay correct.
  An admin can reverse this by clearing archived_at and reactivating the account.
* Never hides a cafeteria an admin approved. Those stay listed for customers
  (Explore Food shows them as soon as they add menu items). Earlier versions
  of this script hid every other cafeteria; a run now brings any such
  cafeteria back (listing, menu items and its sign-in).

It never writes to a money table (wallets, payments, orders, finance_accounts,
ledger rows, settlements ...). A canteen's finance account is created the
first time money moves for it, as for any new cafeteria.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from werkzeug.security import generate_password_hash

DEMO_PASSWORD = "demo123"
PHOTO_DIR = Path(__file__).resolve().parents[1] / "public" / "images" / "menu"
PHOTO_URL = "/images/menu/"


@dataclass(frozen=True)
class Canteen:
    id: str
    name: str
    username: str
    location: str
    distance_km: float
    opens_at: str = "6:00 AM"   # default opening hours (a canteen can change them)
    closes_at: str = "8:00 PM"


CANTEENS = (
    Canteen("v_open", "Open Canteen", "opencanteen", "University campus · near the main library", 0.2),
    Canteen("v_raahula", "Raahula Canteen", "raahulacanteen", "Raahula hall", 0.4),
    Canteen("v_aluth", "Aluth Kalekade Canteen", "aluthkalekade", "Aluth Kalekade", 0.5),
    Canteen("v_gym", "Gym Canteen", "gymcanteen", "Next to the university gymnasium", 0.6),
    Canteen("v_sky", "Sky Canteen", "skycanteen", "Sky building", 0.4),
    Canteen("v_walla", "Walla Canteen", "wallacanteen", "Walla canteen", 0.7),
    Canteen("v_suziko", "Suziko", "suziko", "University campus", 0.3),
    Canteen("v_green", "Green Cafe Canteen", "greencafe", "University campus", 0.5),
    Canteen("v_grind", "StartupHub Grind Cafe", "grindcafe", "StartupHub · University campus", 0.6, "3:00 PM", "7:00 PM"),
    Canteen("v_hela", "Hela Bojuna Canteen", "helabojuna", "University campus", 0.5),
)
CANTEEN_IDS = tuple(c.id for c in CANTEENS)
EMAIL_DOMAIN = "demo.jeats.lk"
# The demo cafeterias seed.sql loads; replaced by the canteens above.
OLD_DEMO_IDS = ("v_cc", "v_fc", "v_bl", "v_ss", "v_gb")
# Cafeterias the end-to-end tests (tests/e2e/) register and approve.
TEST_CAFE_PREFIX = "E2E Cafe "


@dataclass(frozen=True)
class Food:
    key: str            # id / slug part, e.g. "chicken-rice"
    name: str
    category: str
    price: int          # LKR
    photo: str          # file in public/images/menu/
    description: str
    prep: tuple[int, int]
    stock: int
    max_per_order: int
    allergens: str
    diet: tuple[str, ...]


def food(key, name, category, price, photo, description, prep, stock, max_per, allergens, diet=()):
    return Food(key, name, category, price, photo, description, prep, stock, max_per, allergens, tuple(diet))


# Dietary labels (migration 007). Every item: no beef, no pork.
MEAT = ("no_beef", "no_pork")
VEG = ("vegetarian", "no_beef", "no_pork")

# ------------------------------------------------------------------ standard menu
# Open, Raahula, Aluth Kalekade and Gym (same menu, same prices).
STANDARD = (
    food("chicken-rice", "Chicken Rice", "Rice & Curry", 250, "chicken-rice.jpg",
         "Sri Lankan chicken fried rice with a piece of devilled chicken and a little chilli paste.",
         (10, 15), 40, 5, "Contains soy and egg. Contact the canteen for specific dietary needs.", MEAT),
    food("fish-rice", "Fish Rice (Malu Rice)", "Rice & Curry", 120, "fish-rice.jpg",
         "Rice with fish curry (malu) and a piece of fried fish. The everyday campus lunch.",
         (8, 12), 40, 5, "Contains fish.", MEAT),
    food("egg-rice", "Egg Rice", "Rice & Curry", 130, "egg-rice.jpg",
         "Egg fried rice with scrambled egg, leeks and carrot.",
         (8, 12), 40, 5, "Contains egg and soy.", ("vegetarian", *MEAT)),
    food("vegetable-rice", "Vegetable Rice", "Rice & Curry", 90, "vegetable-rice.jpg",
         "Vegetable fried rice with carrot, beans, leeks and cabbage.",
         (8, 12), 40, 5, "Contains soy.", (*VEG, "egg_free")),
    food("sawan", "Sawan", "Rice & Curry", 1000, "sawan.jpg",
         "A sawan platter to share (3 to 4 people): yellow rice with chicken, egg, devilled potato and sambol.",
         (20, 30), 10, 2, "Contains egg. Contact the canteen for specific dietary needs.", MEAT),
    food("bun", "Bun", "Buns", 40, "bun.jpg",
         "Soft, plain bakery bun.",
         (1, 3), 60, 10, "Contains gluten.", VEG),
    food("egg-bun", "Egg Bun", "Buns", 80, "egg-bun.jpg",
         "Bakery bun filled with spiced egg and onion.",
         (1, 3), 50, 10, "Contains gluten and egg.", ("vegetarian", *MEAT)),
    food("plain-tea", "Plain Tea", "Drinks", 30, "plain-tea.jpg",
         "Hot Ceylon plain tea (no milk).",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
    food("ginger-tea", "Ginger Tea", "Drinks", 40, "ginger-tea.jpg",
         "Hot tea brewed with fresh ginger slices.",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
    food("rolls", "Rolls", "Quick bite", 100, "rolls.jpg",
         "Crumbed Sri Lankan rolls filled with spicy fish and potato.",
         (3, 6), 60, 10, "Contains gluten, egg and fish.", MEAT),
)
INDIAPPA = food("indiappa", "Indiappa (String Hoppers)", "Breakfast", 100, "indiappa.jpg",
                "Ten string hoppers with kiri hodi (coconut milk gravy) and pol sambol.",
                (8, 12), 30, 4, "Contains coconut.", (*VEG, "egg_free"))

# Sky Canteen also sells these buns (standard prices before Sky's +Rs. 10).
EXTRA_BUNS = (
    food("fish-bun", "Fish Bun", "Buns", 80, "fish-bun.jpg",
         "Triangular bakery bun filled with spicy fish and potato.",
         (1, 3), 40, 10, "Contains gluten and fish.", MEAT),
    food("vegetable-bun", "Vegetable Bun", "Buns", 60, "vegetable-bun.jpg",
         "Bakery bun filled with spiced potato, carrot and leeks.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
    food("curry-bun", "Curry Bun", "Buns", 70, "curry-bun.jpg",
         "Bakery bun filled with a spicy potato curry.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
)


def plus(items, extra: int, rename: dict[str, str] | None = None):
    """The same items with `extra` rupees added to each price."""
    rename = rename or {}
    return tuple(Food(**{**f.__dict__, "price": f.price + extra, "name": rename.get(f.key, f.name)}) for f in items)


# ------------------------------------------------------------------ Suziko (premium)
SUZIKO = (
    food("idli", "Idli", "South Indian", 140, "idli.jpg",
         "Three steamed rice and lentil idlis with sambar and coconut chutney.",
         (6, 10), 30, 4, "Contains lentils.", (*VEG, "egg_free", "gluten_free")),
    food("dosa", "Dosa", "South Indian", 170, "dosa.jpg",
         "Crisp plain dosa with sambar and coconut chutney.",
         (8, 12), 30, 4, "Contains lentils.", (*VEG, "egg_free")),
    food("masala-dosa", "Masala Dosa", "South Indian", 240, "masala-dosa.jpg",
         "Crisp dosa filled with spiced potato masala, with sambar and chutney.",
         (10, 14), 30, 4, "Contains lentils.", (*VEG, "egg_free")),
    food("parotta", "Parotta", "South Indian", 160, "parotta.jpg",
         "Two flaky layered parottas with a vegetable kurma.",
         (8, 12), 30, 4, "Contains gluten.", VEG),
    food("roti", "Roti", "South Indian", 140, "roti.jpg",
         "Two soft wheat rotis (chapati) with chickpea curry.",
         (6, 10), 30, 4, "Contains gluten.", (*VEG, "egg_free")),
    food("medu-vada", "Medu Vada", "South Indian", 120, "medu-vada.jpg",
         "Crisp lentil vadas with sambar and chutney.",
         (5, 8), 30, 6, "Contains lentils.", (*VEG, "vegan", "egg_free")),
    food("uttapam", "Uttapam", "South Indian", 220, "uttapam.jpg",
         "Thick rice and lentil pancake topped with onion, tomato and chilli.",
         (10, 14), 20, 4, "Contains lentils.", (*VEG, "egg_free")),
    food("egg-bun", "Egg Bun", "Buns", 100, "egg-bun.jpg",
         "Bakery bun filled with spiced egg and onion.",
         (1, 3), 40, 10, "Contains gluten and egg.", ("vegetarian", *MEAT)),
    food("fish-bun", "Fish Bun", "Buns", 100, "fish-bun.jpg",
         "Triangular bakery bun filled with spicy fish and potato.",
         (1, 3), 40, 10, "Contains gluten and fish.", MEAT),
    food("curry-bun", "Curry Bun", "Buns", 90, "curry-bun.jpg",
         "Bakery bun filled with a spicy potato curry.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
    food("vegetable-bun", "Vegetable Bun", "Buns", 80, "vegetable-bun.jpg",
         "Bakery bun filled with spiced potato, carrot and leeks.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
    food("seeni-sambol-bun", "Seeni Sambol Bun", "Buns", 90, "seeni-sambol-bun.jpg",
         "Bakery bun filled with sweet and spicy caramelised onion sambol.",
         (1, 3), 40, 10, "Contains gluten and fish (Maldive fish).", MEAT),
    food("chicken-sandwich", "Chicken Sandwich", "Snacks", 300, "chicken-sandwich.jpg",
         "Toasted sandwich with chicken, lettuce, tomato and mayonnaise.",
         (5, 8), 25, 4, "Contains gluten, egg and dairy.", MEAT),
    food("vegetable-sandwich", "Vegetable Sandwich", "Snacks", 240, "vegetable-sandwich.jpg",
         "Grilled vegetable sandwich with coleslaw and chilli sauce.",
         (5, 8), 25, 4, "Contains gluten and dairy.", VEG),
    food("ice-cream", "Ice Cream", "Desserts", 180, "ice-cream.jpg",
         "Two scoops of ice cream in a cup with a crisp wafer.",
         (1, 2), 40, 6, "Contains dairy.", ("vegetarian", *MEAT, "gluten_free")),
    food("rolls", "Rolls", "Quick bite", 120, "rolls.jpg",
         "Crumbed Sri Lankan rolls filled with spicy fish and potato.",
         (3, 6), 50, 10, "Contains gluten, egg and fish.", MEAT),
    food("plain-tea", "Plain Tea", "Drinks", 50, "plain-tea.jpg",
         "Hot Ceylon plain tea (no milk).",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
    food("ginger-tea", "Ginger Tea", "Drinks", 60, "ginger-tea.jpg",
         "Hot tea brewed with fresh ginger slices.",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
)

# ------------------------------------------------------------------ Green Cafe (premium)
GREEN_CAFE = (
    food("chicken-kottu", "Chicken Kottu", "Kottu", 650, "chicken-kottu.jpg",
         "Chopped godamba roti stir-fried on the hot plate with chicken, egg, leeks and curry gravy.",
         (12, 18), 30, 4, "Contains gluten and egg.", MEAT),
    food("cheese-kottu", "Cheese Kottu", "Kottu", 850, "cheese-kottu.jpg",
         "Chicken kottu finished with melted cheese.",
         (14, 20), 25, 4, "Contains gluten, egg and dairy.", MEAT),
    food("vegetable-cheese-kottu", "Vegetable Cheese Kottu", "Kottu", 700, "vegetable-cheese-kottu.jpg",
         "Vegetable kottu with carrot, leeks and cabbage, finished with melted cheese.",
         (14, 20), 25, 4, "Contains gluten and dairy.", (*VEG, "egg_free")),
    food("vegetable-kottu", "Vegetable Kottu", "Kottu", 450, "vegetable-kottu.jpg",
         "Chopped godamba roti stir-fried with carrot, leeks, cabbage and spices.",
         (12, 18), 30, 4, "Contains gluten.", (*VEG, "egg_free")),
    food("egg-kottu", "Egg Kottu", "Kottu", 550, "egg-kottu.jpg",
         "Chopped godamba roti stir-fried with egg, leeks and vegetable gravy.",
         (12, 18), 30, 4, "Contains gluten and egg.", ("vegetarian", *MEAT)),
    food("sawan", "Sawan", "Rice & Curry", 1500, "sawan.jpg",
         "A sawan platter to share (3 to 4 people): yellow rice with chicken, egg, devilled potato and sambol.",
         (20, 30), 10, 2, "Contains egg. Contact the canteen for specific dietary needs.", MEAT),
    food("chicken-rice", "Chicken Rice", "Rice & Curry", 350, "chicken-rice.jpg",
         "Sri Lankan chicken fried rice with a piece of devilled chicken and a little chilli paste.",
         (10, 15), 30, 5, "Contains soy and egg. Contact the canteen for specific dietary needs.", MEAT),
    food("egg-rice", "Egg Rice", "Rice & Curry", 250, "egg-rice.jpg",
         "Egg fried rice with scrambled egg, leeks and carrot.",
         (8, 12), 30, 5, "Contains egg and soy.", ("vegetarian", *MEAT)),
    food("vegetable-rice", "Vegetable Rice", "Rice & Curry", 200, "vegetable-rice.jpg",
         "Vegetable fried rice with carrot, beans, leeks and cabbage.",
         (8, 12), 30, 5, "Contains soy.", (*VEG, "egg_free")),
    food("fish-rice", "Fish Rice", "Rice & Curry", 250, "fish-rice.jpg",
         "Rice with fish curry (malu) and a piece of fried fish.",
         (8, 12), 30, 5, "Contains fish.", MEAT),
    food("rolls", "Rolls", "Quick bite", 150, "rolls.jpg",
         "Crumbed Sri Lankan rolls filled with spicy fish and potato.",
         (3, 6), 50, 10, "Contains gluten, egg and fish.", MEAT),
    food("plain-tea", "Plain Tea", "Drinks", 50, "plain-tea.jpg",
         "Hot Ceylon plain tea (no milk).",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
    food("ginger-tea", "Ginger Tea", "Drinks", 60, "ginger-tea.jpg",
         "Hot tea brewed with fresh ginger slices.",
         (2, 4), 100, 10, "", (*VEG, "vegan", "dairy_free", "gluten_free", "egg_free", "nut_free")),
    food("bun", "Plain Bun", "Buns", 60, "bun.jpg",
         "Soft, plain bakery bun.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
    food("egg-bun", "Egg Bun", "Buns", 110, "egg-bun.jpg",
         "Bakery bun filled with spiced egg and onion.",
         (1, 3), 40, 10, "Contains gluten and egg.", ("vegetarian", *MEAT)),
    food("fish-bun", "Fish Bun", "Buns", 110, "fish-bun.jpg",
         "Triangular bakery bun filled with spicy fish and potato.",
         (1, 3), 40, 10, "Contains gluten and fish.", MEAT),
)

# ------------------------------------------------------------------ StartupHub Grind Cafe
# Suziko's lighter items (no dosa, idli, vada, uttapam, parotta or roti), each
# Rs. 10 below Suziko's price, plus a plain bun, milk tea and coffee.
GRIND_FROM_SUZIKO = ("egg-bun", "fish-bun", "curry-bun", "vegetable-bun", "seeni-sambol-bun",
                     "chicken-sandwich", "vegetable-sandwich", "ice-cream", "rolls", "plain-tea", "ginger-tea")
DRINK_TAGS = (*VEG, "gluten_free", "egg_free", "nut_free")
GRIND_EXTRA = (
    food("bun", "Plain Bun", "Buns", 50, "bun.jpg",
         "Soft, plain bakery bun.",
         (1, 3), 40, 10, "Contains gluten.", VEG),
    food("milk-tea", "Milk Tea", "Drinks", 70, "milk-tea.jpg",
         "Hot Ceylon tea with milk and sugar.",
         (2, 4), 100, 10, "Contains dairy.", DRINK_TAGS),
    food("black-coffee", "Black Coffee", "Drinks", 80, "black-coffee.jpg",
         "Hot black coffee, freshly brewed.",
         (2, 4), 80, 10, "", (*DRINK_TAGS, "vegan", "dairy_free")),
    food("milk-coffee", "Milk Coffee", "Drinks", 120, "milk-coffee.jpg",
         "Hot coffee with steamed milk.",
         (3, 5), 80, 10, "Contains dairy.", DRINK_TAGS),
    food("iced-coffee", "Iced Coffee", "Drinks", 200, "iced-coffee.jpg",
         "Chilled coffee with milk over ice.",
         (3, 5), 60, 6, "Contains dairy.", DRINK_TAGS),
)
GRIND_CAFE = (*plus(tuple(f for f in SUZIKO if f.key in GRIND_FROM_SUZIKO), -10), *GRIND_EXTRA)

# Sky and Walla: the standard menu + Rs. 10 on every item (Sky also has more buns).
MENUS: dict[str, tuple[Food, ...]] = {
    "v_open": (*STANDARD, INDIAPPA),
    "v_raahula": (*STANDARD, INDIAPPA),
    "v_aluth": (*STANDARD, INDIAPPA),
    "v_gym": STANDARD,
    "v_sky": plus((*STANDARD, *EXTRA_BUNS), 10, {"bun": "Plain Bun"}),
    "v_walla": plus(STANDARD, 10),
    "v_suziko": SUZIKO,
    "v_green": GREEN_CAFE,
    "v_grind": GRIND_CAFE,
    # Hela Bojuna: Open Canteen's menu + Rs. 20 on every item.
    "v_hela": plus((*STANDARD, INDIAPPA), 20),
}

SLUG_PREFIX = {
    "v_open": "open-canteen", "v_raahula": "raahula", "v_aluth": "aluth-kalekade", "v_gym": "gym-canteen",
    "v_sky": "sky-canteen", "v_walla": "walla-canteen", "v_suziko": "suziko", "v_green": "green-cafe",
    "v_grind": "grind-cafe", "v_hela": "hela-bojuna",
}


# ------------------------------------------------------------------ demonstration ratings
# A demonstration rating (4.1 to 5.0) for each demo item, so the menu does not
# open with every dish at 0 stars. These are NOT customer reviews: no review
# rows, reviewer names or review counts are made up (review_count stays 0).
# The value is stored in menu_items.rating only while an item has no genuine
# review; the first real review then replaces it, because the running average
# in routes/menu.py weighs the old rating by review_count (0). Fixed values,
# so they are the same on every page load and every run.
DEMO_RATING_BASE = {
    "chicken-rice": 4.8, "fish-rice": 4.7, "egg-rice": 4.6, "vegetable-rice": 4.3, "sawan": 4.7,
    "bun": 4.2, "egg-bun": 4.4, "fish-bun": 4.6, "vegetable-bun": 4.3, "curry-bun": 4.4,
    "seeni-sambol-bun": 4.6, "plain-tea": 4.3, "ginger-tea": 4.5, "rolls": 4.5, "indiappa": 4.6,
    "idli": 4.6, "dosa": 4.8, "masala-dosa": 4.9, "parotta": 4.5, "roti": 4.4, "medu-vada": 4.7,
    "uttapam": 4.5, "chicken-sandwich": 4.4, "vegetable-sandwich": 4.2, "ice-cream": 4.7,
    "chicken-kottu": 4.9, "cheese-kottu": 4.7, "vegetable-cheese-kottu": 4.5, "vegetable-kottu": 4.3,
    "egg-kottu": 4.6, "milk-tea": 4.4, "black-coffee": 4.3, "milk-coffee": 4.6, "iced-coffee": 4.7,
}
# Small per-canteen differences so the same dish is not rated identically everywhere.
DEMO_RATING_SHIFT = {"v_open": 0.0, "v_raahula": -0.1, "v_aluth": 0.1, "v_gym": -0.2,
                     "v_sky": 0.1, "v_walla": -0.1, "v_suziko": 0.0, "v_green": 0.1,
                     "v_grind": 0.1, "v_hela": -0.1}
DEMO_RATING_MIN, DEMO_RATING_MAX = 4.1, 5.0


def demo_rating(vendor_id: str, f: Food) -> float:
    """The item's demonstration rating: always within 4.1 to 5.0, the same every time."""
    value = DEMO_RATING_BASE.get(f.key, 4.4) + DEMO_RATING_SHIFT.get(vendor_id, 0.0)
    return round(min(DEMO_RATING_MAX, max(DEMO_RATING_MIN, value)), 1)


def item_id(vendor_id: str, f: Food) -> str:
    return f"m_{vendor_id[2:]}_{f.key.replace('-', '_')}"


def item_slug(vendor_id: str, f: Food) -> str:
    return f"{SLUG_PREFIX[vendor_id]}-{f.key}"


# A close bundled photo for foods whose own photo isn't in public/images/menu/ yet, so a bun
# never shows the generic salad bowl. When the real photo is added, running the script
# again swaps it in (bundled photos are replaced; a canteen's own upload never is).
STAND_IN_PHOTOS = {
    "egg-bun.jpg": "bun.jpg", "fish-bun.jpg": "bun.jpg", "curry-bun.jpg": "bun.jpg",
    "vegetable-bun.jpg": "bun.jpg", "seeni-sambol-bun.jpg": "bun.jpg",
    "cheese-kottu.jpg": "chicken-kottu.jpg", "vegetable-cheese-kottu.jpg": "vegetable-kottu.jpg",
    "sawan.jpg": "chicken-rice.jpg",
}


def photo_url(f: Food) -> str | None:
    """The bundled photo's URL, or None if the file is not in public/images/menu/."""
    return PHOTO_URL + f.photo if (PHOTO_DIR / f.photo).is_file() else None


def photo_or_stand_in(f: Food) -> str | None:
    """photo_url(), else a close bundled photo (STAND_IN_PHOTOS), else None."""
    own = photo_url(f)
    if own:
        return own
    other = STAND_IN_PHOTOS.get(f.photo)
    return PHOTO_URL + other if other and (PHOTO_DIR / other).is_file() else None


def user_id(c: Canteen) -> str:
    return f"u_caf_{c.id[2:]}"


def email(c: Canteen) -> str:
    return f"{c.username}@{EMAIL_DOMAIN}"


# ------------------------------------------------------------------ the work
def apply(tx, *, reset_passwords: bool = False, log=print) -> dict:
    """Set up the ten canteens and retire the old demo cafeterias. Safe to run again.

    Cafeterias an admin approved are never hidden."""
    import diet
    from common import utcnow
    from inventory import move_stock

    if not tx.query_one(
        "SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = 'vendors' AND COLUMN_NAME = 'archived_at'"
    ):
        raise SystemExit("vendors.archived_at is missing. Run `python migrate.py` first (migration 019).")

    now = utcnow()
    report = {"vendors_added": [], "users_added": [], "items_added": 0, "photos_set": 0,
              "retired": [], "restored": [], "accounts_suspended": [], "kept_for_open_orders": [], "missing_photos": set(),
              "demo_ratings_set": 0}

    # Usernames are stored as campus_id / id_number, which login accepts (like an email).
    for c in CANTEENS:
        clash = tx.query_one(
            "SELECT id FROM users WHERE (email = %s OR id_number = %s OR campus_id = %s) AND id <> %s LIMIT 1",
            (email(c), c.username, c.username, user_id(c)),
        )
        if clash:
            raise SystemExit(f"Another account ({clash['id']}) already uses {c.username!r}. Nothing was changed.")

    for c in CANTEENS:
        if tx.query_one("SELECT 1 FROM vendors WHERE id = %s", (c.id,)):
            tx.execute("UPDATE vendors SET archived_at = NULL WHERE id = %s", (c.id,))
        else:
            tx.execute(
                """INSERT INTO vendors (id, name, location, distance_km, open_now, opens_at, closes_at, queue_length)
                   VALUES (%s, %s, %s, %s, TRUE, %s, %s, 0)""",
                (c.id, c.name, c.location, c.distance_km, c.opens_at, c.closes_at),
            )
            report["vendors_added"].append(c.name)

        uid = user_id(c)
        if tx.query_one("SELECT 1 FROM users WHERE id = %s", (uid,)):
            sets = "status = 'active', verification_status = 'approved', vendor_id = %s"
            params: list = [c.id]
            if reset_passwords:
                sets += ", password_hash = %s, token_version = token_version + 1"
                params.append(generate_password_hash(DEMO_PASSWORD))
            tx.execute(f"UPDATE users SET {sets} WHERE id = %s", (*params, uid))
        else:
            tx.execute(
                """INSERT INTO users (id, name, email, password_hash, role, campus_id, id_number, verification_status,
                                      status, vendor_id, email_verified_at)
                   VALUES (%s, %s, %s, %s, 'cafeteria', %s, %s, 'approved', 'active', %s, %s)""",
                (uid, c.name, email(c), generate_password_hash(DEMO_PASSWORD), c.username, c.username, c.id, now),
            )
            report["users_added"].append(c.username)

        known_tags = {t["id"] for t in tx.query("SELECT id FROM dietary_tags")}
        for f in MENUS[c.id]:
            mid, url = item_id(c.id, f), photo_url(f)
            if url is None:
                report["missing_photos"].add(f.photo)
                url = photo_or_stand_in(f)
            row = tx.query_one("SELECT image_url FROM menu_items WHERE id = %s", (mid,))
            if row:
                # Keep the canteen's own edits; only fill in a bundled photo where there is none.
                if url and (row["image_url"] is None or row["image_url"].startswith(PHOTO_URL)) and row["image_url"] != url:
                    tx.execute("UPDATE menu_items SET image_url = %s WHERE id = %s", (url, mid))
                    report["photos_set"] += 1
                # Demonstration rating only where the item has no rating and no genuine review.
                if tx.query_one(
                    """SELECT 1 FROM menu_items m WHERE m.id = %s AND m.rating = 0 AND m.review_count = 0
                       AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.item_id = m.id)""",
                    (mid,),
                ):
                    tx.execute("UPDATE menu_items SET rating = %s WHERE id = %s", (demo_rating(c.id, f), mid))
                    report["demo_ratings_set"] += 1
                continue
            tx.execute(
                """INSERT INTO menu_items (id, vendor_id, name, slug, category, description, price, image_url, rating,
                                           review_count, prep_min, prep_max, stock, max_per_order, allergens, available)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, %s, 0, %s, %s, TRUE)""",
                (mid, c.id, f.name, item_slug(c.id, f), f.category, f.description, f.price, url, demo_rating(c.id, f),
                 f.prep[0], f.prep[1], f.max_per_order, f.allergens or None),
            )
            move_stock(tx, mid, f.stock, "restock", actor_id=uid, note="Opening stock (demo canteen setup)")
            diet.set_item_tags(tx, mid, [t for t in dict.fromkeys(f.diet) if t in known_tags])
            report["items_added"] += 1
            report["demo_ratings_set"] += 1
            if url:
                report["photos_set"] += 1

    # Bring back cafeterias an earlier version of this script hid: anything that is neither
    # one of the canteens, an old demo cafeteria nor an end-to-end test leftover.
    marks = ", ".join(["%s"] * len(CANTEEN_IDS))
    old_marks = ", ".join(["%s"] * len(OLD_DEMO_IDS))
    is_retirable = f"(id IN ({old_marks}) OR name LIKE %s)"
    retirable = (*OLD_DEMO_IDS, TEST_CAFE_PREFIX + "%")
    for v in tx.query(f"SELECT id, name FROM vendors WHERE archived_at IS NOT NULL AND id NOT IN ({marks}) "
                      f"AND NOT {is_retirable} ORDER BY name", (*CANTEEN_IDS, *retirable)):
        tx.execute("UPDATE vendors SET archived_at = NULL, open_now = TRUE WHERE id = %s", (v["id"],))
        tx.execute("UPDATE menu_items SET available = TRUE WHERE vendor_id = %s", (v["id"],))
        tx.execute("UPDATE users SET status = 'active' WHERE role = 'cafeteria' AND vendor_id = %s "
                   "AND status = 'suspended'", (v["id"],))
        report["restored"].append(v["name"])

    # Retire the old demo cafeterias and test leftovers. Nothing is deleted.
    old = tx.query(f"SELECT id, name FROM vendors WHERE archived_at IS NULL AND {is_retirable} ORDER BY name",
                   retirable)
    for v in old:
        tx.execute("UPDATE vendors SET archived_at = %s, open_now = FALSE WHERE id = %s", (now, v["id"]))
        tx.execute("UPDATE menu_items SET available = FALSE WHERE vendor_id = %s", (v["id"],))
        report["retired"].append(v["name"])
    # Suspend the retired cafeterias' sign-ins, except where orders are still open: those
    # accounts stay usable so the orders can be finished or cancelled the normal way.
    accounts = tx.query(
        f"""SELECT u.id, u.email, u.vendor_id, v.name,
                   (SELECT COUNT(*) FROM orders o WHERE o.vendor_id = u.vendor_id AND o.status IN
                      ('placed', 'accepted', 'preparing', 'ready', 'out_for_delivery')) AS open_orders
            FROM users u JOIN vendors v ON v.id = u.vendor_id
            WHERE u.role = 'cafeteria' AND u.status = 'active' AND v.archived_at IS NOT NULL
              AND u.vendor_id NOT IN ({marks})""",
        CANTEEN_IDS,
    )
    for u in accounts:
        if u["open_orders"]:
            report["kept_for_open_orders"].append(f"{u['email']} ({u['name']}: {u['open_orders']} open order(s))")
            continue
        tx.execute("UPDATE users SET status = 'suspended', token_version = token_version + 1 WHERE id = %s", (u["id"],))
        report["accounts_suspended"].append(u["email"])

    if report["retired"] or report["vendors_added"] or report["restored"]:
        tx.execute(
            "INSERT INTO system_logs (id, level, message, created_at) VALUES (%s, 'info', %s, %s)",
            (f"log_demo_{now:%Y%m%d%H%M%S}", "Demo canteens set up: " + ", ".join(c.name for c in CANTEENS)
             + (f"; retired: {', '.join(report['retired'])}" if report["retired"] else "")
             + (f"; restored: {', '.join(report['restored'])}" if report["restored"] else ""), now),
        )
    report["missing_photos"] = sorted(report["missing_photos"])
    return report


def check(q) -> list[str]:
    """Problems with the demo canteens as they are now (empty list = all good)."""
    problems = []
    live = {v["id"]: v["name"] for v in q("SELECT id, name FROM vendors WHERE archived_at IS NULL")}
    hidden = [c.name for c in CANTEENS if c.id not in live]
    if hidden:
        problems.append("Not visible to customers: " + ", ".join(hidden) + ".")
    leftovers = [name for vid, name in live.items() if vid in OLD_DEMO_IDS or name.startswith(TEST_CAFE_PREFIX)]
    if leftovers:
        problems.append("Old demo cafeterias still visible: " + ", ".join(sorted(leftovers)) + ".")
    for c in CANTEENS:
        u = q("SELECT status, role, vendor_id FROM users WHERE id = %s", (user_id(c),))
        if not u or u[0]["status"] != "active" or u[0]["role"] != "cafeteria" or u[0]["vendor_id"] != c.id:
            problems.append(f"{c.name}: sign-in account {c.username} missing or not active.")
        have = {r["id"]: r for r in q("SELECT id, price FROM menu_items WHERE vendor_id = %s", (c.id,))}
        for f in MENUS[c.id]:
            if item_id(c.id, f) not in have:
                problems.append(f"{c.name}: {f.name} missing.")
        unrated = q("SELECT name FROM menu_items WHERE vendor_id = %s AND rating = 0 AND review_count = 0", (c.id,))
        if unrated:
            problems.append(f"{c.name}: no demo rating on " + ", ".join(r["name"] for r in unrated) + ".")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Set up the ten demo canteens.")
    parser.add_argument("--check", action="store_true", help="only report, change nothing")
    parser.add_argument("--reset-passwords", action="store_true", help="set every canteen password back to demo123")
    args = parser.parse_args(argv)

    from app import create_app
    from config import Config
    from db import query, transaction

    print(f"Database: {Config.DB_NAME} on {Config.DB_HOST}:{Config.DB_PORT}")
    app = create_app(Config)
    with app.app_context():
        if not args.check:
            with transaction() as tx:
                r = apply(tx, reset_passwords=args.reset_passwords)
            print(f"Canteens added: {', '.join(r['vendors_added']) or 'none (already there)'}")
            print(f"Accounts added: {', '.join(r['users_added']) or 'none (already there)'}")
            print(f"Menu items added: {r['items_added']}, photos set: {r['photos_set']}, "
                  f"demo ratings set: {r['demo_ratings_set']} (items with real reviews keep their own rating)")
            print(f"Retired (hidden, history kept): {', '.join(r['retired']) or 'none'}")
            if r["restored"]:
                print("Cafeterias added by an admin, visible again: " + ", ".join(r["restored"]))
            print(f"Old cafeteria sign-ins suspended: {', '.join(r['accounts_suspended']) or 'none'}")
            if r["kept_for_open_orders"]:
                print("Kept signed in until their open orders are finished (run this again afterwards): "
                      + "; ".join(r["kept_for_open_orders"]))
            if r["missing_photos"]:
                print("Photos not found in public/images/menu/ (a similar bundled photo is used until they are added): "
                      + ", ".join(r["missing_photos"]))
        problems = check(query)
        # Still inside the app context: query() needs it for its connection.
        others = query("SELECT name FROM vendors WHERE archived_at IS NULL AND id NOT IN ("
                       + ", ".join(["%s"] * len(CANTEEN_IDS)) + ") ORDER BY name", CANTEEN_IDS)
    if problems:
        print("\n".join(["Problems:", *problems]))
        return 1
    print("OK: the ten demo canteens are visible, each with its account and menu.")
    if others:
        print("Also visible (added by an admin): " + ", ".join(v["name"] for v in others))
    print(f"Sign in as a cafeteria with the username (e.g. opencanteen) and password {DEMO_PASSWORD}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
