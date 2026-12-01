"""Pull facts out of label text. If something is unclear, report "Not found"."""
import difflib
import re
from dataclasses import dataclass, field

from .allergens import ALLERGENS, EXCLUSIONS

NOT_FOUND = "Not found"
REMINDER = (
    "Always check the physical label before eating. This tool can miss or "
    "misread words, and it cannot tell you that a food is safe."
)
# Scores from the text reader (RapidOCR). Good photos usually score 97 or more.
LOW_CONFIDENCE = 92  # below this the text counts as hard to read
CLEAR_CONFIDENCE = 96  # text read this well overrides the blur check

# Levels per 100 g (food) or 100 ml (drink), based on the UK front-of-pack
# traffic-light guidance: (low if at or below, high if above), in grams.
LIMITS = {
    "food": {"Sugar": (5, 22.5), "Fat": (3, 17.5), "Saturated fat": (1.5, 5),
             "Salt": (0.3, 1.5)},
    "drink": {"Sugar": (2.5, 11.25), "Fat": (1.5, 8.75), "Saturated fat": (0.75, 2.5),
              "Salt": (0.3, 0.75)},
}


@dataclass
class Nutrient:
    name: str
    value: str = NOT_FOUND  # as printed, for example "12.5 g"
    grams: float = None
    less_than: bool = False
    note: str = ""


@dataclass
class Match:
    allergen: str
    word: str  # the words as they appear in the text
    start: int
    end: int
    kind: str  # "listed", "may contain", "free-from claim" or "possible"


@dataclass
class Report:
    ingredients: list = field(default_factory=list)
    heading_seen: bool = False  # was the word "Ingredients" read?
    allergen_statements: list = field(default_factory=list)
    nutrients: dict = field(default_factory=dict)
    basis: str = NOT_FOUND  # "per 100 g", "per 100 ml" or Not found
    expiry: str = NOT_FOUND
    matches: list = field(default_factory=list)
    watched: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # reasons to rescan


# ---------------------------------------------------------------- ingredients
# Allows common misreadings, such as "INGREDlENTS" or a missing first letter.
_INGREDIENTS_HEADER = re.compile(
    r"(?<![A-Za-z])[il1|!]?ngr[e3c]d[i1l|!]?[e3]?n[tf]s?(?![A-Za-z])\s*[:;.\-]?", re.I
)
_SECTION_END = re.compile(
    r"\b(?:nutrition(?:al)?\s+(?:information|facts|values?)|typical values|"
    r"allergy advice|allergen (?:advice|information)|allergens?\s*:|may contain|"
    r"storage|store (?:in|below)|best before|use by|expiry|exp\.? date|"
    r"manufactured|mfd\b|mfg\b|packed (?:by|on)|marketed by|net (?:wt|weight|qty|quantity)|"
    r"directions|how to use|serving suggestion|per\s*100\s*(?:g|ml)\b)"
    # A nutrition line without a heading, such as "Fat 21 g".
    r"|^[ \t]*(?:energy|total fat|fat|sugars?|salt|sodium)\b[^,\n]*?\d\s*(?:mg|gm?|kj|kcal)\b"
    # "Contains: milk" ends the list, but "contains 2% or less of" does not.
    r"|(?:^|(?<=\.))[ \t]*contains\b(?!\s*(?:\d|less))",
    re.I | re.M,
)


_FOOD_WORDS = re.compile(
    r"\b(?:sugar|salt|flour|oil|water|milk|powder|flavou?r\w*|starch|syrup|acid|emulsifier)\b",
    re.I,
)


def has_ingredients_heading(text):
    return bool(_INGREDIENTS_HEADER.search(text))


def _list_without_heading(text):
    """Some packs print 'Ingredients' sideways or leave it out. Find where a
    comma-separated list of foods begins, or return an empty string."""
    lines = text.splitlines()
    for number, line in enumerate(lines):
        if line.count(",") < 2 or not _FOOD_WORDS.search(line):
            continue
        # Include the lines just above that belong to it, but not a CAPITALS title.
        while (number and lines[number - 1].strip() and not lines[number - 1].isupper()
               and not lines[number - 1].rstrip().endswith(".")):
            number -= 1
        return "\n".join(lines[number:])
    return ""


def find_ingredients(text):
    """Return (list of ingredients, looks_complete)."""
    header = _INGREDIENTS_HEADER.search(text)
    section = text[header.end():] if header else _list_without_heading(text)
    section = section.lstrip()
    if not section:
        return [], False
    end = _SECTION_END.search(section, 1)
    if end:
        section = section[:end.start()]
    # A blank line after a full stop also ends the list.
    section = re.split(r"(?<=\.)[ \t]*\n[ \t]*\n", section)[0]
    section = re.sub(r"(\w)-\n(\w)", r"\1\2", section)  # re-join split words
    section = " ".join(section.split())
    if not section:
        return [], False
    # Complete if it ends with a full stop, or another heading follows it.
    # (Many labels have no full stop, or the reader misses it.)
    complete = ((section.endswith(".") or (end is not None and not section.endswith(",")))
                and section.count("(") == section.count(")"))

    # Split on commas, but not on commas inside brackets or numbers (1,5).
    items, current, depth = [], "", 0
    for index, char in enumerate(section):
        depth += char in "(["
        depth -= char in ")]"
        decimal = (char == "," and 0 < index < len(section) - 1
                   and section[index - 1].isdigit() and section[index + 1].isdigit())
        if char in ",;" and depth <= 0 and not decimal:
            items.append(current)
            current = ""
        else:
            current += char
    items.append(current)
    items = [item.strip(" .") for item in items if item.strip(" .")]
    # Without a heading, ask for stronger evidence that this really is the list.
    if not header and (len(items) < 5 or len(_FOOD_WORDS.findall(section)) < 3):
        return [], False
    return items, complete


_STATEMENT = re.compile(
    r"\b(?:may contain|allergy advice|allergen (?:advice|information)|allergens?\s*:|"
    r"(?:made|produced|packed|processed) (?:in|on) (?:a |the )?(?:facility|factory|line|"
    r"equipment|premises)|contains\s*:)[^.]*"
    r"|(?:^|(?<=\.))[ \t]*contains\b(?!\s*(?:\d|less))[^.]*",
    re.I | re.M,
)


def find_allergen_statements(text):
    statements, last_end = [], -1
    for found in _STATEMENT.finditer(text):
        statement = " ".join(found.group().split())
        if statement and found.start() >= last_end:
            statements.append(statement)
            last_end = found.end()
    return statements


# ------------------------------------------------------------------ nutrition
_LABELS = {
    "Sugar": r"(?:of which[\s:]+)?(?:total\s+)?sugars?",
    "Salt": r"salt",
    "Sodium": r"sodium",
    "Fat": r"(?:total\s+fat|fat(?:,?\s*total)?)",
    "Saturated fat": r"(?:of which\s+)?(?:saturates|saturated(?:\s+fat(?:ty\s+acids)?)?|sat\.?\s*fat)",
}


def find_nutrient(text, name):
    """Find an amount that sits right after the nutrient name and has a unit."""
    pattern = re.compile(
        rf"^[\s\-–•*|]*{_LABELS[name]}\b"
        # The unit may be in brackets, in its own column, or after the number.
        r"[\s:|\-–.]*(?:\(\s*(?P<label_unit>mg|gm?)\s*\)|(?P<column_unit>mg|gm?)\b)?"
        r"[\s:|\-–.]*"
        r"(?P<less><|less than\s*)?\s*(?P<number>\d+(?:[.,]\d+)?)(?![.,]?\d)"
        r"\s*(?P<unit>mg\b|gm?\b)?",
        re.I,
    )
    # Some labels put several values on one line, separated by commas.
    separators = r";\s|\|\s+(?=[A-Za-z]{3})|,\s(?=[A-Za-z])"
    pieces = [p for line in text.splitlines() for p in re.split(separators, line)]
    found = []
    for piece in pieces:
        hit = pattern.search(piece.strip())
        if not hit:
            continue
        unit = (hit["unit"] or hit["label_unit"] or hit["column_unit"] or "").lower()
        unit = "g" if unit == "gm" else unit
        if not unit:
            continue  # "129" might be a misread "12 g", so do not guess
        number = float(hit["number"].replace(",", "."))
        grams = number / 1000 if unit == "mg" else number
        if grams > 100:
            continue  # impossible for one serving or 100 g: likely misread
        less = bool(hit["less"])
        printed = f"{'less than ' if less else ''}{hit['number']} {unit}"
        found.append(Nutrient(name, printed, grams, less))
    if not found:
        return Nutrient(name)
    if len({(item.grams, item.less_than) for item in found}) > 1:
        return Nutrient(name, note="Different values were read. Check the label.")
    return found[0]


_E_CODE = re.compile(r"^\s*(?:INS\s*)?E?\s?\d{3,4}[a-z]?(?:\s*-?\s*from\s+\w+)?\s*$", re.I)


def separate_ingredients(ingredients):
    """For display: give each ingredient its own entry, including those listed
    inside brackets. E-numbers stay with the ingredient they describe.

    Misread labels often lose a bracket, so brackets are not required to match.
    """
    output = []
    for item in ingredients:
        # Cut at commas and brackets, keeping what was used to cut.
        parts = re.split(r"([,;()\[\]{}])", item)
        for index in range(0, len(parts), 2):
            piece = re.sub(r"^\s*(?:and|&)\s+", "", parts[index], flags=re.I)
            piece = piece.strip(" .!|'\"*:-")
            if not re.search(r"[A-Za-z0-9]", piece):
                continue
            if output and (_E_CODE.match(piece) or re.fullmatch(r"[\d.]+\s*%", piece)):
                if output[-1].endswith(")"):  # a second code or amount
                    output[-1] = f"{output[-1][:-1]}, {piece})"
                else:
                    output[-1] = f"{output[-1]} ({piece})"
            else:
                output.append(piece)
    return output


# Ingredient words that show where sugar, salt or fat come from.
_SOURCES = {
    "Sugar": r"(?<!no added )\b(?:(?:[a-z]+ )?syrup|sugar(?![\s\-]*(?:free|snap))|glucose|"
             r"fructose|dextrose|sucrose|honey|jaggery|molasses)\b",
    "Fat": r"\b(?:(?:[a-z]+[ \-])?oil|butter(?!nut| beans?)|ghee|margarine|lard|shortening|"
           r"cream(?! of tartar)|cr[eè]me fraiche|mascarpone|cheddar|cheese|"
           r"(?:[a-z]+ )?fat(?![\s\-]*free))\b",
    "Saturated fat": r"\b(?:palm(?: kernel)? (?:oil|fat)|palmolein|coconut oil|"
                     r"butter(?!nut| beans?)|ghee|lard|cream(?! of tartar)|cr[eè]me fraiche|"
                     r"mascarpone|cheddar|cheese|hydrogenated(?: [a-z]+)? (?:oil|fat))\b",
    "Salt": r"\b(?:(?:sea |rock |iodi[sz]ed )?salt)\b",
}


def find_sources(ingredients):
    """For each nutrient: (ingredient words, position of the first one in the list).

    This shows what is listed. It says nothing about how much there is.
    """
    sources = {}
    for name, pattern in _SOURCES.items():
        words, first = [], None
        for position, item in enumerate(ingredients, 1):
            for hit in re.finditer(pattern, item, re.I):
                first = first or position
                if hit.group().lower() not in words:
                    words.append(hit.group().lower())
        if words:
            sources[name] = (words, first)
    return sources


def find_basis(text):
    """Say 'per 100 g' only if that is clearly the first column of the table."""
    per_100 = re.search(r"(?:\bper|/)\s*100\s*(g|ml)(?:ms?)?\b", text, re.I)
    if not per_100:
        return NOT_FOUND
    serving = re.search(r"\bper\s*(?:serving|serve|portion|pack)\b|\bserving size\b", text, re.I)
    if serving and serving.start() < per_100.start():
        return NOT_FOUND
    return f"per 100 {per_100.group(1).lower()}"


def rate(nutrient, is_drink):
    """'High', 'Medium', 'Low' or '' if it cannot be rated."""
    limits = LIMITS["drink" if is_drink else "food"].get(nutrient.name)
    if limits is None or nutrient.grams is None:
        return ""
    low, high = limits
    if nutrient.less_than:
        return "Low" if nutrient.grams <= low else ""
    if nutrient.grams > high:
        return "High"
    return "Low" if nutrient.grams <= low else "Medium"


# --------------------------------------------------------------------- expiry
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DATE = (
    r"(?:\d{4}[./\-]\d{1,2}[./\-]\d{1,2}"
    r"|\d{1,2}[./\-]\d{1,2}[./\-](?:\d{4}|\d{2})"
    rf"|(?:\d{{1,2}}[\s./\-]*)?\b{_MONTH}[\s./\-,]*(?:\d{{4}}|\d{{2}})"
    r"|\d{1,2}[./\-](?:\d{4}|\d{2}))(?!\d)"
)
_EXPIRY_WORDS = (
    r"\b(?:expiry(?:\s*date)?|expiration(?:\s*date)?|expires(?:\s*on)?|"
    r"exp\.?(?:\s*date)?(?![a-z])|use\s*by|best\s*before(?:\s*end)?|bbe?\b)"
)


def find_expiry(text):
    """Return the wording as printed. Dates are not interpreted or compared."""
    dated = re.search(rf"({_EXPIRY_WORDS})[\s:.\-]*({_DATE})", text, re.I)
    if dated:
        return " ".join(dated.group().split())
    relative = re.search(
        r"\b(?:best\s*before|use\s*by|expiry)[\s:]*(?:within\s*)?\d+\s*(?:days?|weeks?|months?)"
        r"(?:\s*(?:from|of|after)\s*(?:the\s*)?(?:date\s*of\s*)?"
        r"(?:manufacture|manufacturing|packaging|packing|mfg|mfd))?",
        text, re.I,
    )
    return " ".join(relative.group().split()) if relative else NOT_FOUND


# ------------------------------------------------------------------ allergens
def _term_pattern(term):
    words = r"[\s\-]*".join(re.escape(word) for word in term.split())
    return rf"(?<![A-Za-z]){words}(?:es|s)?(?![A-Za-z])"


def _kind(text, start, end):
    """Look at the rest of the sentence to see how the word is being used."""
    before = re.split(r"[.!?\n]\s", text[max(0, start - 120):start])[-1].lower()
    after = text[end:end + 12].lower()
    # "free from milk", "free from: egg, soy and milk" (but nothing further away)
    claim = r"\bfree\s+(?:from|of)\s*:?\s*(?:[\w\-]+\s*(?:,|/|&|\band\b|\bor\b)\s*)*$"
    if re.match(r"[\s\-]*free\b", after) or re.search(claim, before):
        return "free-from claim"
    if re.search(r"may (?:also )?contain|traces|also handles|(?:facility|factory|equipment)", before):
        return "may contain"
    return "listed"


def find_allergens(text, watched):
    matches = []
    for allergen in watched:
        # Blank out look-alike phrases (keeping positions the same).
        masked = text
        for phrase in EXCLUSIONS.get(allergen, []):
            masked = re.sub(_term_pattern(phrase), lambda m: "#" * len(m.group()), masked, flags=re.I)
        taken = []
        for term in sorted(ALLERGENS[allergen], key=len, reverse=True):
            for hit in re.finditer(_term_pattern(term), masked, re.I):
                if any(hit.start() < e and s < hit.end() for s, e in taken):
                    continue
                taken.append((hit.start(), hit.end()))
                matches.append(Match(allergen, text[hit.start():hit.end()], hit.start(),
                                     hit.end(), _kind(text, hit.start(), hit.end())))
        matches.extend(_near_matches(masked, allergen, taken))
    return sorted(matches, key=lambda m: m.start)


def _near_matches(text, allergen, taken):
    """Catch likely OCR mistakes such as 'mi1k' or 'peanuf'."""
    terms = [t for t in ALLERGENS[allergen] if " " not in t]
    long_terms = [t for t in terms if len(t) >= 5]
    results = []
    for hit in re.finditer(r"[A-Za-z0-9|]{3,}", text):
        word = hit.group().lower()
        if not re.search("[a-z]", word):
            continue
        if any(hit.start() < e and s < hit.end() for s, e in taken):
            continue
        repaired = word.translate(str.maketrans("01|5", "olls"))
        digit_one_as_i = word.translate(str.maketrans("01|5", "oiis"))
        close = any(v in terms or v.rstrip("s") in terms for v in (repaired, digit_one_as_i)
                    if v != word)
        if not close and len(word) >= 5:
            same_start = [t for t in long_terms if t[0] == word[0]]
            close = bool(difflib.get_close_matches(word.rstrip("s"), same_start, 1, 0.8))
        if close:
            results.append(Match(allergen, hit.group(), hit.start(), hit.end(), "possible"))
    return results


# ------------------------------------------------------------------- analysis
def analyse(text, watched, confidence=None, blurry=False):
    """confidence and blurry describe the photo; leave them out for typed text."""
    report = Report(watched=list(watched))
    report.ingredients, complete = find_ingredients(text)
    report.heading_seen = has_ingredients_heading(text)
    report.allergen_statements = find_allergen_statements(text)
    report.nutrients = {name: find_nutrient(text, name) for name in _LABELS}
    fat, saturated = report.nutrients["Fat"], report.nutrients["Saturated fat"]
    if fat.grams is not None and saturated.grams is not None and saturated.grams > fat.grams:
        # Impossible, so a number was misread (often a lost decimal point).
        for name in ("Fat", "Saturated fat"):
            report.nutrients[name] = Nutrient(name, note="The fat amounts do not add up. "
                                                         "Check the label.")
    report.basis = find_basis(text)
    report.expiry = find_expiry(text)
    report.matches = find_allergens(text, watched)

    if blurry and (confidence is None or confidence < CLEAR_CONFIDENCE):
        report.problems.append("The photo looks blurry.")
    if confidence is not None and confidence < LOW_CONFIDENCE:
        report.problems.append("The text was hard to read.")
    if not text.strip():
        report.problems.append("No text was found.")
    elif not report.ingredients:
        report.problems.append("No ingredients list was found.")
    elif not complete:
        report.problems.append("The ingredients list may be cut off or incomplete.")
    return report


def explain(report, is_drink=False):
    """Simple English sentences, used on screen and for Read aloud."""
    lines = []
    if report.problems:
        lines.append("Please rescan the label. " + " ".join(report.problems)
                     + " These results may be incomplete.")

    if not report.watched:
        lines.append("You have not chosen any allergens to watch for.")
    for allergen in report.watched:
        found = [m for m in report.matches if m.allergen == allergen]
        if not found:
            lines.append(f"{allergen}: no matching words were found in the text that was read. "
                         "This does not mean the product is free from it.")
            continue
        for kind, wording in (
            ("listed", "found these words"),
            ("may contain", "the label warns it may be present"),
            ("possible", "possible match, the text may be misread"),
            ("free-from claim", "mentioned in a 'free from' claim, check it on the pack"),
        ):
            words = sorted({m.word.lower() for m in found if m.kind == kind})
            if words:
                lines.append(f"Warning. {allergen}: {wording}: {', '.join(words)}.")

    for name, nutrient in report.nutrients.items():
        if nutrient.grams is None:
            continue
        level = rate(nutrient, is_drink) if report.basis != NOT_FOUND else ""
        sentence = f"{name}: {nutrient.value}"
        if level:
            sentence += f" {report.basis}. This is {level.lower()}."
            if level == "High":
                sentence += " Eat or drink this less often, or have small amounts."
        else:
            sentence += "."
        lines.append(sentence)

    sodium, salt = report.nutrients["Sodium"], report.nutrients["Salt"]
    if salt.grams is None and sodium.grams is not None:
        about = round(sodium.grams * 2.5, 2)
        lines.append(f"Salt is not listed. Calculated from sodium, it is about {about} g.")
    if report.basis == NOT_FOUND and any(n.grams is not None for n in report.nutrients.values()):
        lines.append("It is not clear whether these amounts are per 100 grams, "
                     "so they are not rated high or low.")
    lines.append(REMINDER)
    return lines
