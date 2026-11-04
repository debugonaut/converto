# Offline Feature Parity Implementation Plan

> **For agentic workers:** Use executing-plans inline, then one fresh whole-branch review. The user approved the milestone and roadmap; no further implementation-method approval is needed.

**Goal:** Ship the approved first milestone as tested free offline Android and macOS previews.

**Architecture:** Extend the existing PDF adapters and transactional GUI executor. Keep capability checks outside widgets, typed page-layout options outside the generic options map, and secondary credentials/images separate from document intake. Preserve existing tool behavior by default.

**Tech Stack:** Flutter/Dart, existing pdf_manipulator 5.0.1 and pdf/image packages, native document bridges, optional installed desktop Tesseract.
**Spec:** `docs/superpowers/specs/2026-11-03-offline-feature-parity-design.md`

## Global constraints

- Zero fees, accounts to run, runtime downloads, uploads or hosted services.
- Sources are read only; outputs use private staging and complete-batch publication.
- Passwords and credential paths remain run-local and never enter history/preferences.
- Desktop OCR uses installed Tesseract; mobile OCR reports unavailable before Run.
- Preserve native charcoal/amber design, phone layouts and explicit Run.
- Keep changes local; no public push, merge, purchase or application replacement.

## Review focus

- Rotated and cropped pages: preview placement must match exported image/text positions.
- PDFs with empty, unsupported or missing image/form appearances: no silent loss or fake successful extraction.
- Output formats differ from input: HTML/TXT/original embedded-image extensions survive naming and mobile export.
- Cancelled credential/logo pickers and wrong signing passwords: preserve earlier selection and publish no partial output.
- Helper-disabled and mobile hosts: no desktop Process invocation, inaccurate capability state or runtime fetch.

## Task 1: PDF adapters and advanced options

Files: create `lib/models/pdf_layout_options.dart`, `lib/services/pdf/pdf_extended_tools.dart`, `test/unit/pdf_extended_tools_test.dart`; modify `lib/services/pdf/pdf_engine.dart`.

Interfaces: `PdfExtendedTools.clean`, `flatten`, `extractImages`; validated `PdfLayoutOptions` for page expression, position, start number and image stamp dimensions. Extend PdfEngine watermark/pageNumbers with backward-compatible defaults, and PDF HTML conversion with explicit layout choice.

- [ ] Write failing output-level tests: flatten real fields/stamps, selected sanitization, embedded images versus rendered pages, selected-page numbers, watermark/image bounds on rotated pages and invalid parameters.
- [ ] Run focused tests and inspect expected missing-feature failures.
- [ ] Implement adapters with handle disposal and atomically staged writes; enforce unsupported-appearance errors.
- [ ] Run focused tests and the existing PDF/converter regressions; commit.

## Task 2: App execution and capability policy

Files: modify `lib/models/gui/tool_definition.dart`, `lib/services/gui/gui_executor.dart`, `lib/services/gui/workspace_validation.dart`; create `lib/services/gui/tool_capabilities.dart`, `test/unit/feature_parity_test.dart`.

Interfaces: six ToolIds `compare`, `repair`, `clean`, `sign`, `ocr`, `flatten`; `ToolCapabilities.detect/check` returns a user-facing unavailable reason or null, usable by both UI and executor. Comparison yields one HTML report; OCR yields TXT or searchable PDF; image extraction preserves its true extension.

- [ ] Write and run failing transactional tests for exactly-two comparison, report export, repair/clean, flatten, image extraction, size splitting, invalid signing inputs and mobile/helper-disabled capability decisions.
- [ ] Integrate existing engines and Task 1 adapters inside private GUI staging with progress/cancellation and accurate output-name extensions.
- [ ] Add validation for page scope, required credentials, flatten/clean selections and conditional numeric options.
- [ ] Run unit suite and existing GUI acceptance checks; commit.

## Task 3: Native app controls, secondary file selection and previews

Files: modify workspace/catalog/icons, mobile document APIs and native bridges; create `lib/ui/widgets/extended_pdf_options.dart`, `lib/ui/widgets/pdf_stamp_preview.dart`, `lib/services/gui/secondary_file_picker.dart`, `test/widget/feature_parity_test.dart`; correct PRODUCT.md platform metadata.

Interfaces: secondary picker accepts P12/PFX or JPG/PNG and returns a single run-local path; widget accepts options/field callbacks and capability status. Stamp preview shares the page-geometry transform with export. Existing result open/export supports HTML/TXT/images.

- [ ] Write and run failing phone/desktop widget tests for tool discovery, compare count, OCR unavailability, conditional controls, secret clearing, secondary-picker cancellation and preview layout.
- [ ] Implement six workflows, split mode, image extraction mode, HTML layout, page numbering and text/image watermark settings without enlarging generic conversion intake to keys/logos.
- [ ] Read craft-floor immediately before UI changes, preserve visual authority, verify phone/large-text/desktop renders and fix observed issues.
- [ ] Run widget suite and analyzer; commit.

## Task 4: Acceptance, packaging and independent review

Files: extend `tool/audit_gui.dart`, audit documentation and README; bump shared version coherently to 1.2.0+3; update packaging metadata only where required.

- [ ] Add synthetic real-engine acceptance for each new operation, report content, controlled OCR, signing, cleanup, flatten and extraction. Unsupported OCR is an explicit capability result, not an OCR pass.
- [ ] Run full Flutter tests, analyzer, expanded GUI acceptance, relevant platform bridge/packaging checks and offline iOS regression suite.
- [ ] Build local Android split APKs and macOS release. Audit outputs and package into clearly versioned local handoff files. Preserve old friend-test APK until the new APK is verified.
- [ ] Dispatch one fresh read-only whole-branch reviewer with the most capable available model. Fix material findings with regression tests and rerun affected suite/builds.
- [ ] Record source/artifact hashes, passed checks and pending actual-device/Windows/Linux work. Keep branch local and hand off files; do not claim full roadmap or iOS parity.

## Execution ledger

Baseline `14ebdf2`; working branch `codex/offline-feature-parity`.
Plan self-review: each approved milestone-one requirement maps to a task above.
Task 1 layout/options are consumed by Tasks 2–3; Task 2 capability and output rules are consumed by Task 3; Task 4 checks the resulting shipped paths. No conflicting signatures found in pre-flight.

Ruling: continue in the existing dedicated feature branch, inline. The user's explicit milestone approval authorizes the implementation; additional workflow-choice confirmation would be redundant. Upstream skill helper scripts are not installed, so keep task/test/commit evidence in this committed ledger instead of inventing local tool scripts.

Task 1: complete — new PDF adapters and layout model; focused PDF/converter suite 18/18 passed after the expected missing-API failures. Image stamps verified at all four rotations. The bundled text extractor omits its newly stamped font, so numbering is checked by the actual PDF text operator and rendered page differences instead of assuming extraction fidelity. Synthetic output was visually inspected.

Task 2: complete — all native unit tests 155/155 passed. Nine new executor/capability regressions cover the six tools, real standalone HTML, actual embedded image types, naming, invalid credentials, transactional cleanup and size splitting. The existing CLI keeps strict maximum-size behavior; the GUI explicitly retains oversized single pages and reports them.

Task 3: complete. Added the native controls, temporary credential cleanup and a real rendered watermark preview. The regression suite covers enlarged text, invalid and inactive page ranges, cancelled selection, clearing secrets and page navigation. Offscreen phone and desktop renders passed.

Task 4: version 1.2.0+3 is set across the Flutter app, CLI and Node launcher.
The independent review found residual associated files and page actions after
cleanup, dropped annotation appearances and widgets during flattening, and
placement outside rotated crop boxes. Cleanup now checks the rewritten object
headers before publishing. Flattening checks annotation appearances and refuses
annotation-only flattening when a PDF has editable widgets. Stamps use the
displayed crop box. The added fixtures cover all four rotations and verify that
unsafe inputs produce no output.

Flutter analysis is clean. The Flutter suite passed 194 tests with one
platform-specific skip. All 45 real-engine executor checks passed, including
Tesseract OCR and signing with a synthetic certificate. Independent pypdf checks
confirmed the clean and flatten outputs. The Node launcher and Python packaging
suites passed 1 and 26 tests respectively.

The three audited Android APKs are in `build/releases/1.2.0/android/`. Package
hashes, ABI, version codes and signature checks are in
`build/releases/1.2.0/android-verification.json`. The ARM64 APK kept the prior
test signer and upgraded 1.1.0 on an Android 36 emulator. It cold-launched in
airplane mode. The 1.1.0 APKs are still available.

The local macOS build requires full Xcode. The existing CI workflow covers
macOS, Windows and Linux. Native packages are pending publication approval for
the source preview. The Scriptable suite passed 11 checks with networking
disabled. The package is available in `build/ios-offline/`, pending Files
import/export and offline cold launch after reboot on the physical iPhone.
