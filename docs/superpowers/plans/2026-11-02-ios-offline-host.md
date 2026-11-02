# Offline iOS Host Prototype Implementation Plan

**Goal:** Deliver an importable, fee-free local Converto prototype for Scriptable
that can prove offline PDF workflows on the user's iPhone 17 Pro / iOS 27.

**Architecture:** A local Scriptable launcher stores a verified package in its
Library directory and opens a local interface. A worker runs the existing PDF
engine's pinned WebAssembly build using byte arrays, with no remote resources.
Native file import/export is a small request/response bridge. This first build
supports the approved image/PDF workflows rather than claiming full-app parity.

**Tech stack:** JavaScript, HTML/CSS, Scriptable APIs, PDF Oxide WebAssembly from
the existing `pdf_manipulator` 5.0.1 dependency, Node tests, headless WebKit.
**Spec:** `docs/superpowers/specs/2026-11-02-ios-offline-free-design.md`
**Execution:** Implement inline in this session; review the complete prototype
with a fresh reviewer after verification. The user has approved the prototype;
no public publishing, App Store purchase, native merge or phone setup is implied.

## Constraints and review focus

- No uploads, telemetry, runtime downloads, signing renewals or paid service.
- App assets and results use local durable Library storage, not iCloud/cache.
- Every engine file is pinned and verified against the existing package hashes.
- Explicitly label this as a prototype and record actual host compatibility.
- Malformed packages must not escape their directory or partly replace a build.
- Malformed/cancelled imports must preserve originals and previous output.
- Cancellation must terminate work; stale completions cannot replace results.
- Large pages must fail with a useful memory-limit message before allocation.
- Every produced PDF must reopen; page order, rotation and dimensions matter.

## Task 1 — Portable engine and worker

Create `prototypes/ios-offline/package.json`, a pinned dependency lock,
`src/engine.js`, `src/worker.js` and `test/engine.test.mjs`.

- [x] Download the two existing upstream WASM assets; verify exact SHA-256.
- [x] Write meaningful failing tests for byte-based image-to-PDF, PDF merge,
  page rendering and malformed input; run them before implementation.
- [x] Implement `createEngine(moduleBytes)` with `imagesToPdf(images)`,
  `mergePdfs(pdfs)`, `inspectPdf(bytes)` and page rendering/scanned PDF methods.
  Return owned byte arrays and release upstream document/builder handles.
- [x] Implement worker request IDs, progress, errors and hard cancellation.
- [x] Verify the actual pinned engine works without fetch, OPFS or JSPI.

## Task 2 — Local installation and native document bridge

Create `src/host.js`, `src/package.js`, `src/sha256.js` and
`test/host.test.mjs`; use narrow fake Scriptable APIs for host contract tests.

- [x] Write failing tests for tampered package bytes, traversal paths,
  interrupted installation, cancelled pickers and colliding output names.
- [x] Implement a launcher that pins package integrity, stages local files,
  promotes a complete version and preserves prior results on failure.
- [x] Implement `pick`, `engine`, `save`, `export` and diagnostic requests;
  guard app-owned paths and use explicit local storage APIs.
- [x] Keep the web view open while serving native requests; close cleanly.
- [x] Verify no essential launch path depends on iCloud-backed script storage;
  document any setup needed on the phone rather than assuming it.

## Task 3 — Usable local workflow

Create `src/index.html`, `src/app.js`, `src/styles.css` and
`test/workflow.test.mjs`.

- [x] Use the existing charcoal/amber identity, phone-friendly controls and
  honest readiness/error states. Bundle the UI with no external asset URLs.
- [x] Implement images to one ordered PDF, PDF merge and Create scanned PDF.
- [x] Include contrast, brightness, color/grayscale/BW, preview, cancellation,
  result retention and local Files export; disable incompatible selections.
- [x] Check real rendered output and page order, not only UI text.
- [x] Include a diagnostic export for runtime/engine status without input data.

## Task 4 — Package, offline verification and handoff

Create `tool/build.mjs`, `README.md`, `THIRD_PARTY_NOTICES.md` and
`test/offline.test.mjs`. Keep dependencies and artifacts ignored locally.

- [x] Produce `build/ios-offline/Converto.js`, a versioned `.converto` package,
  integrity metadata and installation/device-test instructions.
- [x] Run the UI from local files in headless WebKit with HTTP(S) blocked.
  Convert fixtures, scan existing PDFs, export and reopen generated results.
- [x] Inspect screenshots at phone and larger sizes; fix actual layout issues.
- [x] Run relevant Node and browser tests once after final changes.
- [x] Obtain a fresh whole-prototype review and fix material findings.
- [x] Record which checks passed locally and which require the actual phone:
  airplane-mode cold launch, native pickers/export, force quit and reboot.

## Progress

Approved design: local Scriptable prototype. Native application code is outside
the first milestone; the full tool set follows only after hosting is proven.

Tasks 1–4 are complete locally. The fresh whole-prototype review has no
outstanding Critical or Important findings after the recovery fix. The
generated package is about 24.5 MiB; installation and testing on the actual
phone are the next milestone.
Ten Node tests and one complete WebKit workflow pass. The latter runs from
local files with HTTP(S) blocked and networking disabled, using the actual
request queue and native API adapter with mocked file pickers.

Ruling: the published WASM exposes the binary lane, not the older convenience
API — pin the 5.0.1 wire protocol and provide synchronous byte-array callbacks.
This removes OPFS/JSPI and browser storage from the engine's local-file path.

Ruling: WebKit local-file workers cannot decode/read Blob-backed image data —
decode on the page, transfer ImageBitmap, and encode PNG through in-memory
compression streams. Heavy PDF/pixel processing stays in the cancellable worker.

Ruling: Scriptable fileSize uses KB — convert preflight sizes and verify actual
base64 byte lengths. Native mocks follow the documented KB contract.

Ruling: verify the running module.filename with the host's iCloud resource
check, instead of treating a same-named local copy as proof of launcher locality.

Review fix: a process can stop between the two installation pointer moves.
Fresh launches now recover only metadata for the launcher's pinned build,
verify all installed assets, and preserve the recovery record while repairing
the current pointer. A regression reconstructs that state without running the
installer's error handler and rejects corrupt recovery metadata and assets.

An additional asymmetric content probe confirms PDF orientation and dimensions
at 0°, 90°, 180° and 270°. The 96 MiB input ceiling is a guard, not a confirmed
phone capacity; native base64 transfer and practical memory limits need testing.

Actual Scriptable presentation, file-provider behavior, module path, airplane
mode cold launch and reboot remain device checks, not simulated successes.
