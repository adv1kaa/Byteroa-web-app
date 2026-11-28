"""A simple, general healthiness check. It does not look at allergies.

It uses whatever was read: sugar, fat, saturated fat, salt and the ingredients.
With gaps it still gives a verdict. "Healthier choice" needs either all four
amounts to be Low, or a short, complete ingredients list with no added sugar,
salt, fat or warning signs. It is general guidance, not medical advice.
The ingredient rules are simple rules of thumb, not an official standard.
"""
import re
from dataclasses import dataclass, field

from .analysis import NOT_FOUND, Nutrient, find_sources, rate

TOO_MANY_SIGNS = 3  # this many warning signs together means "Less healthy"
SHORT_LIST = 10

LESS_HEALTHY = "Less healthy"
MODERATE = "Okay in moderation"
HEALTHIER = "Healthier choice"

CHECKED = ("Sugar", "Fat", "Saturated fat", "Salt")
ADVICE = {
    LESS_HEALTHY: "Not a good everyday choice. Have it rarely, or in small amounts.",
    MODERATE: "Fine sometimes. Watch how much you have.",
    HEALTHIER: "It scores well on the points checked here.",
}
NOTHING_READ = ("No ingredients or nutrition amounts were read. Photograph that part "
                "of the pack, or correct the text and press Re-analyse.")
LIMITED = "This verdict is based on limited information and could change."
DISCLAIMER = (
    "This is a general guide based only on the points listed. It is not medical "
    "advice, and your own needs may differ. Check the physical label."
)

# Any one of these means "Less healthy".
_MAJOR_SIGNS = (
    (r"(?<!non-)(?<!non )\bhydrogenated\b|\bshortening\b",
     "Contains hydrogenated fat or shortening, which may include trans fat."),
    # Not plain "nitrate": vitamins such as thiamin mononitrate are different.
    (r"\b(?:sodium|potassium)\s+nitri?a?te\b|\bE\s?(?:249|250|251|252)\b",
     "Contains nitrite or nitrate curing salts."),
)
_SUGARS = re.compile(
    r"\b(?:sugar|glucose|fructose|dextrose|sucrose|syrup|jaggery|honey|molasses)\b", re.I
)
# Ingredients that point to a more processed food.
_OTHER_SIGNS = (
    (r"\bflavou?r\s+enhancers?\b|\bmonosodium\s+glutamate\b|\bE\s?(?:621|627|631|635)\b",
     "Contains flavour enhancers."),
    (r"\bpreservatives?\b|\bsodium\s+benzoate\b|\bpotassium\s+sorbate\b",
     "Contains preservatives."),
    (r"\bcolou?r(?:s|ing)?\b", "Contains added colour."),
    (r"\bmaltodextrin\b", "Contains maltodextrin, a highly processed starch."),
    (r"\bpalm(?:olein|\s+(?:kernel\s+)?(?:oil|fat|olein))\b", "Contains palm oil."),
    (r"\bmaida\b|\brefined\s+(?:wheat\s+)?flour\b", "Contains refined flour."),
    (r"\bartificial\b|\bsynthetic\s+(?:food\s+)?colou?r|\baspartame\b|\bsucralose\b|"
     r"\bacesulfame\b|\bsaccharin\b", "Contains artificial additives or sweeteners."),
)


@dataclass
class Verdict:
    rating: str  # None only if there was nothing at all to judge
    reasons: list = field(default_factory=list)
    limited: bool = False


def assess(report, is_drink=False):
    bad, medium, good, missing = [], [], [], []
    nutrients = dict(report.nutrients)
    assumed = report.basis == NOT_FOUND
    per = f"per 100 {'ml' if is_drink else 'g'} (assumed)" if assumed else report.basis

    # Use sodium if salt is not listed.
    sodium = nutrients["Sodium"]
    if nutrients["Salt"].grams is None and sodium.grams is not None:
        nutrients["Salt"] = Nutrient("Salt", f"about {round(sodium.grams * 2.5, 2)} g "
                                     "(from sodium)", sodium.grams * 2.5, sodium.less_than)

    for name in CHECKED:
        nutrient = nutrients[name]
        level = rate(nutrient, is_drink)
        if not level:
            missing.append(name.lower())
            continue
        reason = f"{level} {name.lower()}: {nutrient.value} {per}."
        {"High": bad, "Medium": medium, "Low": good}[level].append(reason)

    ingredients = report.ingredients
    listed = ", ".join(ingredients)
    bad += [reason for pattern, reason in _MAJOR_SIGNS if re.search(pattern, listed, re.I)]
    # Ingredients are listed from the largest amount to the smallest.
    sugary = [bool(_SUGARS.search(item))
              and not re.search(r"sugar[\s\-]*free|no added", item, re.I)
              for item in ingredients[:3]]
    signs = [reason for pattern, reason in _OTHER_SIGNS if re.search(pattern, listed, re.I)]
    if sugary and sugary[0]:
        bad.append("Sugar or syrup is the first ingredient, so there is more of it than "
                   "anything else.")
    elif any(sugary):
        signs.insert(0, "A sugar or syrup is one of the first three ingredients.")
    if len(signs) >= TOO_MANY_SIGNS:
        bad.append(f"Several warning signs together ({len(signs)}).")
    medium += signs

    if not (bad or medium or good or ingredients):
        return Verdict(None)

    limited = bool(missing or report.problems or assumed)
    simple_list = (
        0 < len(ingredients) <= SHORT_LIST and report.heading_seen and not report.problems
        and len(missing) == len(CHECKED)  # no amounts at all to contradict the list
        and not find_sources(ingredients) and not _SUGARS.search(listed)
    )
    if bad:
        rating = LESS_HEALTHY
    elif medium:
        rating = MODERATE
    elif simple_list or not limited:
        rating = HEALTHIER
    else:
        rating = MODERATE  # not enough clear information for a good verdict

    reasons = bad + medium + good
    if rating == HEALTHIER and simple_list:
        reasons.append("A short list with no added sugar, salt or fat seen.")
    if not (bad or medium):
        reasons.append("No major warning signs were found in what was read.")
    if missing:
        reasons.append(f"Not checked: {', '.join(missing)}.")
    if assumed and len(missing) < len(CHECKED):
        reasons.append("The label amounts were not clearly per 100, so check this on the pack.")
    if report.problems:
        reasons.append("The text may be unclear or incomplete.")
    if ingredients and not report.heading_seen:
        reasons.append("The word “Ingredients” was not read, so check the start of the list.")
    return Verdict(rating, reasons, limited)


def spoken(verdict):
    """The verdict as one piece of text for Read aloud."""
    if verdict.rating is None:
        return f"Health check: {NOTHING_READ}"
    parts = [f"Health check: {verdict.rating}.", ADVICE[verdict.rating], *verdict.reasons]
    if verdict.limited:
        parts.append(LIMITED)
    return " ".join(parts + [DISCLAIMER])
