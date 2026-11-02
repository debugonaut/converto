# Converto offline iOS prototype

Converto prototype code is Apache-2.0. See the repository LICENSE.

The bundled WebAssembly engine and generated JavaScript come from the existing
pdf_manipulator 5.0.1 release, https://github.com/whuppi/pdf_manipulator.
The build verifies their exact SHA-256 hashes from that pinned package.
PDF Oxide is authored by Yaroslav Fedoseev and contributors, with modifications
distributed by the pdf_manipulator project. Its source marks the bindings
MIT OR Apache-2.0. See https://github.com/yfedoseev/pdf_oxide and the pinned
package's vendored source for complete engine/dependency attribution.

The small binary-lane adapter follows pdf_manipulator's MIT-licensed codec and
host callback protocol. The implementation is scoped to the pinned 5.0.1 wire
format and is verified against the actual engine, not an invented API.

Build-only esbuild and Playwright are MIT and Apache-2.0 respectively and are
not runtime dependencies installed on the phone.

Scriptable is a separate third-party app by Simon B. Støvring. It is not bundled
or redistributed by Converto. Its App Store listing and terms apply separately.
