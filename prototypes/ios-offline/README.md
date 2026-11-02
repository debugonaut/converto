# Converto offline iOS prototype

This is the approved experiment for an iPhone 17 Pro running iOS 27. Converto
runs inside the free Scriptable app using regular local files. It does not
install the native `.app` preview, use a development certificate, or need a
seven-day signing refresh. The current package is a prototype, not the complete
twenty-tool native application.

Implemented: JPG/PNG images to one ordered PDF, PDF merge, and image/PDF to
scanned PDF with contrast, brightness, color/grayscale/BW and a first-page
preview. Existing PDF page sizes and rotation are preserved in scanned output.
Images are fitted to A4 pages, with a 150/200/300 DPI resolution choice.

## Install on the phone

1. Install [Scriptable](https://apps.apple.com/app/scriptable/id1405459188) from
   the App Store. Its listing is free; its in-app purchases are tips.
2. Transfer **both** generated files from your Mac to Files on your phone:
   `build/ios-offline/Converto.js` and
   `build/ios-offline/Converto-offline.converto` (about 24.5 MiB).
3. Keep the launcher local in Scriptable. If Scriptable is configured to keep
   scripts in iCloud Drive, disable that for this setup before importing the
   launcher. Import `Converto.js` as a script, or paste its contents into a new
   Scriptable script named **Converto**. No Apple developer account is involved.
4. Run Converto **inside the Scriptable app**. Choose the `.converto` file when
   prompted. The installer verifies its pinned digest, stages the files, checks
   their written contents and promotes the complete local package.
5. Open **Offline setup & diagnostics**. There must be no warning that the
   launcher is cloud-backed or cannot be confirmed locally. Export diagnostics
   and check `launcherLocal`, `localAssetsVerified`, `engineReady` and
   `localSelfTest` are all `true`.
6. The same section shows a Home Screen launch link. In Shortcuts, create a
   shortcut that **opens that URL**, then add it to the Home Screen as Converto.
   Open the full app this way; do not run heavy conversions inside a widget or
   a Shortcuts/Share Sheet extension with its smaller memory allowance.

Initial App Store installation and transferring the package may use internet.
After installation, Converto's code, engine and results use
`FileManager.local().libraryDirectory()/ConvertoOffline`. No essential asset
uses Safari storage, a service worker, temporary storage or a CDN. Input files
must already be local (for example, under **On My iPhone**); an iCloud-only file
cannot be fetched while offline.

Keep Scriptable installed and disable automatic app offloading for this use.
Offloading removes the host's executable and would require a download before
it could run again. For strict device-only retention, also exclude Scriptable
from iCloud Drive and device iCloud Backup; those are OS settings, not a
Converto network service. Choose an On My iPhone destination when exporting.

## Required iPhone check

The automated WebKit check passes with HTTP(S) requests blocked and networking
disabled. It exercises the real WASM engine and bridge protocol with mocked
native file pickers. It does **not** establish actual Scriptable/iOS 27 support.

- Enable airplane mode, and separately ensure Wi-Fi is off.
- Cold-launch from the Home Screen icon and wait for **Local PDF engine ready**.
- Import multiple local JPG/PNG files, reorder them, create one PDF and export
  it to an On My iPhone folder. Open it and check every page.
- Merge PDFs. Scan a multi-page PDF, adjust contrast/brightness and confirm all
  pages change, including rotated pages. Keep a copy of the original.
- Cancel a conversion and an export; earlier saved results must remain usable.
- Force-quit Scriptable, relaunch while offline, select a saved PDF and export.
- Reboot the phone and repeat the offline cold launch/import/export.
- Export the diagnostic JSON. It contains runtime status, not document names,
  paths or contents. Report any error message and which step failed.

Removing the host or deleting its files removes availability, as with a native
app. Future major iOS/host updates may need compatibility testing. This route
has no personal-development signature that expires after seven days.

## Prototype limits

The first build supports JPG, PNG and unprotected PDF inputs, not every native
tool/format. It rejects input selections above 96 MiB per job and limits rendered
pages to 16 million pixels. Practical input limits still need phone testing;
large selections cross the native bridge in one response and may need a lower
ceiling on the device. Oversized
pages ask for a lower resolution. Results stay in the local Saved PDFs list
(the most recent twenty are shown) until removed through the host's storage.
The prototype does not automatically delete results or originals. Keep exported
copies outside Scriptable for long-term personal archiving.

## Build and test

From `prototypes/ios-offline`:

```sh
npm ci
npm run build
npx playwright install webkit
npm test
```

The build downloads the pinned PDF engine assets only if absent, verifies the
package's published SHA-256 hashes, bundles all runtime code locally, and writes
the launcher, package and manifest under `build/ios-offline`. Build-time network
access is separate from conversion runtime. Node 26 is used for the tests.

The test run covers real JPGs, page order, four-page scans, rotation and page
sizes, actual output pixels, malformed input, hard worker cancellation,
cancelled export, fresh app state, package tampering and interrupted install,
including a fresh launch after process death between installation pointer moves.
Phone/wide render captures and the current artifact manifest are in the build
directory. Native Flutter sources are unchanged by this prototype.

Implementation details: the pinned engine has the same binary lane protocol as
the native adapter. Its synchronous read/write callbacks use owned byte arrays,
so there is no OPFS/JSPI dependency. WebKit local-file workers cannot read blobs
like a normal page: image decoding happens on the page, decoded bitmaps transfer
to the worker, and PNG encoding uses in-memory compression streams. Heavy PDF
and pixel work remains in the worker, which can be terminated on cancellation.

Primary API references: [local storage](https://docs.scriptable.app/filemanager/),
[local WebView](https://docs.scriptable.app/webview/),
[module file path](https://docs.scriptable.app/module/),
[Files picker](https://docs.scriptable.app/documentpicker/),
[launch URLs](https://docs.scriptable.app/urlscheme/),
[iPhone offloading](https://support.apple.com/en-us/108429).
