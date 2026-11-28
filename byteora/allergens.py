"""Allergen names and the other words that labels use for them.

Add words here if you see them on labels. This list can never be complete.
"""

ALLERGENS = {
    "Milk": [
        "milk", "milkfat", "buttermilk", "butter", "cream", "cheese", "yogurt",
        "yoghurt", "curd", "ghee", "paneer", "khoa", "malai", "dairy", "casein",
        "caseinate", "whey", "lactose", "lactalbumin", "lactoglobulin",
        "mascarpone", "creme fraiche", "crème fraiche", "cheddar", "mozzarella", "parmesan",
    ],
    "Peanut": [
        "peanut", "groundnut", "ground nut", "arachis", "monkey nut", "goober",
    ],
    "Tree nuts": [
        "tree nut", "nut", "almond", "cashew", "walnut", "pecan", "hazelnut",
        "filbert", "pistachio", "macadamia", "brazil nut", "pine nut",
        "chestnut", "praline", "marzipan", "gianduja",
    ],
    "Wheat / gluten": [
        "wheat", "gluten", "barley", "rye", "oat", "oatmeal", "spelt", "semolina",
        "durum", "farro", "kamut", "triticale", "malt", "malted", "couscous",
        "bulgur", "seitan", "maida", "atta", "rava", "sooji", "suji",
    ],
    "Soy": [
        "soy", "soya", "soybean", "soyabean", "tofu", "edamame", "miso",
        "tempeh", "tamari",
    ],
    "Egg": [
        "egg", "yolk", "albumin", "albumen", "ovalbumin", "ovomucoid",
        "lysozyme", "mayonnaise", "meringue",
    ],
    "Fish": [
        "fish", "anchovy", "anchovies", "cod", "salmon", "tuna", "sardine",
        "haddock", "pollock", "mackerel", "tilapia", "trout", "surimi",
        "isinglass", "worcestershire",
    ],
    "Shellfish": [
        "shellfish", "shrimp", "prawn", "crab", "lobster", "crayfish", "crawfish",
        "krill", "scampi", "mussel", "oyster", "clam", "scallop", "squid",
        "calamari", "octopus", "mollusc", "mollusk", "crustacean",
    ],
    "Sesame": [
        "sesame", "tahini", "tahina", "gingelly", "til oil", "benne", "halva",
        "gomasio",
    ],
}

# Phrases that contain an allergen word but mean something else.
EXCLUSIONS = {
    "Milk": [
        "coconut milk", "almond milk", "soy milk", "soya milk", "oat milk",
        "rice milk", "cocoa butter", "shea butter", "peanut butter",
        "cream of tartar",
    ],
    "Tree nuts": ["ground nut", "monkey nut", "water chestnut"],
    "Shellfish": ["oyster mushroom", "crab apple"],
}
