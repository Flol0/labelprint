# Changelog

## 1.3.1 – 2026-12-21

### Fixed
- Double-tapping no longer zooms the page on phones (pinch zoom still works).

## 1.3.0 – 2026-12-21

### Improved (designer)
- **Undo and redo for everything** – typing, style, switching the layout, "New" and opening another design – right next
  to *Print*. Nothing is lost by a wrong tap, so the "discard your layout?" questions are gone.
- Free layout: resize at all four corners; elements snap to each other's edges and centres, not only to the label's
  centre (Alt turns it off); double-click edits the text; Ctrl/⌘+D duplicates.
- Moving and resizing elements follows the finger: the picture is redrawn with every screen refresh instead of only after
  a pause. Sliders and typing update the preview continuously too.
- Phones: tall labels (e.g. 100 × 150) are shown much larger while arranging, and tapping an element brings up its settings.
- Saving moved below the content; the button shows whether there are unsaved changes, and the design being edited is
  remembered after a reload.
- Icon search understands several words.

### Fixed
- A new frame is placed behind the other elements instead of covering them.
- After editing a text, Delete and the arrow keys act on the element clicked in the preview again.
- An empty label is no longer printed.

## 1.2.2 – 2026-12-21

### Improved
- The page is usable at once while the printer is off: it no longer waits about 3 seconds for the printer before it
  restores the last tab or opens a file shared from the iPhone. `/api/status` answers quickly when the smart plug is off.
- Less data: text files are sent compressed, and unchanged files are not downloaded again (ETag).
- No status polling while the page is in the background; it refreshes when you come back.
- Settings: "Install as app" and "Share shortcut" are collapsed; saving no longer waits for the printer.
- Better contrast, visible keyboard focus, upload area usable by keyboard, more room for the tabs on phones.

### New
- `GET /api/settings` returns the settings without contacting the printer.

## 1.2.1 – 2026-12-18

### Docs
- Best practice for the share shortcut: a separate, labelprint-only user for its app password (README and the
  *Settings › Share shortcut* card).

## 1.2.0 – 2026-12-18

### New
- **Share from the iPhone and Mac**: a ready-made shortcut ("Open in labelprint", linked under *Settings › Share
  shortcut*) puts labelprint into the share sheet. It uploads the shared file (`POST /api/upload?format=id`) and opens
  `…/#upload=<id>`, which shows it in the shipping tab with the preview – nothing prints until you tap *Print*.
  It asks for server, user and app password on import and works with a login proxy (e.g. an authentik app password via
  Basic auth) or labelprint's own `API_TOKEN`.
- PDFs shown in Safari on the iPhone (webmail, document viewers) are fetched again inside Safari, with your login there,
  instead of the empty PDF iOS would share.
- iPhone photos (HEIC/HEIF) can be uploaded directly.
- Safari web archives are unpacked (the PDF or image inside is used).
- Shop detection also works for PDFs without a text layer (photos or scans saved as PDF): the page is read with OCR.
- `API_TOKEN` is also accepted as the password of HTTP Basic auth.

### Fixed
- Images that lost their last byte on the way (e.g. when handed over from a phone) are read anyway.
- Unreadable files no longer report "printer not reachable".

## 1.1.1 – 2026-12-16

### New
- **ASN labels without Paperless**: the *ASN label* layout is always available. labelprint counts on by itself;
  *Settings › ASN labels › Next number* sets where it continues. With Paperless-ngx connected, the higher of
  Paperless' next number and the local counter is used, as before.

### Fixed
- An ASN design opened from *My designs* or the history showed `ASN-----` instead of the next number until the
  page was reloaded.
- History entries of designer labels could carry the name of a previously loaded design instead of the label's title.
- The ASN buttons in the settings no longer wrap into a second row.

### Docs
- Current screenshots in the README, including the history; GitHub releases are created automatically from this changelog.

## 1.1.0 – 2026-12-16

### New
- **Print history** (new *History* tab): the last 50 printed shipping and designer labels with a preview.
  *Reprint* sends exactly the same label again, *Edit / save as profile* reopens a printed shipping label with the crop
  that was used (plus the page text for keywords) so it can be saved as a shop profile afterwards, *Open in designer*
  restores designer labels.
- **Paperless-ngx ASN labels**: designer layout *ASN (Paperless)* with the next free archive serial number as QR code
  or Code 128 plus the number. Several labels at once get consecutive numbers; a local counter prevents duplicates
  before Paperless has consumed the documents. *Start at* prints a chosen (also an already used) number again,
  *Reset counter* forgets test prints.
- **Right roll check**: before printing, the label length the printer measured is compared with the label size;
  printing on the wrong roll asks first.
- **Smart plug status** (Home Assistant): "Printer off" status and a prominent *Turn printer on* banner; printing while
  the printer is off offers to switch it on and prints once it is ready; tap the status to switch it off.
- **Designer**: adjustable title and text size (Auto or fixed points), Wi-Fi QR layout, free layout (move and resize
  elements, add text, icons, QR, Wi-Fi QR, barcodes and frames, undo, mm positioning), "My designs" on top with
  *New* and *Update*.
- **Keyboard on PC**: Ctrl/⌘+P prints the current label after a confirmation; arrows, Delete, Ctrl/⌘+Z and Esc in the
  free layout.

### Improved
- Settings in three fixed groups (printer / labels / extras); cards no longer jump when a section is opened.
- Phones: swipeable layout and design rows, print bar at the bottom on the shipping and designer tabs, toasts no
  longer cover the print button.
- Auto-fitted text no longer splits a word when a slightly smaller size fits without splitting.
- Friendlier messages when the printer is off (e.g. printer network settings).

### Fixed
- Hidden buttons (Undo / Back to template) showed up in template mode.

## 1.0.0 – 2026-12-15

First public release: shipping labels from PDFs, photos and screenshots with shop profiles (keyword detection,
export/import), label designer with templates, icons, QR and barcodes, printer setup (network scan, status,
calibration, media and network settings), Home Assistant power switch, installable web app, REST API,
Docker image for amd64 and arm64.
