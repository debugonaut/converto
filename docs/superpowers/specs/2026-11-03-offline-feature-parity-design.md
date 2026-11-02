# Free offline feature expansion

Status: proposed for user review. The user authorized the comparison and feature
work; this document makes the new implementation scope concrete. The required
design approval has not yet been received.

## Goal and constraints

Close the practical gaps found in
`docs/audit/2026-11-03-feature-parity.md` while retaining local processing,
zero fees, no accounts to run Converto, no quotas, explicit Run, preserved source
files and recoverable outputs. Build/setup may obtain free dependencies; the
installed app must not download engines, fonts or models at runtime.

The user has an iPhone 17 Pro / iOS 27. Android has a successful informal user
test. The fee-free iOS host still needs a physical-phone result. Desktop and
Android share Flutter/Dart; fee-free iOS is a separate Scriptable/WASM host.

## Approaches considered

1. **Recommended: staged offline parity.** Integrate existing engines first,
   add bounded document editing/forms next, then bundle mobile capture/OCR and
   extend the verified iOS host. This produces useful tested releases while
   keeping genuinely missing capabilities visible in the matrix.
2. **All platforms and all competitor labels at once.** Larger simultaneous
   native/JavaScript changes, uncertain iOS hosting and weaker ability to
   distinguish a real implementation from a renamed or limited tool. Rejected
   as the implementation order, not as an excuse to omit the gap inventory.
3. **iOS hosting first, then native features.** Useful if the phone probe fails,
   but otherwise delays straightforward Android/desktop improvements. Keep the
   iPhone test in parallel with milestone one; change order if evidence requires.

## Milestone one — make existing offline capability accessible

This is the first implementation cycle, not a claim of complete competitor
parity. Add six app workflows:

- **Compare PDFs:** exactly two ordered PDF inputs; normalized text and sampled
  visual difference results; one standalone HTML report with embedded assets,
  export/open support and clear limitations. Report assets must not require
  sibling directories, external URLs or internet access.
- **Repair PDF:** rewrite cross-reference structure into a new file; optional
  supplied password. Do not claim recovery of missing content or retention of
  a pre-existing digital signature after rewriting.
- **Clean PDF:** separate controls for metadata, embedded files and JavaScript;
  safe defaults and a concise description of what the new file removes.
- **Certificate signing:** select a local PKCS#12/PFX bundle, enter its password
  for this run, and optionally enter reason/location. No stored credentials,
  uploaded key, online timestamp or assertion of a trusted identity. Preserve
  the existing CLI PEM option; the first app flow uses one credential file.
- **OCR PDF:** desktop UI over local Tesseract, with language, resolution and
  text/searchable-PDF output. Capability detection explains a missing helper.
  The Android/native-iOS app must not show a working OCR action backed by
  desktop Process.run; show its honest unavailable state until milestone three.
- **Flatten PDF:** flatten selected forms and/or annotations using the bundled
  engine, retaining visible appearances. State that flattening does not encrypt
  the document or make its content impossible to edit.

Also extend the app's controls and narrow engine adapters:

- Split by maximum size in addition to the existing count/ranges modes. Report
  when a single page cannot fit the requested target; never silently drop it.
- PDF-to-images offers page rendering versus embedded-image extraction. Output
  names encode page/image order, preserve genuine image formats, and disclose
  that masks/filters may require decoding. Rendering behavior stays available.
- Page numbers gain page range, start number and placement parameters using
  the bundled watermark primitives; keep the current preset as the default.
- Watermarks expose placement and page selection; add local image/logo stamps
  with opacity and an accurate preview when the image-stamp probe passes.
- Generic PDF-to-HTML exposes its existing image-layout mode; Markdown remains
  available through Convert files without another duplicate catalog tile.
- Capability-aware input and Run validation distinguish bundled operations,
  installed desktop helpers and unavailable mobile features before processing.

### Architecture

Extend `ToolId`, definitions, icons and workspace options. Route execution
through `GuiRequest`/`GuiExecutor` with private staging, cancellation checkpoints,
output naming, source protection and batch rollback. Do not implement a second
conversion path in widgets. Small engine adapters for forms/flattening and image
extraction belong under `lib/services/pdf/`; capability decisions belong in a
shared service usable by intake and execution.

Comparison is a two-input transaction rather than the executor's per-file loop.
Outputs must carry their actual extension through naming, validation, preview,
sharing and Android provider MIME handling. Add typed validated options where
new compound settings would otherwise enlarge the workspace's loose map.

Local credential selection is distinct from document intake, so P12/PFX files
do not become generic convertible documents. Credentials and passwords must
not enter history, preferences, metrics, diagnostic exports or persisted recipes.

Preserve the current charcoal/amber native interface, search, categories and
phone/tablet layouts. Use platform-appropriate pickers, accessible labels,
keyboard operation, sufficient touch targets and inline validation. Additions
should follow the existing tool flow rather than a new navigation system.

### Acceptance

Use synthetic PDFs/images/certificates only. Check output content, page order,
geometry, exported file type and reopening, not only success messages.

- Comparison detects changed text, changed pixels and added/removed pages;
  its exported report renders without networking.
- Repair reopens a deliberately malformed but recoverable fixture. Sanitizing
  removes the selected metadata/actions/attachments while preserving pages.
- Signing verifies that a signature exists; a self-signed chain is labeled
  unverified, and wrong credentials leave no published output.
- OCR uses a controlled readable scan when Tesseract is present; missing helper
  and mobile capability states are tested explicitly, not counted as OCR passes.
- Flattened field/annotation appearances render correctly and no longer remain
  interactive. Reject or explain unsupported appearances rather than silently
  removing visible values.
- Embedded-image extraction checks actual image headers and image count, while
  rendering mode still exports every PDF page. Size splitting retains all pages.
- Watermark/page-number placement is checked on asymmetric rotated fixtures.
- Cancellation, collision handling, source preservation and batch rollback
  continue to pass for new workflows. Test narrow/large-text and desktop layouts.

Build a fresh local Android APK and macOS preview after the checks pass. Prepare
the Windows/Linux workflow changes; report those packages as pending until
their native runners actually complete. Do not publish source or trigger public
distribution under the earlier mobile-only approval. A separate concrete
publication approval is needed if remote runners require a source push.

## Milestone two — document editing, forms and workflows

Separate specs/cycles cover: page-aware added text/images/shapes/highlight/ink;
existing AcroForm filling and interactive form authoring; drawn/imported visual
signatures; destructive region redaction; saved explicit local tool recipes;
and reader/share/open-with improvements. A visual signature is distinct from
certificate signing. Editing existing text is a further fidelity task; adding
an overlay must never be presented as replacing the original text securely.

Reuse PDF geometry models across previews and exports. Define rotation/crop
transforms before building editing controls, keep undo/redo in the local draft,
and publish changes only on explicit export. Redaction requires extraction and
render verification after a full rewrite, including scans and embedded images.

## Milestone three — mobile scan/OCR and fee-free iOS expansion

First obtain the Scriptable device diagnostic and airplane-mode cold-launch,
Files import/export, force-quit and reboot results. Current ready artifacts are
`build/ios-offline/Converto.js` and `Converto-offline.converto`; both match their
reviewed digests. No Apple developer payment or weekly signing is introduced.

After hosting passes, port and test page operations, extraction, compression,
watermarks, protection/unlock and metadata through the byte-based WASM boundary.
Maintain per-tool capabilities instead of claiming automatic Flutter parity.
Chunk imported document data if device testing shows native bridge pressure.

Camera capture/perspective/deskew and bundled OCR are separate engine projects.
Use free distributable native/WASM code and explicitly bundled language data;
include licenses and avoid first-use model downloads. Ship only after offline
device tests cover image orientation, multilingual fixtures, searchable text
alignment, memory pressure and cancellation. Do not promise all languages.

## Remaining research, never disguised as completed work

Improve complex Office conversion and independently validate PDF/A. Investigate
saved local HTML, ODS/EPUB/Pages/HWP and archive input with exact format fixtures,
bounded extraction and disabled remote resources. Some formats may require a
separate optional free desktop bundle rather than fitting the mobile core.

Cloud collaboration, remote URL fetching and hosted signature identity services
cannot form an offline workflow. Local AI summarization/chat/translation could
be free, but needs separate explicit model-size/hardware and redistribution
decisions; do not add an online API or silently download multi-gigabyte models.

## Self-review

The audit distinguishes available, limited, CLI-only and missing capabilities.
Milestone one is bounded and uses existing native architecture. Further cycles
are explicit rather than implied complete. Every proposed addition has a
local-only boundary and an output-level acceptance requirement. Physical iOS,
Windows/Linux builds, full Office fidelity and PDF/A validation are not claimed
from local Mac/WebKit tests. No paid distribution account is required.
