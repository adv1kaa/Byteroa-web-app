"""The shopping-receipt look. All label text is escaped before it is shown."""
from html import escape

from . import analysis, health

COLOURS = {health.LESS_HEALTHY: "var(--high)", health.MODERATE: "var(--medium)",
           health.HEALTHIER: "var(--low)", None: "var(--soft)"}
LEVELS = {"High": "var(--high)", "Medium": "var(--medium)", "Low": "var(--low)"}
CUT = '<hr class="r-cut">'
CHECK_LABEL = '<p class="r-center"><strong>ALWAYS CHECK THE PHYSICAL LABEL</strong></p></div>'


def _torn_edges(teeth=24, depth=9):
    """A clip-path that gives the paper a zig-zag top and bottom."""
    steps = [(i * 100 / (teeth * 2), i % 2) for i in range(teeth * 2 + 1)]
    top = [f"{x:.2f}% {0 if odd else depth}px" for x, odd in steps]
    bottom = [f"{x:.2f}% " + ("100%" if odd else f"calc(100% - {depth}px)")
              for x, odd in reversed(steps)]
    return f"polygon({', '.join(top + bottom)})"


# Fonts already on the device are used, so everything works offline.
STYLES = """
<style>
:root { --grey:#33383d; --paper:#fbf9ef; --ink:#1d1d1d; --cream:#f3f1ea; --soft:#5f665f;
  --mist:#c5c9cd; --yellow:#ffd84d; --high:#b3261e; --medium:#8a5700; --low:#1d6b43;
  --till:Consolas,"Cascadia Mono","Courier New",monospace; }
.stApp { background:var(--grey); }
[data-testid="stHeader"] { background:transparent; }
[data-testid="stMainBlockContainer"] { max-width:1180px; padding-top:4.75rem; }
/* Buttons: solid yellow, and dashed outlines */
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-secondary"] {
  min-height:54px; border-radius:0; }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primary"] p {
  color:var(--ink); font-weight:700; }
[data-testid="stBaseButton-secondary"] { background:transparent; border:2px dashed var(--cream); }
.stApp button p, .stApp label p { font-family:var(--till); }
/* Darker upload box and cream allergen chips, so they stand out from the page */
[data-testid="stFileUploaderDropzone"] { background:#1f2326; border:2px dashed var(--yellow);
  border-radius:0; }
[data-testid="stButtonGroup"] div:has(button) { flex-wrap:wrap !important;
  overflow:visible !important; row-gap:8px; }
.stApp button[data-variant="pills"] { background:var(--paper); border:2px solid var(--paper); }
.stApp button[data-variant="pills"] p { color:var(--ink); font-weight:700; }
.stApp button[data-variant="pills"]:hover { border-color:var(--yellow); }
.stApp button[data-variant="pills"][data-selected] { background:var(--yellow);
  border-color:var(--yellow); }
.stApp button[data-variant="pills"][data-selected] p::before { content:"✓ "; }
.stApp textarea { background:var(--paper); color:var(--ink); caret-color:var(--ink);
  font-family:var(--till); line-height:1.6; }
.r-brand { font:700 clamp(2.3rem,4.2vw,3.2rem)/1.2 var(--till); letter-spacing:.22em;
  color:var(--cream); }
.r-intro { font:400 1rem/1.6 var(--till); color:var(--mist); max-width:36ch; margin:8px 0 6px; }

/* The receipt */
.r-paper { max-width:520px; margin:0 auto; background:var(--paper); color:var(--ink);
  font:400 .98rem/1.55 var(--till); padding:38px 30px 42px; clip-path:TORN; }
.r-center { text-align:center; }
.r-shop { font-size:1.7rem; font-weight:700; letter-spacing:.22em; text-align:center; }
.r-cut { border:0; border-top:2px dashed #8b8f86; margin:18px 0; }
.r-head { font-weight:700; margin-bottom:6px; }
.r-line { display:flex; align-items:baseline; gap:8px; margin-top:12px; }
.r-line i { flex:1; min-width:16px; border-bottom:2px dotted #b5b6aa; }
.r-line b { font-size:1.08rem; text-align:right; }
.r-sub { color:var(--soft); font-size:.85rem; }
.r-tag { font-weight:700; color:var(--c); }
.r-stamp { border:4px double var(--c); color:var(--c); text-align:center; padding:12px;
  font-size:1.7rem; font-weight:700; text-transform:uppercase; }
.r-paper ul { padding-left:18px; margin:12px 0 0; }
.r-paper li { margin:4px 0; font-size:.9rem; }

.r-boxes { display:flex; flex-wrap:wrap; gap:8px; }
.r-box { background:#1f2326; border:1px solid #6a7178; border-radius:28px; padding:10px 17px;
  color:var(--cream); font-family:var(--till); overflow-wrap:anywhere; }
.r-none { color:var(--mist); font-family:var(--till); }
/* Short warning: a cream slip with a red edge */
.r-warn { max-width:520px; margin:0 auto; background:var(--paper); color:var(--high);
  border-left:10px solid var(--high); padding:14px 20px; font:700 1rem var(--till); }
</style>
""".replace("TORN", _torn_edges())


def header():
    return ('<div class="r-brand">BYTEORA</div><p class="r-intro">Photograph the back of a '
            "packet and read it in plain English.</p>")


def warning_text(report, verdict, text, blurry):
    """One short message above the receipt, or an empty string."""
    if verdict.rating is None:
        if not text.strip():
            return "No text found. Please rescan the label."
        if blurry:
            return "The photo is blurry. Please rescan the label."
        return "Please rescan the label. The ingredients may be cut off or unreadable."
    return "The ingredients may be cut off." if report.problems else ""


def warning(message):
    return f'<div class="r-warn">{escape(message)}</div>'


def _line(name, value):
    return f'<div class="r-line"><span>{escape(name)}</span><i></i><b>{escape(value)}</b></div>'


def _nutrient_lines(report, is_drink):
    sources = analysis.find_sources(report.ingredients)
    output = []
    for name, (low, high) in analysis.LIMITS["drink" if is_drink else "food"].items():
        nutrient = report.nutrients[name]
        level = analysis.rate(nutrient, is_drink) if report.basis != analysis.NOT_FOUND else ""
        value, note = nutrient.value, nutrient.note
        if level:
            note = (f'<span class="r-tag" style="--c:{LEVELS[level]}">{level.upper()}</span>'
                    f" (low up to {low} g, high over {high} g)")
        elif nutrient.grams is not None:
            note = "Not rated: not clearly per 100"
        elif name in sources and not nutrient.note:
            value = "Listed"
            note = escape(f"{', '.join(sources[name][0][:4])}. No amount in photo.")
        else:
            note = escape(note or "No amount in photo")
        output.append(f'{_line(name, value)}<div class="r-sub">{note}</div>')
    return "".join(output)


def _allergen_lines(report):
    if not report.watched:
        return '<div class="r-sub">None chosen. Pick allergens to check them.</div>'
    output = []
    for allergen in report.watched:
        found = [m for m in report.matches if m.allergen == allergen]
        kinds = {m.kind for m in found}
        if "listed" in kinds:
            status = "FOUND"
        elif "may contain" in kinds:
            status = "MAY CONTAIN"
        elif found:
            status = "CHECK PACK"
        else:
            status = "NO MATCH READ"
        words = ", ".join(sorted({m.word.lower() for m in found}))
        output.append(_line(allergen, status))
        if words:
            output.append(f'<div class="r-sub">{escape(words)}</div>')
    output.append('<p class="r-sub">No match does not mean the food is free from it.</p>')
    return "".join(output)


def _statements(report):
    """The pack's own allergy wording, such as 'May contain peanuts'."""
    if not report.allergen_statements:
        return ""
    items = "".join(f"<li>{escape(s)}</li>" for s in report.allergen_statements)
    return f'{CUT}<div class="r-head">THE LABEL SAYS</div><ul>{items}</ul>'


def _no_verdict(report):
    """Nothing could be judged: say what to do, without empty rows."""
    # Allergen words are still shown if any text was read.
    allergens = (CUT + '<div class="r-head">YOUR ALLERGENS</div>' + _allergen_lines(report)
                 if report.watched else "")
    return "".join([
        '<div class="r-paper"><div class="r-shop">BYTEORA</div>',
        '<div class="r-center">LABEL CHECK</div>', CUT,
        '<div class="r-stamp" style="--c:var(--soft)">No verdict found</div>',
        CUT, '<div class="r-head">TRY THIS</div><ul>'
        "<li>Hold the packet flat and fill the photo with the label.</li>"
        "<li>Use bright, even light with no glare.</li>"
        "<li>Include the whole ingredients list.</li></ul>",
        allergens, _statements(report), CUT, CHECK_LABEL,
    ])


def receipt(report, verdict, is_drink):
    if verdict.rating is None:
        return _no_verdict(report)
    advice = health.ADVICE[verdict.rating]
    reasons = "".join(f"<li>{escape(reason)}</li>" for reason in verdict.reasons)
    basis = (f"Amounts are {report.basis}" if report.basis != analysis.NOT_FOUND
             else "Amount basis: Not found")
    limited = f"{health.LIMITED} " if verdict.limited else ""
    return "".join([
        '<div class="r-paper"><div class="r-shop">BYTEORA</div>',
        f'<div class="r-center">LABEL CHECK<br><span class="r-sub">{escape(basis)}</span></div>',
        CUT, f'<div class="r-stamp" style="--c:{COLOURS[verdict.rating]}">'
             f"{escape(verdict.rating)}</div>",
        f'<p class="r-center">{escape(advice)}</p><ul>{reasons}</ul>',
        CUT, '<div class="r-head">NUTRITION</div>', _nutrient_lines(report, is_drink),
        _line("Sodium", report.nutrients["Sodium"].value),
        CUT, '<div class="r-head">YOUR ALLERGENS</div>', _allergen_lines(report),
        _statements(report), CUT,
        _line("Date", report.expiry),  # the value already says "Best before" etc.
        CUT, f'<p class="r-sub">{limited}{health.DISCLAIMER}</p>', CHECK_LABEL,
    ])


def empty(hosted):
    action = "TAKE OR UPLOAD A PHOTO" if hosted else "SCAN OR UPLOAD A PHOTO"
    return (
        '<div class="r-paper"><div class="r-shop">BYTEORA</div>'
        f'<div class="r-center">{action}</div>' + CUT
        + '<div class="r-head">FOR A CLEAR READING</div><ul>'
        "<li>Hold the packet flat and close.</li>"
        "<li>Use bright, even light with no glare.</li>"
        "<li>Include the ingredients and the nutrition table.</li></ul>" + CUT + CHECK_LABEL
    )


def ingredient_boxes(ingredients):
    """Each ingredient in its own box."""
    if not ingredients:
        return ('<div class="r-none">No ingredients found. Open the Text tab to correct '
                "the words, or rescan the label.</div>")
    boxes = "".join(f'<span class="r-box">{escape(item)}</span>'
                    for item in analysis.separate_ingredients(ingredients))
    return f'<div class="r-boxes">{boxes}</div>'
