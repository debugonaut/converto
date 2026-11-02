# Free offline feature audit — 3 November 2026

Baseline: `be38201fd96f5e91c6ad7c59fd696ba5430720d2`.

The comparison uses the current official [iLovePDF catalog](https://www.ilovepdf.com/)
and [Smallpdf catalog](https://smallpdf.com/pdf-tools). It compares advertised
workflows with inspected Converto source and local acceptance checks. It does
not establish equivalent output quality, performance, subscription entitlements,
or successful use of either competitor on a physical device.

## Findings

Converto has 20 app tools and 25 CLI operations. Its biggest immediate gap is
discoverability: several existing engines have no app workflow. There are also
substantial genuinely missing features, particularly additive PDF editing,
interactive forms, handwritten signatures, camera capture and mobile OCR.

The free iOS delivery is a separate three-tool Scriptable prototype. It must
not be counted as the native app's complete tool set. User feedback confirms
that the shared Android APK works quickly on a friend's device; it does not
confirm that every Android operation or the iOS prototype has passed device tests.

Legend: **App** = native desktop and Android interface; **CLI** = terminal only;
**partial** = narrower workflow or fidelity/availability limits; **missing** =
no user-facing implementation found. Library APIs alone do not count as shipped
features. All native iOS entries remain unsigned preview capabilities, separate
from the fee-free Scriptable route.

## Feature comparison

| Workflow | Competitor coverage | Converto native app / CLI | Free iOS prototype | Action |
|---|---|---|---|---|
| Combine PDFs and images | Both | App; ordered PDF/image merge | PDFs only; separate images-to-PDF | Retain; extend iOS mixed inputs later |
| Multiple images into one PDF | Both | App; combined default and separate option | JPG/PNG combined | Retain; add page layout controls |
| Split by pages/ranges | Both | App | Missing | Port page operations to iOS |
| Split to a target size | Additional Converto workflow; not assumed from competitor catalogs | CLI; app has only count/ranges | Missing | Expose existing size splitter |
| Delete/extract/reorder/duplicate pages | Both | App organizer and extractor | Missing | Retain native; extend iOS |
| Rotate selected pages | Both | App organizer per-page rotations; global rotation tool | Missing | Retain native; extend iOS |
| Crop page margins | Both | App; common margins | Missing | Add selected-page scope; extend iOS |
| Compress PDF | Both | App; four presets and keep-smaller behavior | Missing | Retain; extend iOS after engine proof |
| PDF pages to images | Both | App PNG/JPG; generic converter includes WebP with helper | Missing | Extend iOS PNG/JPG |
| Extract embedded images | Both distinguish extraction from rendering | Missing app/CLI adapter; bundled library exposes it | Missing | Add a distinct extraction mode/tool |
| PDF to plain text | Core extraction workflow | App for selectable text | Missing | Extend iOS |
| PDF to Markdown/HTML | iLovePDF Markdown; HTML conversion/extraction workflows vary | Generic Convert files already exposes MD/HTML; CLI has layout mode | Missing | Do not duplicate tools; expose HTML layout choice |
| PDF to Word/Excel/PowerPoint | Both | App; complex layout/table fidelity needs more fixtures | Missing | Improve fidelity evidence, not just tool count |
| Word/Excel/PowerPoint to PDF | Both | App; helper or simplified built-in paths | Missing | Surface platform limits before Run |
| TXT/RTF/ODT/CSV to PDF | Smallpdf extended catalog | Registered native inputs; some require local desktop helper | Missing | Keep supported paths; capability-aware intake |
| ODS/Pages/HWP/EPUB to PDF | Smallpdf extended catalog | Not registered; ODP is already registered with helper | Missing | Separate offline format research and fixtures |
| ZIP containing documents to PDF | Smallpdf extended catalog | Missing; dropping folders is shallow intake, not archive conversion | Missing | Bounded safe archive intake, not arbitrary extraction |
| Local HTML to PDF | Both | HTML is output only; not a registered source | Missing | Separate local renderer; forbid remote asset loading |
| Remote webpage URL to PDF | Both web workflows | Missing | Missing | An offline tool can accept saved local content, not fetch a URL |
| Text watermark | Both | App; limited placement controls | Missing | Expose placement/page selection |
| Image/logo watermark | iLovePDF explicitly supports image stamps | Missing adapter/UI; bundled library supports image stamps | Missing | Add previewed placement and page selection |
| Page number layout | Both | App and CLI both use a fixed preset | Missing | Extend adapter with start number, range and placement |
| Password protection/unlock | Both | App; unlock requires the supplied password | Missing | Retain; no password-cracking claim |
| Text redaction | Both | App; whole-span matching can remove neighboring text | Missing | Retain with clear scope; add stronger fixtures |
| Region/image redaction | Competitor redaction workflows | Missing app; library exposes destructive region redaction | Missing | Real removal and full rewrite; never a black overlay |
| Metadata inspection | Common document workflow | App/CLI | Missing | Extend iOS |
| Remove metadata/active content | Repair/security workflow | CLI repair sanitize option only | Missing | Add an app workflow |
| Repair malformed PDFs | iLovePDF | CLI only | Missing | Expose engine; no promise to restore missing bytes |
| Compare PDFs | iLovePDF | CLI text/pixel comparison and standalone HTML report | Missing | Add two-file app workflow |
| OCR to text/searchable PDF | Both | CLI needs separately installed Tesseract; no app flow; unavailable on mobile | Missing | Desktop UI first; bundled mobile OCR separately |
| PDF/A | Both | App; independent conformance validation still pending | Missing | Add a validator fixture set; do not claim certified compliance |
| Add text/images/shapes/highlights/freehand | Both | Missing PDF editor; existing Image editor edits image files | Missing | Separate page-aware additive editor |
| Modify existing PDF text | Smallpdf editing ecosystem | Missing | Missing | Separate fidelity research; additive overlays are not text replacement |
| Fill existing PDF form fields | Both | Missing app; library exposes form read/write | Missing | Add field-aware filling with read-back tests |
| Create interactive form fields | iLovePDF | Missing app | Missing | Separate form-authoring workflow |
| Flatten forms/annotations | Smallpdf | Missing app/CLI adapter; library supports flattening | Missing | Add explicit flatten tool; not a security lock |
| Draw/import a visual signature | Both | Missing | Missing | Local visual signature placement, distinct from certificates |
| Certificate-based document signing | iLovePDF signing ecosystem | CLI only, local PKCS#12 or PEM | Missing | Add app credential picker; no account or paid CA required to self-sign |
| Request others' signatures / audit service | Both signing ecosystems | Missing | Missing | Keep local file exchange; no hosted identity/timestamp service |
| Scanned-style PDF / contrast | Both scanning ecosystems | App; all-page contrast/brightness/BW | Implemented | Retain; originals preserved |
| Camera document scanner, perspective/deskew | Both mobile ecosystems | Missing camera capture; importing camera photos is not a scanner | Missing | Separate on-device capture and geometry pipeline |
| PDF reading/printing/sharing | Both | Local preview and external open/export; not a full document reader | Export saved PDFs; first-page preview | Extend reader/navigation and native share/open integration |
| Incoming Android share/open-with | Mobile document workflow | Missing; current provider is outbound only | Not applicable to Scriptable | Add explicit import-only intent handling |
| Reusable chained workflows | iLovePDF; Smallpdf promotes chained operations | App has Use result in…; no saved recipes | Missing | Save explicit local recipes; no automatic background watchers |
| AI chat/summary/translation/question generation | Both AI catalogs, with different tools | Missing | Missing | Optional local-model research; no cloud API, token bill or silent downloads |

## Important gaps and implementation order

1. **P1 — Honest platform availability.** `ToolDefinition.accepts` checks format
   category, while desktop helper availability is resolved later. Android accepts
   some Office/WebP selections that cannot complete on that platform. Add
   capability-aware explanations before Run. A disabled tool must say what is
   required locally rather than suggesting a download or cloud fallback.
2. **P1 — Existing engines are absent from the app.** Add comparison, repair,
   sanitization, document certificate signing and desktop OCR using the existing
   executor/transaction path. `PdfEngine.compare`, `repair`, `sign`, and `ocr`
   already exist. OCR stays explicitly unavailable on mobile until bundled.
3. **P1 — Document editing and forms are real missing capabilities.** Implement
   additive annotations, forms, flattening and visual signatures as bounded
   workflows. Filling a field, replacing content and painting over content are
   different operations. Test PDF structure and visible output.
4. **P1 — Scanned input and mobile OCR are incomplete.** Contrast controls are
   shipped; searchable text, camera capture, perspective correction and deskew
   are not. They need bundled free engines/models and device memory testing.
5. **P1 — iOS hosting needs a physical-device result.** The current route is
   packaged and locally verified but the native WebView, Files providers,
   launcher locality and offline reboot have not been confirmed on the phone.
6. **P2 — Advanced options and format fidelity.** Expose size splitting, image
   extraction, watermark layout, page numbering and page scope. Expand Office,
   PDF/A and format fixtures independently of interface coverage.

## Source evidence

- Catalog/intake: `lib/models/gui/tool_definition.dart`,
  `lib/core/constants/format_types.dart`.
- Implemented app execution: `lib/services/gui/gui_executor.dart`.
- App controls: `lib/ui/screens/tool_workspace.dart` and
  `lib/ui/widgets/pdf_page_controls.dart`.
- Engine capabilities and limits: `lib/services/pdf/pdf_engine.dart`,
  `lib/services/office_bridge.dart`, `lib/services/converters/`.
- Existing chaining: `lib/ui/widgets/workspace_results.dart`.
- Android inbound/outbound distinction: `android/app/src/main/AndroidManifest.xml`
  and `android/app/src/main/kotlin/com/converto/app/AndroidDocuments.kt`.
- Engine API feasibility: installed `pdf_manipulator` 5.0.1 public `PdfDoc` and
  `PdfEditor` APIs. These do not count as integrated or verified new features.
- Fee-free iOS: `prototypes/ios-offline/README.md` and
  `build/ios-offline/verification.json`.

## Verification performed today

- Existing Flutter suite: **168 passed, 1 skipped**. The skipped Linux-only
  drop-routing check does not run on this Mac. Log:
  `build/audit/2026-11-03-feature-gap-flutter.log`.
- Actual app executor: **33/33 passed**, including all 20 tool IDs, complete PDF
  page export, ranges, cancellation, collision handling and rollback. Evidence:
  `build/audit/gui/results.json` and
  `build/audit/2026-11-03-feature-gap-engine.log`.
- iOS prototype: **11/11 passed**, including actual WASM in isolated offline
  WebKit with mocked Scriptable pickers. Log:
  `build/ios-offline/2026-11-03-tests.log`.
- iOS launcher and 24.5 MiB package still match the reviewed SHA-256 digests.
- No competitor app was benchmarked. No new physical-device or native
  Windows/Linux run was performed. New app features are not implemented yet.

## Delivery and cost

Keep direct APK distribution and the local Scriptable package. There is no
Play Console purchase, Apple membership, paid SDK, server or subscription in
this plan. Release signing can use a free locally generated Android key, but
cannot remove Xiaomi/Play Protect installation checks. Changing that key also
requires a separate update/migration decision for the existing preview users.

The current native charcoal/amber interface is the visual authority. The design
metadata's Platform value is not recognized by the current Impeccable schema;
correcting that documentation to `adaptive` should accompany native UI work,
without treating the existing Flutter app as a website or redesigning it.
