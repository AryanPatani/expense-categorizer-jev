"""Category definitions, kept as named versions so old results stay reproducible.

v0: the original wording (84.4% on the dev set, 3-run mean).
v1: first tuned wording (92.7% on the dev set; 75.0% on the unseen holdout, the clean holdout estimate).
v2: current wording (93.0% on the dev set; 86.5% on the holdout, but v2 was written after seeing the
    v1 holdout mistakes, so that holdout number is optimistic). Fixes the food/groceries conflict.

Never edit a published version. To change wording, add v3 and evaluate it.
"""

_SAME_IN_V1_V2 = {
    "transport": "Cabs and autos (Uber, Ola, Rapido), fuel, metro, bus, parking, tolls, local train tickets and passes within a city",
    "bills": "Electricity, water, phone recharge, internet, rent, insurance",
    "shopping": "Physical products that are not food or medicine: clothes, electronics, stationery, toiletries, merchandise",
    "entertainment": "Movies, streaming, games, events, sports turfs, fun subscriptions",
    "health": "Doctors, pharmacy and medicines, gym, medical tests",
    "travel": "Flights, intercity train or bus tickets, hotels, trip bookings",
    "other": "Services and fees with no category above: haircut, tailoring, laundry, repairs and servicing, photocopy or printing, contest or exam fees, cash withdrawals, money sent to people",
}

DEFINITIONS: dict[str, dict[str, str]] = {
    "v0": {
        "food": "Restaurants, cafes, food delivery, takeaway",
        "groceries": "Supermarkets, vegetables, daily household food items",
        "transport": "Cabs, fuel, metro, bus, parking, tolls",
        "bills": "Electricity, water, phone, internet, rent, insurance",
        "shopping": "Clothes, electronics, online shopping, home goods",
        "entertainment": "Movies, streaming, games, events, subscriptions for fun",
        "health": "Doctors, pharmacy, gym, medical tests",
        "travel": "Flights, trains, hotels, holiday bookings",
        "other": "Does not clearly fit any category above",
    },
    "v1": {
        "food": "Ready-to-eat meals, snacks, street food, drinks, cafes, canteen or mess, food delivery",
        "groceries": "Ingredients and packaged items for home: vegetables, milk, bread, eggs, quick-commerce grocery orders",
        **_SAME_IN_V1_V2,
    },
    "v2": {
        "food": "Meals and items eaten or drunk on the spot: restaurant, cafe, street food, canteen or mess, food delivery, single-serve snacks, ice cream, juice, chaas, a single can or glass of a soft drink",
        "groceries": "Items bought to take home: vegetables, milk, bread, eggs, sauces, pickles, and packaged snacks, biscuits, chips, chocolates and multipack or large bottled drinks; quick-commerce grocery orders",
        **_SAME_IN_V1_V2,
    },
}

DEFAULT_DEFINITIONS = "v2"

# Dict order matters for v0/v1/v2 only in that the SDK receives it as given.
# Keep the same nine names in every version.
CATEGORY_NAMES: tuple[str, ...] = tuple(DEFINITIONS["v2"])
assert all(tuple(sorted(v)) == tuple(sorted(CATEGORY_NAMES)) for v in DEFINITIONS.values()), \
    "every definitions version must contain the same category names"


def get_definitions(version: str) -> dict[str, str]:
    try:
        return DEFINITIONS[version]
    except KeyError:
        raise ValueError(f"Unknown definitions version {version!r}; choose from {sorted(DEFINITIONS)}") from None
