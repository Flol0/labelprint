<p align="center"><img src="docs/logo.png" width="120" alt="labelprint logo"></p>

<h1 align="center">labelprint</h1>

<p align="center">Print shipping labels and design your own labels for a <b>Zebra (ZPL) network label printer</b> – from any browser on PC, phone or tablet, installable as an app.</p>

![Shipping label workflow](docs/screenshots/shipping.png)

## What it does

See the [changelog](CHANGELOG.md) for what is new.


- **Shipping labels from anything.** Upload (or drop, or paste) the PDF, screenshot or photo you got from Amazon, DHL, DPD, a web shop… Drag a rectangle around the label, check the preview, print. PDFs are rendered at the printer's exact resolution, so barcodes stay sharp.
- **Shop profiles.** Save the crop once per shop with a few keywords (e.g. `dhl, paket`). Next time the shop is recognised automatically – from the PDF text, or with OCR for images. Profiles can be exported and imported to share them with friends.
- **Label designer.** Start from a layout (icon + text, text + QR, **Wi-Fi QR**, barcode, big icon, text, sign), choose one of ~160 icons, type your text – it is fitted automatically. Then, if you like, **move and resize every element freely** and add more text, icons, QR/Wi-Fi codes, barcodes and frames. Border, white-on-black, `{date}` placeholder, undo, saved designs with export/import. The preview is rendered at the printer's resolution and is exactly what gets printed.
- **Print history.** The last 50 labels with a preview: reprint exactly the same label, open it again in the designer, or turn an already printed shipping label into a shop profile.
- **Works like an app** on iPhone, Android and desktop (add to home screen / install).
- **Printer tools.** Find the printer in your network, test the connection, see its status (ready, paused, out of paper, head open), resume a paused printer, calibrate, change media type, print method and network settings.
- **ASN labels** (archive serial numbers) with consecutive numbers as QR or Code 128, e.g. one label right before you scan a document – standalone or with the next free number from **Paperless-ngx**, never duplicated.
- **Right roll?** Before printing, labelprint compares the label length the printer measured with the label size and warns if the wrong roll is loaded.
- **Optional power switch.** If the printer hangs on a smart plug in Home Assistant, a "Turn printer on" button switches it on and waits until the printer is ready.
- **REST API** for scripts and automations.

## Requirements

- A **Zebra-compatible label printer with a network port** that accepts ZPL on TCP port 9100 (raw printing).
  Tested with a Zebra **GK420t** (203 dpi, 100 × 150 mm and 50.8 × 25.4 mm labels). USB-only printers and printers that only speak EPL are not supported.
- **Docker** on a 64-bit system: amd64, or arm64 such as a Raspberry Pi 4/5 with a **64-bit** OS (32-bit Raspberry Pi OS is not supported).

## Quick start

```bash
docker run -d --name labelprint --restart unless-stopped \
  -p 8090:8090 -v labelprint-data:/data \
  ghcr.io/flol0/labelprint:latest
```

or with Docker Compose – download [`compose.yaml`](compose.yaml) and run (it uses `ghcr.io/flol0/labelprint:latest`):

```bash
docker compose up -d
```

Open **http://&lt;your-docker-host&gt;:8090**. On a phone you can add it to the home screen – it behaves like an app.

> To build the image yourself instead: clone this repository, run `docker build -t labelprint:latest .` and then `LABELPRINT_IMAGE=labelprint:latest docker compose up -d`.

## First setup

![Settings](docs/screenshots/settings.png)

1. **Connect the printer** – the welcome banner takes you to *Settings → Printer*.
   Enter the printer's IP address, or let *Find printers in a network* search your LAN (e.g. `192.168.1.0/24`) and tap the result.
   *Test connection* must say "printer ready"; then click **Save**.
2. **Label sizes** – *Settings → Labels & print quality*: keep only the sizes of the rolls you actually use (remove the others with ×, add your own as `width x height` in mm) and choose which size shipping labels print on.
3. **Print a test label** (*Settings → Printer → Print test label*). If the print is faint, raise **Darkness** and/or choose a slower **Speed**, then print again.
4. After loading a different roll, run **Calibrate** once (*Settings → Printer configuration*). If you use labels without a ribbon, set *Print method* to *Direct thermal* there.

## Designing labels

![Designer](docs/screenshots/designer.png)

1. *Designer* tab → choose a **layout** and the **label size**.
2. Fill in the fields; tap **Icon** to search the icon library (e.g. "kitchen", "fragile", "tools"). Text shrinks to fit its box.
3. Options: centred text, border, white on black, extra bold title, **title and text size** (slider: far left = *Auto* fills the area, otherwise a fixed size in points). `{date}` prints today's date.
4. **Wi-Fi:** the *Wi-Fi* layout turns network name, password and security into a QR code that phones join with one scan (optionally with the password printed as text).
5. **Move & resize freely** turns the current layout into single elements: drag an element in the preview to move it (it snaps to the centre lines and to the edges of other elements), drag one of its corners to resize. Tap an element to edit its content (text elements have their own size slider, Auto or fixed pt); the arrow buttons and mm fields position it precisely – handy on a phone. *Add* text, icons, QR or Wi-Fi codes, barcodes and frames; *Back to template* drops the custom layout. *Undo* and *Redo* (next to *Print*) cover everything in the designer, including switching the layout or opening another design.
6. **Print**, or save the design under a name to reprint it later (saving under an existing name asks before it overwrites). *Export/Import* shares designs with friends.

Saved designs – including Wi-Fi passwords in them – are stored on the server in `designs.json`.

**My designs** sits at the top for quick reprints: tap a design to load it, *＋ New* starts empty, saving under an existing name updates it (after asking).

**Keyboard (PC):** Ctrl/⌘+P prints the current label (after a confirmation), in the custom layout the arrow keys move the selected element (Shift = 5 mm), Delete removes it, Ctrl/⌘+D duplicates it, Esc deselects; hold Alt while dragging to turn snapping off. Ctrl/⌘+Z undoes, Ctrl/⌘+Shift+Z redoes.

On a phone the preview stays on top while you type and *Print* sits in a bar at the bottom (also on the shipping label tab):

<img src="docs/screenshots/designer-phone.png" width="300" alt="Designer on a phone">

## Print history

![Print history](docs/screenshots/history.png)

The *History* tab lists the last printed shipping and designer labels (newest first) with a preview.
*Reprint* sends exactly the same label again (switching the printer on first if needed). *Edit / save as profile*
opens a shipping label with the crop that was used, so you can save it as a shop profile afterwards – the text found
on the page is shown to help choosing keywords. *Open in designer* restores a designer label.

The history keeps a copy of each printed shipping label, i.e. **names and addresses**, in the data volume
(`history/`). It is limited to 50 entries / 200 MB (`HISTORY_SIZE`, `0` disables it); *Clear history* deletes everything.

## Share from the iPhone (shortcut)

iOS does not offer web apps in the share sheet, but a shortcut can: it uploads the shared PDF to labelprint and opens
`https://<your-labelprint>/#upload=<id>`, which shows the file in the shipping tab with the preview – nothing is printed
until you tap *Print*.

**Ready-made shortcut:** [Open in labelprint](https://www.icloud.com/shortcuts/ae91df224036451f8e0747d98ca8442a) (also linked under *Settings › Share shortcut*). On import it
asks for three things:

1. **Server** – the address of your labelprint, e.g. `https://label.example.com` (no trailing slash).
2. **User** – your login user name. With labelprint's own `API_TOKEN` any name works.
3. **Token** – a password that only this shortcut uses:
   - **behind authentik:** an *app password* (see the best practice below) – authentik › your user (top right) ›
     *Settings* › *Tokens and App passwords* › *Create App password*, pick an expiry, copy the key.
     The authentik application needs the `password` grant (proxy providers allow it by default).
     Delete the app password there to revoke the shortcut's access at any time.
   - **without a login proxy:** the value of `API_TOKEN` from your `.env` (leave it empty if you don't use one).

> **Best practice: a separate user for the shortcut.** An authentik app password is not limited to one application –
> it acts for the whole user: every app behind authentik that accepts Basic auth takes it, and depending on your login
> flow it may even sign in to authentik itself. Created for your own (admin) account, a leaked shortcut would carry all
> of your rights. Instead:
>
> 1. *Directory › Users › Create* a user such as `labelprint-shortcut` – no admin group, no other memberships.
> 2. *Applications › labelprint › Policy / Group / User Bindings* › bind that user, so it may open labelprint only.
> 3. As admin, *Directory › Tokens and App passwords › Create*: user `labelprint-shortcut`, intent *App password*,
>    with an expiry – and put that user and key into the shortcut.
>
> One such user per person (or per device) lets you revoke a single phone without touching anything else.
> labelprint's own `API_TOKEN` is already limited to labelprint.

**iPhone settings for the Safari step** (only needed for PDFs shown in Safari, e.g. webmail):

- *Settings › Apps › Shortcuts › Advanced › **Allow Running Scripts*** – on (older iOS: *Settings › Shortcuts › Advanced*).
- *Settings › Apps › Safari › Advanced › **JavaScript*** – on (the default).
- On the first run on a site, iOS asks whether the shortcut may run JavaScript there – choose **Always Allow**.

The Mac needs none of this: Safari on the Mac shares the real PDF.

The values are stored only in the shortcut on your device. To change them later, edit the three *Text* actions at the
top of the shortcut. Do not share your own copy – it contains your password; share the link above instead.

To build it yourself in the Shortcuts app (*Details › Show in Share Sheet*, receive **Images, PDFs and Safari web pages**):

```
Text  https://label.example.com              → Set Variable  Server
Text  your-user                              → Set Variable  User     (authentik user; with API_TOKEN any name)
Text  your-app-password-or-API_TOKEN         → Set Variable  Token
Text  [User]:[Token]  → Base64 Encode (line breaks: none)              (rename the result to "Auth")
Set Variable  File  to  Shortcut Input                                 (type: File)
Get Type of Shortcut Input
If  Type  contains  Safari                                             (a page/PDF shown in Safari)
    Run JavaScript on Web Page (Shortcut Input):
        fetch(document.URL, { credentials: "include" })
          .then(r => r.blob())
          .then(b => { const f = new FileReader();
                       f.onload = () => completion(f.result.split(",")[1]);
                       f.readAsDataURL(b); })
          .catch(e => completion("ERROR " + e));
    Base64 Decode  JavaScript Result
    Set Variable  File  to  (decoded result)                           (add it directly below the decode step)
End If
Get Contents of URL  [Server]/api/upload?format=id
      Method POST · Header  Authorization = Basic [Auth] · Request Body: File = File
Open URLs  [Server]/#upload=[Contents of URL]                          (variable type: Text)
```

Files, Mail attachments, photos (HEIC) and screenshots are sent as they are. For a PDF shown in Safari on the iPhone
(webmail, a document viewer), iOS itself only shares an empty re-rendered PDF; the JavaScript step therefore downloads
the original again inside Safari, with your existing login there. *Run JavaScript on Web Page* is an iPhone action –
edit that part on the iPhone (the Mac's Safari shares the real PDF anyway). Without the JavaScript step, use
*Share › Print › share* in Safari, which also passes the real pages.

The `Authorization` header works with a login proxy that accepts Basic auth (e.g. authentik with an app password) and
with labelprint's own `API_TOKEN` (any user name, the token as password). Without either, it is simply ignored.
Before sharing the shortcut via iCloud, clear your own user and token – the import questions ask for them.

## Install as an app

- **iPhone / iPad:** open the page in Safari → Share → *Add to Home Screen*.
- **Android:** Chrome menu → *Install app*.
- **PC:** Chrome/Edge show an install icon in the address bar (requires HTTPS or `localhost`).

Behind a login proxy the app asks you to log in once inside the installed app (it has its own cookies on iOS).

## Printing a shipping label

1. *Shipping label* tab → choose, drop or paste the PDF/image.
2. If a profile matches, it is applied automatically ("✓ Recognised: …"). Otherwise the label is cropped automatically – or drag a rectangle around the label on the page.
3. Check the preview, set the number of copies, **Print**.
4. Save the crop as a profile (name + keywords that appear on that shop's labels). Selecting a profile and saving again updates it.

**Share profiles:** *Settings → Shop profiles → Export* creates `labelprint-profiles.json`; your friends import it with *Import*.

## Settings reference

Everything can be set in the web UI; environment variables only provide the defaults for a fresh installation.

| Variable | Default | Meaning |
|---|---|---|
| `PRINTER_HOST`, `PRINTER_PORT` | –, `9100` | Printer address. Empty = dry run (nothing is printed) |
| `LABEL_SIZES` | `100x150,101.6x152.4,100x50,57x32,50.8x25.4` | Label sizes offered (mm) |
| `SHIP_SIZE` | first size | Size used for shipping labels |
| `DPI` | `203` | Printer resolution (152, 203, 300, 600) |
| `DARKNESS`, `SPEED` | `0`, `0` | Print darkness relative to the printer (−30…30) and speed (0 = printer default) |
| `API_TOKEN` | – | If set, `/api/*` requires `Authorization: Bearer <token>`; the UI asks for it once |
| `HA_URL`, `HA_ENTITY`, `HA_TOKEN` | – | Home Assistant power switch (see below) |
| `PAPERLESS_URL`, `PAPERLESS_TOKEN` | – | Optional: Paperless-ngx for the next free ASN |
| `ASN_PREFIX`, `ASN_DIGITS`, `ASN_CODE` | `ASN`, `5`, `qr` | ASN format; `ASN_CODE` = `qr` or `code128` |
| `HISTORY_SIZE` | `50` | Number of printed labels kept in the history (`0` = off) |
| `OCR_LANG` | `eng+deu` | Tesseract languages used to recognise shops in images |
| `THRESHOLD` | `170` | Black/white threshold (0–255) for shipping labels |
| `PORT` | `8090` | HTTP port inside the container |

Settings and profiles live in the `/data` volume (`settings.json`, `profiles.json`). The container runs as user id 10001; if you bind-mount a host directory instead of a volume, make it writable for that user (`chown 10001 ./data`).

## ASN labels (archive serial numbers)

1. *Settings › ASN labels*: set the **next number** (e.g. `1`), the prefix (`ASN`), digits (`5` → `ASN00042`) and QR code or Code 128.
2. In the *Designer* choose the **ASN label** layout (it fits the small 50.8 × 25.4 mm labels), optionally add a note, **Print**.

labelprint remembers the last number it printed (`asn.json` in the data volume) and continues after it.
*Labels* (the copies field) prints several at once with consecutive numbers – e.g. 5 prints `ASN00042` … `ASN00046`;
*Start at* prints a chosen number again (a discarded label, a test), and *Reset counter* forgets test prints.
`{asn}` also works in custom layouts.

**With Paperless-ngx (optional):** enter the URL and an API token (*My Profile → API Auth Token*), **Save**, **Test**.
labelprint then uses the higher of Paperless' next free ASN and its own counter, so labels printed before their documents
were scanned never repeat a number. In Paperless, enable ASN barcode detection (`PAPERLESS_CONSUMER_ENABLE_ASN_BARCODE=true`;
the default prefix is `ASN`).

QR codes are the more robust choice on small labels: they read in any orientation and survive smudges; Code 128 needs a straight, full-width scan.

## Right roll check

The printer reports the length it measured for the loaded labels (label + gap). Before printing, labelprint compares it with the size of
the label you are about to print and asks before printing on the wrong roll. After changing the roll, let the printer measure the new
labels (*Calibrate*, or the feed the printer does when the head is closed) so the check knows about it.

## Home Assistant power switch (optional)

1. In Home Assistant: *Profile → Security → Long-lived access tokens → Create token*.
2. In labelprint: *Settings → Power*: Home Assistant URL (e.g. `http://homeassistant.local:8123`), the token, and the plug's entity ID (e.g. `switch.label_printer`). **Save**, then **Test**.
3. If the plug is off, a big **⏻ Turn printer on** banner appears and the status at the top right says *Printer off*.
   Pressing *Print* while the printer is off offers to switch it on and prints as soon as it is ready.
   Tap the status (*Printer ready*) to switch the printer off again.

The token is stored on the server only and is never sent back to the browser.

## Security

labelprint has **no user accounts**. Anyone who can open the page can print and change the printer's settings (including its network address). So:

- run it in your home network only, **or**
- set `API_TOKEN`, **or**
- put it behind a reverse proxy with a login, e.g. nginx + [authentik](https://goauthentik.io/) – see [`examples/nginx-authentik.conf`](examples/nginx-authentik.conf). Then publish the container on loopback only (`BIND_ADDR=127.0.0.1` in `.env`).

Never expose port 8090 directly to the internet.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Printer LED blinks green, nothing prints | The printer is **paused** (the status shows "Paused"). *Settings → Printer → Resume*; *Clear queue* drops old jobs first. |
| Print is faint (often at the bottom) | Raise **Darkness** (e.g. +15…+20) and set **Speed** to 2. |
| Labels are skipped or printing starts mid-label | **Calibrate** after changing the roll; check *Media* (gap vs. black mark). |
| Nothing prints although "sent" | Thermal transfer mode without a ribbon → set *Print method* to *Direct thermal*. |
| "Port open, but no status answer" | Not a ZPL printer, or another service on port 9100. |
| Image labels are not recognised | OCR needs readable text: use the PDF if you have it, or add more keywords. |

## API

All endpoints are under `/api`. With `API_TOKEN` set, send `Authorization: Bearer <token>`.

| Method | Path | |
|---|---|---|
| `POST` | `/api/pdf?copies=1[&profile=NAME]` | Body = PDF/PNG/JPG: detect the profile (or use `NAME`) and print in one step |
| `POST` | `/api/upload` | Body = file → `{id, pages, detected}` |
| `GET` | `/api/render/<id>?profile=…` or `?crop=x0,y0,x1,y1&rotate=90&page=0` | Preview PNG |
| `POST` | `/api/print-file` | `{id, profile \| crop, rotate, page, copies}` |
| `POST` | `/api/print-image?size=50.8x25.4&copies=1` | Body = PNG of exactly the label size in dots (what the designer sends) |
| `GET` / `PUT` / `DELETE` | `/api/designs`, `/api/designs/<name>` | Saved designs; `/api/designs.json` and `/api/designs/import` for export/import |
| `POST` | `/api/print`, `/api/preview` | Simple text label `{title, lines[], barcode, qr, size: "50.8x25.4", copies}` |
| `POST` | `/api/zpl` | Raw ZPL (darkness/speed are added unless the format sets `^MD`) |
| `GET` / `PUT` / `DELETE` | `/api/profiles`, `/api/profiles/<name>` | Profiles (`crop` as page fractions 0–1) |
| `GET` / `POST` | `/api/profiles.json`, `/api/profiles/import` | Export / import |
| `GET` / `PUT` | `/api/status`, `/api/settings` | Status + settings |
| `GET` / `DELETE` | `/api/history`, `/api/history/<id>` | Print history; `GET …/<id>/thumb`, `POST …/<id>/reprint`, `POST …/<id>/restore` |
| `POST` | `/api/asn/reset` | Forget locally printed ASNs |
| `GET` / `POST` | `/api/asn/next` | Next ASN `{number, text, source, …}`; `POST {number}` sets the next number; `/api/print-image` with `asn` marks it as used |
| `GET` | `/healthz` | Health check |

```bash
curl -X POST "http://labelprint.local:8090/api/pdf?copies=1" --data-binary @label.pdf
```

## Third-party assets

Bundled in `labelprint/static`: [Lucide](https://lucide.dev) icons (ISC), [Inter](https://rsms.me/inter/) font, Latin subset (SIL OFL 1.1),
[qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) by Kazuhiko Arase (MIT), [JsBarcode](https://github.com/lindell/JsBarcode) Code 128 (MIT).
Their license texts are in `labelprint/static/vendor/` and `labelprint/static/fonts/`.

## Development

```bash
pip install -r requirements-dev.txt      # PyMuPDF, Pillow, pytest, pyflakes
python -m labelprint                     # http://localhost:8090, data in ./data
python -m pytest tests                   # or: docker build --target test .
```

Tesseract (`tesseract-ocr`) is only needed for recognising shops in images.

Project layout: `labelprint/config.py` (settings), `zpl.py` (ZPL generation), `printer.py` (raw port, status, scan),
`shipping.py` (uploads, profiles, rendering), `designs.py` (saved designs), `homeassistant.py`, `server.py` (HTTP + API),
`static/` (web UI; `designer.js` renders designer labels in the browser).

**Release:** bump `__version__` in `labelprint/__init__.py`, commit, then tag and push (`git tag v1.1.1 && git push --tags`), and add a section to `CHANGELOG.md`.
GitHub Actions runs the tests and publishes the multi-arch image (amd64 + arm64) to `ghcr.io/flol0/labelprint`.
`scripts/release.sh` does the same from any machine with Docker buildx (e.g. for another registry).

## License

[MIT](LICENSE) – use it, change it, share it. Bundled third-party assets keep their own licenses (see above).
Contributions are welcome: open an issue or a pull request.
