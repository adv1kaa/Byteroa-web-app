"""Draw pretend food labels for testing. Run: python tools/make_sample_label.py"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FOLDER = Path(__file__).resolve().parent.parent / "samples"
LABEL = """CHOCOLATE BISCUITS

Ingredients: Wheat flour, sugar, palm oil,
cocoa powder (5%), whey powder, soya lecithin,
salt, raising agent.
Allergy advice: May contain peanuts and sesame.

Nutrition information per 100 g
Fat 21.0 g
of which saturates 10.5 g
Sugars 28.4 g
Salt 0.9 g

Best before: 12/08/2027"""


def make_label():
    picture = Image.new("RGB", (1200, 1000), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    ImageDraw.Draw(picture).multiline_text((60, 50), LABEL, fill="black", font=font, spacing=16)
    return picture


def main():
    FOLDER.mkdir(exist_ok=True)
    label = make_label()
    label.save(FOLDER / "label.jpg", quality=92)
    label.rotate(6, expand=True, fillcolor="white").save(FOLDER / "label_tilted.jpg")
    label.rotate(90, expand=True).save(FOLDER / "label_sideways.jpg")
    label.filter(ImageFilter.GaussianBlur(5)).save(FOLDER / "label_blurry.jpg")
    Image.new("RGB", (800, 600), "white").save(FOLDER / "blank.jpg")
    (FOLDER / "not_an_image.jpg").write_text("This is not a picture.")
    print(f"Sample pictures written to {FOLDER}")


if __name__ == "__main__":
    main()
