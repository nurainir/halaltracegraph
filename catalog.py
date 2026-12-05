"""Synthetic catalog for HalalTrace Graph: 50 products, every ingredient has a supplier.

ALL DATA IS SYNTHETIC (certificate numbers start with SYN-). Not real companies or certificates.

Design rules enforced by validate_catalog():
  * every ingredient has a supplier
  * sugar, salt, flour (and other starches) and processed seasonings are critical AND their
    supplier holds a halal certificate that is valid on the reference date
  * every chicken ingredient comes from a poultry slaughterhouse (RPU) and every beef ingredient
    from an abattoir (RPH), each holding a valid halal certificate
"""
from __future__ import annotations

from datetime import datetime, timezone

AS_OF = "2026-12-04"

ORIGINS = [
    {"name": "plant", "risk": "low"},
    {"name": "microbial", "risk": "low"},
    {"name": "synthetic", "risk": "low"},
    {"name": "mineral", "risk": "low"},
    {"name": "seafood", "risk": "low"},
    {"name": "bovine", "risk": "needs_halal_slaughter"},
    {"name": "beef", "risk": "needs_halal_slaughter"},
    {"name": "chicken", "risk": "needs_halal_slaughter"},
    {"name": "poultry", "risk": "needs_halal_slaughter"},
    {"name": "insect", "risk": "doubtful"},
    {"name": "pork", "risk": "haram"},
]
ANIMAL_ORIGINS = {"bovine", "beef", "chicken", "poultry", "insect", "pork"}
# meat origin -> required supplier kind
MEAT_SOURCE = {"beef": "abattoir", "chicken": "poultry_slaughterhouse"}
KIND_LABEL = {"abattoir": "Abattoir (RPH)", "poultry_slaughterhouse": "Poultry slaughterhouse (RPU)",
              "ingredient": "Ingredient supplier"}

# (supplier, kind, facility, cert_no, issuer, valid_until)   cert_no None = no certificate
SUPPLY_CHAIN = [
    ("Prima Sugar Refinery", "ingredient", "Sugar Mill, Lampung", "SYN-HAL-0101", "BPJPH", "2027-05-10"),
    ("Nusantara Salt Works", "ingredient", "Salt Plant, Madura", "SYN-HAL-0102", "BPJPH", "2027-02-18"),
    ("Golden Wheat Milling", "ingredient", "Flour Mill, Cilegon", "SYN-HAL-0103", "BPJPH", "2027-04-22"),
    ("Bumbu Rasa Seasonings", "ingredient", "Seasoning Plant, Sidoarjo", "SYN-HAL-0104", "BPJPH", "2027-07-12"),
    ("Agro Palm Lestari", "ingredient", "Palm Refinery, Dumai", "SYN-HAL-0105", "BPJPH", "2027-03-01"),
    ("Fresh Dairy Raya", "ingredient", "Dairy Plant, Pasuruan", "SYN-HAL-0106", "BPJPH", "2027-01-20"),
    ("Aroma Cipta Flavors", "ingredient", "Flavour Lab, Tangerang", "SYN-HAL-0107", "BPJPH", "2027-06-30"),
    ("BioEnzyme Asia", "ingredient", "BioPlant, Singapore", "SYN-HAL-0108", "Foreign body (recognised)", "2026-12-20"),  # expires soon
    ("Gelindo Prima", "ingredient", "Gelatin Plant, Cikarang", "SYN-HAL-0109", "BPJPH", "2026-10-31"),  # EXPIRED
    ("Emulsi Nusantara", "ingredient", "Emulsifier Plant, Bekasi", "SYN-HAL-0110", "BPJPH", "2027-08-15"),
    ("Cocoa Delta", "ingredient", "Cocoa Processing, Makassar", "SYN-HAL-0111", "BPJPH", "2027-09-30"),
    ("Fruitgel Hydrocolloids", "ingredient", "Extraction Plant, Semarang", "SYN-HAL-0112", "BPJPH", "2027-05-25"),
    ("Leaven Labs", "ingredient", "Fermentation Plant, Bandung", "SYN-HAL-0113", "BPJPH", "2027-02-02"),
    ("Kedelai Mas Foods", "ingredient", "Soy Processing, Malang", "SYN-HAL-0114", "BPJPH", "2027-10-05"),
    ("Rempah Nusantara Spice Co.", "ingredient", "Spice Plant, Surabaya", "SYN-HAL-0115", "BPJPH", "2027-08-30"),
    ("Sunrise Layer Farm", "ingredient", "Egg Farm, Blitar", "SYN-HAL-0116", "BPJPH", "2027-03-27"),
    ("Samudra Seafood Processing", "ingredient", "Cold Chain Plant, Muara Baru", "SYN-HAL-0117", "BPJPH", "2027-06-18"),
    ("Highland Tea Estate", "ingredient", "Tea Factory, Puncak", "SYN-HAL-0118", "BPJPH", "2027-04-04"),
    # suppliers without a certificate (allowed only for non-critical plant ingredients)
    ("Segar Tani Produce", "ingredient", "Collection Hub, Batu", None, None, None),
    ("Padi Makmur Rice Mill", "ingredient", "Rice Mill, Karawang", None, None, None),
    ("Asian Condiments Import", "ingredient", "Import Warehouse, Tanjung Perak", None, None, None),
    ("Imported Fat Trading", "ingredient", "Fat Warehouse, Tanjung Priok", None, None, None),
    # slaughterhouses: all certified
    ("Cakra Beef Abattoir", "abattoir", "RPH Cakung, Jakarta", "SYN-HAL-0201", "BPJPH", "2027-03-15"),
    ("Surya Abattoir", "abattoir", "RPH Pegirian, Surabaya", "SYN-HAL-0202", "BPJPH", "2027-06-01"),
    ("Borneo Cattle Abattoir", "abattoir", "RPH Banjarmasin", "SYN-HAL-0203", "BPJPH", "2026-12-22"),  # expires soon
    ("Mitra Poultry Slaughterhouse", "poultry_slaughterhouse", "RPU Sidoarjo", "SYN-HAL-0204", "BPJPH", "2027-04-10"),
    ("Banyuwangi Poultry Processing", "poultry_slaughterhouse", "RPU Banyuwangi", "SYN-HAL-0205", "BPJPH", "2027-09-09"),
]
SCENARIO_CERTS = {"enzyme": "SYN-HAL-0108", "poultry": "SYN-HAL-0204"}

# key, name, aliases (incl. Indonesian label terms), critical, origin, supplier, derived_from
INGREDIENTS = [
    # staples: critical, certified
    ("sugar", "Sugar", "sucrose white sugar gula pasir", True, "plant", "Prima Sugar Refinery", None),
    ("brown-sugar", "Brown sugar", "palm sugar muscovado gula merah", True, "plant", "Prima Sugar Refinery", None),
    ("salt", "Salt", "sodium chloride iodized salt garam", True, "mineral", "Nusantara Salt Works", None),
    ("flour", "Wheat flour", "all purpose flour tepung terigu", True, "plant", "Golden Wheat Milling", None),
    ("rice-flour", "Rice flour", "tepung beras", True, "plant", "Golden Wheat Milling", None),
    ("tapioca", "Tapioca starch", "cassava starch tepung tapioka", True, "plant", "Golden Wheat Milling", None),
    # processed seasonings: critical, certified
    ("noodle-seasoning", "Instant noodle seasoning", "flavour sachet bumbu mi instan", True, "plant", "Bumbu Rasa Seasonings", None),
    ("soto-mix", "Soto seasoning mix", "turmeric lemongrass broth spice blend bumbu soto", True, "plant", "Bumbu Rasa Seasonings", None),
    ("rendang-paste", "Rendang spice paste", "bumbu rendang", True, "plant", "Bumbu Rasa Seasonings", None),
    ("curry-paste", "Curry paste", "bumbu kari", True, "plant", "Bumbu Rasa Seasonings", None),
    ("fried-coating", "Seasoned breading mix", "crispy coating tepung bumbu", True, "plant", "Bumbu Rasa Seasonings", None),
    ("chili-sauce", "Chili sauce", "sambal saus cabai", True, "plant", "Bumbu Rasa Seasonings", None),
    # fresh produce and spices
    ("garlic", "Garlic", "bawang putih", False, "plant", "Rempah Nusantara Spice Co.", None),
    ("shallot", "Shallot", "bawang merah", False, "plant", "Rempah Nusantara Spice Co.", None),
    ("chili", "Fresh chili", "cabai", False, "plant", "Rempah Nusantara Spice Co.", None),
    ("pepper", "Black pepper", "lada hitam", False, "plant", "Rempah Nusantara Spice Co.", None),
    ("coconut-milk", "Coconut milk", "santan", False, "plant", "Rempah Nusantara Spice Co.", None),
    ("potato", "Potato", "kentang", False, "plant", "Segar Tani Produce", None),
    ("cabbage", "Cabbage", "kol", False, "plant", "Segar Tani Produce", None),
    ("carrot", "Carrot", "wortel", False, "plant", "Segar Tani Produce", None),
    ("tomato", "Tomato", "tomat", False, "plant", "Segar Tani Produce", None),
    ("rice", "Rice", "beras nasi", False, "plant", "Padi Makmur Rice Mill", None),
    # oils and fats
    ("palm-oil", "Palm oil", "cpo minyak sawit", False, "plant", "Agro Palm Lestari", None),
    ("shortening", "Vegetable shortening", "mentega putih", True, "plant", "Agro Palm Lestari", None),
    ("margarine", "Margarine", "margarin", True, "plant", "Agro Palm Lestari", None),
    ("lecithin", "Soy lecithin", "E322 emulsifier soy lecithin lesitin kedelai", True, "plant", "Agro Palm Lestari", None),
    # dairy and egg
    ("milk-powder", "Milk powder", "skim milk powder susu bubuk", True, "bovine", "Fresh Dairy Raya", None),
    ("whey", "Whey protein", "whey protein concentrate protein susu", True, "bovine", "Fresh Dairy Raya", "milk-powder"),
    ("cheese-base", "Processed cheese base", "cheese curd keju olahan", True, "bovine", "Fresh Dairy Raya", "milk-powder"),
    ("butter", "Butter", "mentega", True, "bovine", "Fresh Dairy Raya", None),
    ("rennet", "Microbial rennet", "chymosin cheese enzyme enzim pengental keju", True, "microbial", "BioEnzyme Asia", None),
    ("egg", "Chicken egg", "telur ayam", False, "poultry", "Sunrise Layer Farm", None),
    # flavours, colours, additives
    ("vanilla", "Vanilla flavour", "vanilla flavouring ethanol solvent perisa vanila", True, "synthetic", "Aroma Cipta Flavors", None),
    ("strawberry-flavour", "Strawberry flavour", "perisa stroberi", True, "synthetic", "Aroma Cipta Flavors", None),
    ("caramel-colour", "Caramel colour", "pewarna karamel E150", True, "synthetic", "Aroma Cipta Flavors", None),
    ("carmine", "Carmine colour", "E120 cochineal red colour pewarna karmin", True, "insect", "Aroma Cipta Flavors", None),
    ("natural-flavour", "Natural flavour blend", "unspecified natural flavouring perisa alami", True, None, "Aroma Cipta Flavors", None),
    ("e471", "Emulsifier E471", "mono and diglycerides of fatty acids mono dan digliserida asam lemak", True, None, "Emulsi Nusantara", None),
    ("cocoa-powder", "Cocoa powder", "kakao bubuk", True, "plant", "Cocoa Delta", None),
    ("dark-chocolate", "Dark chocolate", "cokelat hitam couverture", True, "plant", "Cocoa Delta", None),
    ("gelatin", "Bovine gelatin", "gelling agent gelatin sapi", True, "bovine", "Gelindo Prima", None),
    ("pectin", "Pectin", "fruit gelling agent pektin", True, "plant", "Fruitgel Hydrocolloids", None),
    ("agar", "Agar-agar", "seaweed gel agar", True, "plant", "Fruitgel Hydrocolloids", None),
    ("l-cysteine", "L-cysteine", "E920 dough conditioner l-sistein pelembut adonan", True, "poultry", "BioEnzyme Asia", None),
    ("yeast", "Baker's yeast", "ragi roti", True, "microbial", "Leaven Labs", None),
    ("baking-powder", "Baking powder", "pengembang kue", True, "mineral", "Leaven Labs", None),
    ("soy-sauce", "Soy sauce", "kecap asin", True, "plant", "Kedelai Mas Foods", None),
    ("tempeh", "Tempeh", "tempe", False, "plant", "Kedelai Mas Foods", None),
    ("peanuts", "Peanuts", "kacang tanah", False, "plant", "Kedelai Mas Foods", None),
    ("mirin", "Cooking wine (mirin)", "rice wine alcohol seasoning", True, "microbial", "Asian Condiments Import", None),
    ("tuna", "Tuna", "ikan tuna", False, "seafood", "Samudra Seafood Processing", None),
    ("shrimp", "Shrimp", "udang", False, "seafood", "Samudra Seafood Processing", None),
    ("black-tea", "Black tea", "teh hitam", False, "plant", "Highland Tea Estate", None),
    # pork
    ("lard", "Pork lard", "shortening lemak babi", True, "pork", "Imported Fat Trading", None),
    ("pork-gelatin", "Pork gelatin", "gelatin babi", True, "pork", "Imported Fat Trading", None),
    # meat: chicken from poultry slaughterhouses (RPU), beef from abattoirs (RPH)
    ("chicken-breast", "Chicken breast", "daging ayam dada", True, "chicken", "Mitra Poultry Slaughterhouse", None),
    ("chicken-wings", "Chicken wings", "sayap ayam", True, "chicken", "Mitra Poultry Slaughterhouse", None),
    ("chicken-thigh", "Chicken thigh", "paha ayam", True, "chicken", "Banyuwangi Poultry Processing", None),
    ("chicken-minced", "Minced chicken", "ayam giling", True, "chicken", "Banyuwangi Poultry Processing", None),
    ("beef-sirloin", "Beef sirloin", "daging sapi has luar", True, "beef", "Cakra Beef Abattoir", None),
    ("beef-brisket", "Beef brisket", "daging sapi sandung lamur", True, "beef", "Cakra Beef Abattoir", None),
    ("beef-minced", "Minced beef", "sapi giling", True, "beef", "Surya Abattoir", None),
    ("beef-shank", "Beef shank", "daging sapi sengkel", True, "beef", "Borneo Cattle Abattoir", None),
]

PRODUCTS = {
    # noodles
    "Spicy Instant Noodles": ["flour", "palm-oil", "salt", "noodle-seasoning", "chili-sauce", "cabbage"],
    "Chicken Soto Instant Noodles": ["flour", "palm-oil", "salt", "soto-mix", "chicken-minced"],
    "Beef Rendang Instant Noodles": ["flour", "palm-oil", "salt", "rendang-paste", "beef-minced"],
    "Curry Noodle Cup": ["flour", "palm-oil", "salt", "curry-paste", "shrimp"],
    "Egg Noodles Pack": ["flour", "egg", "salt", "tapioca"],
    # biscuits and bakery
    "Chocolate Wafer X": ["flour", "sugar", "palm-oil", "lecithin", "e471", "vanilla", "milk-powder"],
    "Cream Sandwich Biscuit": ["flour", "sugar", "shortening", "lecithin", "vanilla", "l-cysteine", "milk-powder"],
    "Butter Cookies": ["flour", "sugar", "butter", "egg", "vanilla", "baking-powder"],
    "Chocolate Chip Cookies": ["flour", "brown-sugar", "butter", "egg", "dark-chocolate", "baking-powder"],
    "Iced Milk Tea": ["black-tea", "milk-powder", "sugar"],
    "Soft White Bread": ["flour", "sugar", "yeast", "margarine", "milk-powder", "salt", "l-cysteine"],
    "Milk Bun": ["flour", "sugar", "yeast", "butter", "milk-powder", "egg"],
    "Chocolate Sponge Cake": ["flour", "sugar", "egg", "cocoa-powder", "margarine", "baking-powder", "e471"],
    "Cheesecake Slice": ["flour", "sugar", "cheese-base", "butter", "egg", "vanilla"],
    "Tempeh Chips": ["tempeh", "rice-flour", "tapioca", "palm-oil", "salt", "garlic"],
    # confectionery
    "Fruit Jelly Candy": ["sugar", "gelatin", "carmine", "strawberry-flavour"],
    "Strawberry Gummy Bears": ["sugar", "gelatin", "carmine", "strawberry-flavour"],
    "Vegan Fruit Gummies": ["sugar", "pectin", "strawberry-flavour", "caramel-colour"],
    "Milk Chocolate Bar": ["sugar", "cocoa-powder", "milk-powder", "lecithin", "vanilla"],
    "Dark Chocolate Bar": ["sugar", "dark-chocolate", "lecithin", "vanilla"],
    "Hard Candy Mix": ["sugar", "strawberry-flavour", "natural-flavour"],
    "Agar Pudding Cup": ["sugar", "agar", "milk-powder", "vanilla"],
    # dairy and frozen
    "Strawberry Ice Cream": ["milk-powder", "sugar", "gelatin", "carmine", "vanilla"],
    "Vanilla Ice Cream": ["milk-powder", "sugar", "butter", "lecithin", "vanilla"],
    "Sliced Cheese": ["milk-powder", "whey", "rennet", "salt"],
    "Processed Cheese Spread": ["cheese-base", "butter", "salt", "e471"],
    "UHT Chocolate Milk": ["milk-powder", "sugar", "cocoa-powder", "lecithin"],
    "Strawberry Yogurt Drink": ["milk-powder", "sugar", "strawberry-flavour", "pectin"],
    # sauces
    "Sweet Soy Sauce": ["soy-sauce", "brown-sugar", "salt"],
    "Chili Sauce Bottle": ["chili", "sugar", "salt", "garlic", "tapioca"],
    "Teriyaki Glaze": ["soy-sauce", "mirin", "sugar"],
    "Peanut Satay Sauce": ["peanuts", "brown-sugar", "salt", "garlic", "coconut-milk", "soy-sauce"],
    # chicken
    "Frozen Chicken Nuggets": ["chicken-breast", "flour", "fried-coating", "salt", "palm-oil", "egg"],
    "Crispy Chicken Wings": ["chicken-wings", "fried-coating", "salt", "palm-oil"],
    "Chicken Karaage Bites": ["chicken-thigh", "fried-coating", "soy-sauce", "garlic", "tapioca"],
    "Chicken Soup Can": ["chicken-thigh", "carrot", "potato", "salt", "pepper", "shallot"],
    "Chicken Congee Cup": ["rice", "chicken-minced", "salt", "garlic", "shallot"],
    "Chicken Curry Ready Meal": ["chicken-thigh", "curry-paste", "coconut-milk", "potato", "palm-oil"],
    "Chicken Sausage": ["chicken-minced", "tapioca", "salt", "pepper", "garlic", "palm-oil"],
    "Chicken Satay Skewers": ["chicken-breast", "peanuts", "brown-sugar", "soy-sauce", "salt"],
    # beef
    "Beef Rendang Ready Meal": ["beef-brisket", "rendang-paste", "coconut-milk", "salt"],
    "Beef Meatballs": ["beef-minced", "tapioca", "salt", "garlic", "pepper", "flour"],
    "Beef Soto Can": ["beef-shank", "soto-mix", "potato", "salt", "shallot"],
    "Beef Burger Patty": ["beef-minced", "salt", "pepper", "shallot", "flour"],
    "Frozen Beef Steak": ["beef-sirloin", "salt", "pepper", "garlic", "palm-oil"],
    "Beef Sausage": ["beef-minced", "tapioca", "salt", "pepper", "shallot"],
    "Beef Curry Ready Meal": ["beef-shank", "curry-paste", "coconut-milk", "potato"],
    # others
    "Tuna Chili Can": ["tuna", "chili", "tomato", "garlic", "palm-oil", "salt"],
    "Imported Pork Pie": ["flour", "sugar", "lard"],
    "Pork Gelatin Marshmallow": ["sugar", "pork-gelatin", "vanilla"],
}

STAPLE_KEYS = {"sugar", "brown-sugar", "salt", "flour", "rice-flour", "tapioca",
               "noodle-seasoning", "soto-mix", "rendang-paste", "curry-paste", "fried-coating", "chili-sauce"}


def to_ms(date_str: str) -> int:
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def validate_catalog() -> dict:
    """Raise AssertionError if the catalog breaks the design rules. Returns summary counts."""
    sup = {s[0]: s for s in SUPPLY_CHAIN}
    ing = {i[0]: i for i in INGREDIENTS}
    as_of = to_ms(AS_OF)
    assert len(PRODUCTS) == 50, f"need 50 products, have {len(PRODUCTS)}"
    assert len(ing) == len(INGREDIENTS), "duplicate ingredient keys"
    assert len(sup) == len(SUPPLY_CHAIN), "duplicate supplier names"
    for p, keys in PRODUCTS.items():
        assert keys, p
        for k in keys:
            assert k in ing, f"{p}: unknown ingredient {k}"
    used = {k for keys in PRODUCTS.values() for k in keys}
    assert used == set(ing), f"unused ingredients: {set(ing) - used}"
    for key, name, _a, crit, origin, s, parent in INGREDIENTS:
        assert s in sup, f"{key}: unknown supplier {s}"  # every ingredient has a supplier
        if parent:
            assert parent in ing, f"{key}: unknown parent {parent}"
        _, kind, _fac, cert, _iss, until = sup[s]
        if key in STAPLE_KEYS:
            assert crit, f"{key}: staples must be critical"
            assert cert and to_ms(until) > as_of, f"{key}: staple supplier needs a valid halal certificate"
        if origin in MEAT_SOURCE:
            assert kind == MEAT_SOURCE[origin], f"{key}: {origin} must come from {MEAT_SOURCE[origin]}"
            assert cert and to_ms(until) > as_of, f"{key}: slaughterhouse needs a valid halal certificate"
    return {"products": len(PRODUCTS), "ingredients": len(ing), "suppliers": len(sup)}


if __name__ == "__main__":
    print(validate_catalog())
