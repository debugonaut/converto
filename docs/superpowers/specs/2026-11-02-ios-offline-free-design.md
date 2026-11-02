# Fee-free offline Converto on iPhone

Status: the user approved the local Scriptable prototype on 2026-11-02.
Implementation is authorized; actual iOS 27 device validation remains pending.

## Requirement and device

The user has an iPhone 17 Pro running iOS 27. Converto must remain usable
without internet after initial installation, with no subscription, Apple
developer payment, periodic certificate renewal, cloud conversion or upload.
App code, engines, fonts and user-selected local inputs must be on the device.
As with any installed app, removing/offloading the host or manually deleting
its files is outside the offline-availability promise.

## Findings

The existing native preview builds, but free Apple Personal Team provisioning
expires after seven days. SideStore also uses renewable development signing.
The official TrollStore project lists support only through specific iOS 17.0
builds; it does not provide an installation path for this iOS 27 phone.

Two different delivery approaches deserve evaluation:

| Approach | Offline availability mechanism | Main tradeoff |
| --- | --- | --- |
| Local app hosted by Scriptable — recommended first experiment | App assets stored as regular local files in the host's long-term Library directory | Requires installing the free Scriptable app; Converto runs inside that host |
| Installed Home Screen web app | A complete verified asset cache plus a confirmed persistent-storage grant | No helper app, but the grant and browser capabilities must be verified on this phone |

Scriptable is currently free in the App Store, with tip purchases. Its documented
APIs can load local HTML and adjacent assets, run JavaScript, read/write local
long-term storage, and import/export through Files. Those capabilities make a
local Converto package a plausible route, not an already proven replacement.

WebKit also documents persistent storage and an exemption from automatic
eviction for persistent origins. A web app must confirm the grant with
`navigator.storage.persisted()`; requesting persistence alone is insufficient.
Neither approach should be described as an App Store release of Converto.

## Existing-code assessment

The current application is Flutter/Dart and uses native filesystem and PDF
bindings. Importing its `.app` archive into Scriptable cannot make it run.
Approximately forty application files import `dart:io`; converters, storage,
preview and execution APIs currently exchange native `File` objects.

The pinned PDF package has web-safe memory sources/sinks and a WebAssembly
backend. Its web worker and input/output modes require investigation in the
host's local-file context: OPFS, workers, secure contexts and WebAssembly must
not be assumed to work there. The existing scan pixel filter is pure Dart and
can be reused by a portable implementation.

## Proposed first milestone: prove local hosting

Produce an isolated capability probe and a small local-only workflow before
porting the complete interface or claiming parity with the twenty native tools.

1. A small Scriptable launcher imports a versioned local package through Files.
   It installs only validated package paths under `FileManager.local()` Library
   storage. It must never keep essential assets in caches or temporary folders.
2. Verify that the launcher itself is local and launchable without iCloud. Its
   setup instructions must cover disabling cloud-backed script storage when
   necessary. No essential script or asset may require an iCloud download.
3. Load the local interface, bundled code and engine. Report actual worker,
   WebAssembly and input/output capabilities. A missing capability is a failed
   probe, not a reason to fetch a remote engine or substitute cloud processing.
4. Test native Files import/export and exchange document bytes across a narrow
   host bridge. Only selected inputs and app-owned results are accessible.
   Originals remain read only; cancellation leaves existing results intact.
5. Exercise multiple JPG/PNG inputs into one ordered PDF, PDF merge, and scanned
   PDF rendering with contrast/brightness. Export a readable local result.
   A reduced probe is not the complete app and must say which tools it supports.
6. Package all code, engines and fonts locally. Block external HTTP(S) resource
   requests in Converto's view and exclude download/update calls from runtime.
   Updates are an explicit later local-package import.

Use a Converto Home Screen shortcut that launches the local host workflow. It
must open the foreground app rather than run heavy conversions in a widget or
Shortcuts extension with a smaller memory budget. Preserve the current
charcoal/amber identity when the full app UI is adapted.

## Validation and decision

Automated checks should cover package path validation, complete local assets,
request blocking, export integrity, page order, cancellation and scan output.
An isolated browser test with network disabled can validate the portable core,
but cannot establish Scriptable compatibility.

The user's actual phone must then pass: initial local install, airplane-mode
cold launch, import/convert/export, force-quit/relaunch and reboot/relaunch.
Record iOS and host versions, engine loading and any memory limits. A native
simulator build of our Flutter runner is not evidence for this new host route.

If local hosting fails on an essential engine API, document the precise failure
and evaluate the Home Screen web route. That route must install every asset,
verify content hashes, confirm persistent storage, and pass the same offline
cold-start tests. It must never silently claim durable offline readiness when
the persistence grant is absent.

Only after the delivery mechanism passes should the full converter/tool set be
ported through a byte-oriented platform boundary. Maintain a capability matrix;
do not label a partial prototype as full Converto. Existing desktop and native
mobile packages stay available while this route is evaluated.

## Primary references

- [Apple Personal Team limits](https://developer.apple.com/help/account/basics/about-your-developer-account)
- [SideStore's signing model](https://docs.sidestore.io/docs/faq)
- [Official TrollStore compatibility](https://github.com/opa334/TrollStore)
- [Scriptable App Store listing](https://apps.apple.com/us/app/scriptable/id1405459188)
- [Scriptable local WebView](https://docs.scriptable.app/webview/)
- [Scriptable local and long-term storage](https://docs.scriptable.app/filemanager/)
- [Scriptable Files picker](https://docs.scriptable.app/documentpicker/)
- [Scriptable launch URLs](https://docs.scriptable.app/urlscheme/)
- [WebKit persistent storage and eviction](https://webkit.org/blog/14205/news-from-wwdc23-webkit-features-in-safari-17-beta/)
- [WebKit storage-grant policy](https://webkit.org/blog/14403/updates-to-storage-policy/)
