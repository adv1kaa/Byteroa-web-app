"""The look of the app: styles and cards. All label text is escaped before display."""
import json
from html import escape

from . import analysis, health

COLOURS = {"bad": "#ff7a6b", "medium": "#ffc14d", "good": "#a6f27c",
           "check": "#78b7ff", "none": "#8d9892"}
_VERDICT_COLOUR = {health.LESS_HEALTHY: "bad", health.MODERATE: "medium",
                   health.HEALTHIER: "good", None: "none"}
_LEVEL_COLOUR = {"High": "bad", "Medium": "medium", "Low": "good", "": "none"}

# Fonts are the ones already on the laptop, so everything works offline.
STYLES = """
<style>
/* Streamlit's top bar is 3.75rem tall, so the page must start below it. */
[data-testid="stMainBlockContainer"] { max-width: 1040px; padding-top: 4.75rem; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primary"] p {
  color: #0b0d0c; font-weight: 700; }
.by-head { display:flex; justify-content:space-between; align-items:flex-end;
  flex-wrap:wrap; gap:12px; }
.by-title { font-size:2.4rem; font-weight:800; letter-spacing:-.03em; line-height:1.3; }
.by-muted { color:#8d9892; font-size:.85rem; }
.by-pill { display:inline-block; border-radius:99px; padding:3px 12px; font-size:.78rem;
  font-weight:700; background:color-mix(in srgb, var(--c) 16%, transparent); color:var(--c); }
.by-card { background:#141816; border:1px solid #232926; border-radius:22px;
  padding:22px; height:100%; box-sizing:border-box; }
.by-hero { background:linear-gradient(150deg,
  color-mix(in srgb, var(--c) 20%, #141816), #141816 60%); }
.by-label { color:#8d9892; font-size:.75rem; letter-spacing:.09em; text-transform:uppercase; }
.by-big { font-size:2rem; font-weight:800; letter-spacing:-.02em; color:var(--c);
  margin:6px 0 4px; }
.by-card ul { margin:14px 0 0; padding-left:18px; }
.by-card li { margin:3px 0; font-size:.92rem; }
.by-grid { display:grid; gap:12px; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); }
.by-tile { background:#141816; border:1px solid #232926; border-radius:18px; padding:16px; }
.by-value { font-size:1.45rem; font-weight:750; margin:6px 0 10px; overflow-wrap:anywhere; }
.by-bar { height:6px; border-radius:9px; background:#262c29; margin-bottom:12px; }
.by-bar div { height:100%; border-radius:9px; background:var(--c); }
.by-row { display:flex; justify-content:space-between; align-items:center; gap:10px;
  padding:11px 0; border-bottom:1px solid #232926; }
.by-chips { display:flex; flex-wrap:wrap; gap:8px; }
.by-chip { background:#1d2320; border-radius:99px; padding:7px 14px; font-size:.9rem; }
.by-text { white-space:pre-wrap; line-height:1.8; }
</style>
"""


def browser_speech(text):
    """Read aloud and Stop buttons that use the visitor's browser voice."""
    # json.dumps makes a safe script string; "<" is encoded so no tag can close it.
    words = json.dumps(text).replace("<", "\\u003c")
    style = ("background:transparent;color:#f3f1ea;border:2px dashed #f3f1ea;"
             "padding:14px 26px;margin-right:10px;cursor:pointer;"
             "font-family:Consolas,'Courier New',monospace")
    return (
        f'<button type="button" id="by-speak" style="{style}">🔊 Read aloud</button>'
        f'<button type="button" id="by-hush" style="{style}">⏹ Stop</button>'
        "<script>"
        "window.speechSynthesis && speechSynthesis.cancel();"  # stop old product's speech
        "document.getElementById('by-speak').onclick = () => {"
        " speechSynthesis.cancel();"
        f" speechSynthesis.speak(new SpeechSynthesisUtterance({words})); }};"
        "document.getElementById('by-hush').onclick = () => speechSynthesis.cancel();"
        "</script>"
    )


def _colour(name):
    return f"--c:{COLOURS[name]}"


def _pill(text, colour):
    return f'<span class="by-pill" style="{_colour(colour)}">{escape(text)}</span>'


def header():
    return (
        '<div class="by-head"><div><div class="by-title">Byteora</div>'
        '<div class="by-muted">Smart Food Label Reader</div></div>'
        f'{_pill("Always check the physical label", "medium")}</div>'
    )


def verdict_card(verdict):
    colour = _VERDICT_COLOUR[verdict.rating]
    if verdict.rating is None:
        title, advice, notes = "No verdict yet", health.NOTHING_READ, ""
    else:
        title, advice = verdict.rating, health.ADVICE[verdict.rating]
        limited = f"{health.LIMITED} " if verdict.limited else ""
        notes = f'<div class="by-muted" style="margin-top:14px">{limited}{health.DISCLAIMER}</div>'
    reasons = "".join(f"<li>{escape(reason)}</li>" for reason in verdict.reasons)
    return (
        f'<div class="by-card by-hero" style="{_colour(colour)}">'
        '<div class="by-label">Is it healthy?</div>'
        f'<div class="by-big">{escape(title)}</div><div>{escape(advice)}</div>'
        f"{f'<ul>{reasons}</ul>' if reasons else ''}{notes}</div>"
    )


def allergen_card(report):
    rows = []
    for allergen in report.watched:
        found = [m for m in report.matches if m.allergen == allergen]
        kinds = {m.kind for m in found}
        if "listed" in kinds:
            status, colour = "Found", "bad"
        elif "may contain" in kinds:
            status, colour = "May contain", "medium"
        elif found:
            status, colour = "Check pack", "check"
        else:
            status, colour = "No match read", "none"
        words = ", ".join(sorted({m.word.lower() for m in found}))
        detail = f'<div class="by-muted">{escape(words)}</div>' if words else ""
        rows.append(f'<div class="by-row"><div>{escape(allergen)}{detail}</div>'
                    f"{_pill(status, colour)}</div>")
    body = "".join(rows) or '<p class="by-muted">Choose allergens above to check for them.</p>'
    note = ('<div class="by-muted" style="margin-top:12px">No match does not mean the '
            "food is free from it.</div>") if rows else ""
    return f'<div class="by-card"><div class="by-label">Your allergens</div>{body}{note}</div>'


def source_tile(name, words, position):
    """Used when the photo has no amount, but the ingredients show a source."""
    near_top = position <= 3
    colour = "medium" if near_top else "check"
    shown = ", ".join(words[:3]) + (f" and {len(words) - 3} more" if len(words) > 3 else "")
    return (
        f'<div class="by-tile" style="{_colour(colour)}">'
        f'<div class="by-label">{name}</div><div class="by-value">Listed</div>'
        f'<div style="margin-bottom:12px">{escape(shown)}</div>'
        f'{_pill("Near top of list" if near_top else "In ingredients", colour)}'
        '<div class="by-muted" style="margin-top:8px">Amount not in photo</div></div>'
    )


def nutrient_tiles(report, is_drink):
    tiles = []
    limits = analysis.LIMITS["drink" if is_drink else "food"]
    sources = analysis.find_sources(report.ingredients)
    for name, (_, high) in limits.items():
        nutrient = report.nutrients[name]
        if nutrient.grams is None and not nutrient.note and name in sources:
            tiles.append(source_tile(name, *sources[name]))
            continue
        level = analysis.rate(nutrient, is_drink) if report.basis != analysis.NOT_FOUND else ""
        # The bar is full at one and a half times the "High" limit.
        width = min(100, nutrient.grams / (high * 1.5) * 100) if level else 0
        note = f'<div class="by-muted">{escape(nutrient.note)}</div>' if nutrient.note else ""
        tiles.append(
            f'<div class="by-tile" style="{_colour(_LEVEL_COLOUR[level])}">'
            f'<div class="by-label">{name}</div>'
            f'<div class="by-value">{escape(nutrient.value)}</div>'
            f'<div class="by-bar"><div style="width:{width:.0f}%"></div></div>'
            f'{_pill(level or "Not rated", _LEVEL_COLOUR[level])}{note}</div>'
        )
    return f'<div class="by-grid">{"".join(tiles)}</div>'


def info_tiles(report):
    items = [("Expiry / best before", report.expiry),
             ("Sodium", report.nutrients["Sodium"].value),
             ("Amounts are", report.basis)]
    tiles = "".join(
        f'<div class="by-tile"><div class="by-label">{label}</div>'
        f"<div>{escape(value)}</div></div>" for label, value in items
    )
    return f'<div class="by-grid">{tiles}</div>'


def ingredients_panel(report):
    chips = "".join(f'<span class="by-chip">{escape(item)}</span>' for item in report.ingredients)
    statements = "".join(f"<li>{escape(s)}</li>" for s in report.allergen_statements)
    return (
        f'<div class="by-chips">{chips or analysis.NOT_FOUND}</div>'
        '<p class="by-label" style="margin-top:20px">Allergen statements on the label</p>'
        f"{f'<ul>{statements}</ul>' if statements else analysis.NOT_FOUND}"
    )


def bullet_list(lines):
    return "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in lines) + "</ul>"


def highlighted(text, matches):
    """The label text with allergen words marked."""
    parts, position = [], 0
    for match in matches:
        if match.start < position:
            continue  # the same word matched two allergens; mark it once
        colour = "#ffd54f" if match.kind in ("listed", "may contain") else "#a9d1ff"
        parts.append(escape(text[position:match.start]))
        parts.append(
            f'<mark style="background:{colour};color:#000" '
            f'title="{escape(match.allergen)}: {match.kind}">'
            f"{escape(text[match.start:match.end])}</mark>"
        )
        position = match.end
    parts.append(escape(text[position:]))
    return f'<div class="by-text">{"".join(parts)}</div>'
