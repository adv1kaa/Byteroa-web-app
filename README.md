# Byteora: Smart Food Label Reader (prototype).

Scan the back of a food packet with the ESP32-CAM (or upload a photo). Byteora
reads the text on this laptop, picks out ingredients, allergen words, sugar,
salt, fat and the expiry date, and explains them in simple English.

**It cannot tell you that a food is safe. Always check the physical label.**

## Folder structure

```
app.py                     interface (Streamlit)
byteora/ui.py              styles and result cards
byteora/capture.py         get the photo from the camera, check images
byteora/image_processing.py  OpenCV clean-up and blur check
byteora/ocr.py             Tesseract text reading
byteora/analysis.py        ingredients, nutrients, expiry, allergen matching
byteora/allergens.py       allergen names and alternative names (edit freely)
byteora/health.py          general "Is it healthy?" check
byteora/speech.py          offline Read aloud (built-in Windows voice)
tools/fake_camera.py       pretend camera for testing
tools/make_sample_label.py draws test pictures
tests/                     automatic tests
.streamlit/config.toml     local-only, no usage statistics
requirements.txt
```

## Setup on Windows (do this while you have internet)

Run the commands in PowerShell, inside the project folder.

### 1. Python

Install Python from <https://www.python.org/downloads/windows/> if `py --version`
does not work. This project was tested with Python 3.15.

If `python` on your laptop points to MSYS2 (`C:\msys64\...`), it has no `pip`.
Use `py` to create the environment, as below.

### 2. Python packages

```powershell
py -V:3.15 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Skip the first command if the `.venv` folder already exists. You do not need to
"activate" the environment, so PowerShell script settings do not matter.

### 3. Tesseract

**If the project has a `tesseract` folder containing `tesseract.exe`, skip this
step.** The app uses that copy automatically (64-bit Windows). It is included in
`Byteora.zip` but not in git. Tesseract is open source; see `tesseract/LICENSE`.

Without that folder, install it. Either run:

```powershell
winget install --id UB-Mannheim.TesseractOCR
```

or download the Windows installer from
<https://github.com/UB-Mannheim/tesseract/wiki> and run it.

- Keep the default folder, `C:\Program Files\Tesseract-OCR`.
- Keep **English** and **Orientation and script detection** selected
  (both are normally included).

Check it:

```powershell
& "C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
```

The list should contain `eng` and `osd`. If you installed it somewhere else,
set the location before starting the app:

```powershell
$env:TESSERACT_CMD = "D:\path\to\tesseract.exe"
```

## Run

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The app opens at <http://localhost:8501>. Stop it with `Ctrl+C`.

To use the camera:

1. Power the ESP32-CAM.
2. Join the Wi-Fi network **FoodReader**. If Windows says "No internet", choose
   to stay connected. Disconnect any VPN.
3. Press **Scan label**.

Quick camera check (should save a picture):

```powershell
curl.exe --max-time 10 -o camera_test.jpg http://192.168.4.1/photo
```

## Put it online (Streamlit Community Cloud)

Visitors only need a web browser. The server installs Tesseract for them from
`packages.txt`.

1. Upload this folder's contents to a GitHub repository, with `app.py` at the top.
2. Sign in at <https://share.streamlit.io> with GitHub and choose **Create app**.
3. Pick the repository and branch, and set the main file to `app.py`.
4. Under **Advanced settings**, choose Python **3.12**, then **Deploy**.

The online version differs from the laptop version:

| Feature | Laptop | Online |
|---|---|---|
| **Scan label** button | Uses the ESP32-CAM | Opens the visitor's device camera |
| Upload a photo | Yes | Yes |
| Read aloud | Windows voice | Visitor's browser voice |
| Latest photo saved for troubleshooting | Yes | No |

An online server cannot reach the camera on the FoodReader Wi-Fi. For the
ESP32-CAM, run the app on a laptop. Online, photos are sent to the hosting
service to be read, so tell your users.

The online settings must not set `server.address`. On a laptop, add
`--server.address localhost` to the run command so other devices cannot open it.

## Test it stage by stage

First make the test pictures:

```powershell
.\.venv\Scripts\python.exe tools\make_sample_label.py
```

Automatic tests (the one real-OCR test is skipped until Tesseract is installed):

```powershell
.\.venv\Scripts\python.exe -m pytest
```

### Stage 1: capture and display

Without hardware, open a **second** PowerShell window and start the pretend camera:

```powershell
.\.venv\Scripts\python.exe tools\fake_camera.py
```

In the first window, point the app at it:

```powershell
$env:BYTEORA_CAMERA_URL = "http://127.0.0.1:8080/photo"
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Press **Scan label**: you should see the photo. Before using the real camera,
close that window or run `Remove-Item Env:BYTEORA_CAMERA_URL`.

Stage 1 passes when both the pretend camera and an upload show a photo. Then
repeat with the real ESP32-CAM.

### Stage 2: reading the text

Upload `samples\label.jpg`, `label_tilted.jpg` and `label_sideways.jpg`. The
text box (**Correct text** tab) should closely match the label. Then try real packets: flat, bright,
no glare, label filling most of the picture. Compare every line with the pack.

### Stage 3: analysis

Choose **Milk**, **Peanut** and **Soy** near the top and upload
`samples\label.jpg`. Expect: milk (whey) and soy listed, peanut under "may
contain", sugar 28.4 g rated High, salt 0.9 g Medium, fat 21.0 g High, best
before 12/08/2027. Edit the text, press **Re-analyse**, and check the results
change. Press **Read aloud** with the laptop sound on.

## Test checklist

| # | Do this | Expect |
|---|---------|--------|
| 1 | Press Scan with the camera connected | Loading message, then a new photo |
| 2 | Disconnect from FoodReader and scan | "The camera is not connected" |
| 3 | `fake_camera.py --delay 15` and scan | Timeout message after about 10 s |
| 4 | While loading, look at the Scan button | Greyed out |
| 5 | Upload `samples\not_an_image.jpg` | "Invalid image" |
| 6 | Upload `samples\label_blurry.jpg` | Blurry photo warning, asks to rescan |
| 7 | Upload `samples\blank.jpg` | "No text found" |
| 8 | Rename `tesseract.exe` temporarily | "Tesseract is not installed" |
| 9 | Upload `label_sideways.jpg` | Turned upright (or use Rotate photo) |
| 10 | Choose Milk with the sample label | "whey" highlighted |
| 11 | Delete the ingredients from the text, Re-analyse | Asks you to rescan |
| 12 | Delete the sugar line, Re-analyse | Sugar: "Not found" |
| 13 | Read aloud with Wi-Fi off | Speaks; Stop reading stops it |
| 14 | Any result | Reminder to check the physical label; never says "safe" |

## How "High / Medium / Low" works

Ratings use amounts per 100 g (or 100 ml; tick **This product is a drink**),
based on UK front-of-pack traffic-light levels:

| per 100 g food | Low | High |
|----------------|-----|------|
| Sugar | 5 g or less | more than 22.5 g |
| Fat | 3 g or less | more than 17.5 g |
| Saturated fat | 1.5 g or less | more than 5 g |
| Salt | 0.3 g or less | more than 1.5 g |

If the label does not clearly give per-100 amounts, no rating is shown.

## "Is it healthy?" section

This general check ignores allergies. The first rule that applies wins:

| Verdict | When |
|---------|------|
| Less healthy | Any of the four nutrients is High; sugar or syrup is the first ingredient; hydrogenated fat, shortening or nitrite/nitrate curing salts are listed; or three or more warning signs appear |
| Okay in moderation | Any nutrient is Medium; one or two warning signs; or not enough information for a good verdict |
| Healthier choice | All four are Low, clearly per 100 g or ml, with complete text; **or** no amounts are shown but a complete list of up to 10 ingredients has no sugar, salt, fat or warning signs |

**Warning signs:** a sugar in the first three ingredients, flavour enhancers,
preservatives, added colour, maltodextrin, palm oil, refined flour, and
artificial additives or sweeteners. These ingredient rules are simple rules of
thumb chosen for this prototype, not an official health standard. Edit them in
`byteora/health.py`.

With gaps, the verdict is marked "based on limited information". If amounts are
not clearly per 100 g or ml, this section assumes they are and says so, which
can understate per-serving amounts. If no ingredients or amounts are read at all,
it asks for another photo.

It does not look at fibre, protein, vitamins, additives or portion size, and it
does not separate natural sugars (milk, fruit) from added ones. Nuts and oils
can rate "Less healthy" because of fat. It is not medical advice.

## Limits

- English printed text only. Curved, shiny or very small print reads poorly.
- Nutrition tables are the hardest part. Check numbers against the pack; OCR can
  drop a decimal point.
- Allergen word lists are not complete, and a misread word can be missed.
- Dates are shown as printed and are not checked against today's date.
- Barcode scanning is not included.

## Troubleshooting

- **A photo reads badly:** the latest photo and the text read from it are kept in
  the `debug` folder on this laptop (each new photo replaces the last). Delete
  the folder whenever you like.

- **Blurry photos rejected or accepted wrongly:** change `BLUR_THRESHOLD` in
  `byteora/image_processing.py`.
- **Camera works in `curl` but not the app:** run
  `Remove-Item Env:BYTEORA_CAMERA_URL` and restart the app.
- **Port 8501 busy:** add `--server.port 8502` to the run command.
