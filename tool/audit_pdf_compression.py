#!/usr/bin/env python3
"""Compress PDF acceptance audit through the desktop worker and terminal."""
import argparse
import collections
import functools
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import random
import re
import select
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageStat
import pymupdf as pdf

ROOT = Path(__file__).resolve().parents[1]
LEVELS = ("screen", "ebook", "print", "lossless")
ESC = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def digest(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def raster(image, format="PNG", **options):
    stream = io.BytesIO()
    image.save(stream, format, **options)
    return stream.getvalue()


def fixtures(directory, env, photos):
    directory.mkdir()
    files = {}

    def save(name, document, **options):
        path = directory / f"{name}.pdf"
        document.save(path, **options)
        document.close()
        files[name] = path

    rng = random.Random(2016)
    gradient = Image.linear_gradient("L").resize((1600, 1050)).rotate(90, expand=True).resize((1600, 1050))
    texture = Image.frombytes("L", gradient.size, rng.randbytes(gradient.width * gradient.height))
    motif = ImageOps.colorize(Image.blend(gradient, texture, 0.13), "#18314f", "#ead471")
    for x in range(34, 1560, 81):
        ImageDraw.Draw(motif).line((x, 54, 1600 - x, 1012), fill="#ffa652", width=4)
    photo = motif
    if photos:
        with Image.open(photos[0]) as image:
            photo = ImageOps.exif_transpose(image).convert("RGB").resize((1850, 1240), Image.Resampling.LANCZOS)

    def photo_page(document, data, label="", width=612, height=792):
        page = document.new_page(width=width, height=height)
        page.insert_image(pdf.Rect(56, 105, width - 56, height - 90), stream=data)
        if label:
            page.insert_text((56, 75), label, fontsize=18)
        return page

    doc = pdf.open()
    page = doc.new_page()
    page.insert_text((60, 65), "Already compact PDF", fontsize=16)
    page.draw_rect(pdf.Rect(59, 70, 240, 71), color=(0, 0.3, 0.9))
    save("tiny-vector", doc, garbage=4, deflate=True, use_objstms=1)

    doc = pdf.open()
    photo_page(doc, raster(photo), "Full page photo")
    photo_page(doc, raster(photo.transpose(Image.Transpose.FLIP_LEFT_RIGHT), "JPEG", quality=100), "High quality JPEG")
    save("photo-heavy", doc)

    for index, path in enumerate(photos[1:], start=2):
        with Image.open(path) as image:
            doc = pdf.open()
            photo_page(doc, raster(ImageOps.exif_transpose(image).convert("RGB").resize((1850, 1240))), f"Photo {index}")
            save(f"photo-{index}", doc)

    scan = Image.new("L", (1550, 2050), 248)
    draw = ImageDraw.Draw(scan)
    draw.text((85, 84), "Accounts payable statement", font=ImageFont.load_default(70), fill=10)
    for row in range(27):
        y = 190 + row * 54
        draw.text((90, y), f"Line {row:02}    Invoice 7301     Amount {row + 7}.50    Audit reference", font=ImageFont.load_default(28), fill=5)
        draw.line((85, y + 34, 1465, y + 34), fill=128, width=2)
    for name, color in (("scan-gray", scan), ("scan-bilevel", scan.convert("1"))):
        doc = pdf.open()
        photo_page(doc, raster(color))
        save(name, doc)
    doc = pdf.open()
    p = photo_page(doc, raster(scan))
    p.insert_text((95, 180), "Searchable OCR transcription Accounts payable Invoice 7301", fontsize=10, render_mode=3)
    save("searchable-scan", doc)

    doc = pdf.open()
    page = doc.new_page(width=1024, height=600)
    rect = pdf.Rect(105, 65, 855, 555)
    shared = page.insert_image(rect, stream=raster(photo))
    page.insert_image(pdf.Rect(5, 24, 85, 80), xref=shared)
    page.insert_text((15, 40), "First placement", fontsize=10)
    p = doc.new_page(width=500, height=640)
    p.insert_image(pdf.Rect(44, 87, 404, 364), xref=shared, rotate=90)
    p.insert_text((50, 480), "Second placement, rotated and cropped", fontsize=14)
    p.set_cropbox(pdf.Rect(20, 20, 480, 615))
    p.set_rotation(90)
    p.set_trimbox(pdf.Rect(24, 24, 476, 610))
    doc.set_page_labels([dict(startpage=0, prefix="INV-", style="D", firstpagenum=12)])
    save("shared-rotated-cropped", doc, deflate=True, use_objstms=1)

    rgba = motif.convert("RGBA")
    rgba.putalpha(gradient)
    doc = pdf.open()
    page = doc.new_page()
    page.draw_rect(page.rect, fill=(0.1, 0.45, 0.7), color=None)
    page.insert_image(pdf.Rect(70, 130, 560, 570), stream=raster(rgba))
    page.insert_text((60, 92), "Transparent image over solid blue", fontsize=17)
    save("transparency", doc)

    doc = pdf.open()
    photo_page(doc, raster(photo.convert("CMYK"), "JPEG", quality=97), "CMYK photo")
    save("cmyk", doc)
    doc = pdf.open()
    photo_page(doc, raster(scan.quantize(16)), "Indexed image")
    save("indexed", doc)

    doc = pdf.open()
    p = photo_page(doc, raster(photo), "Interactive approval form")
    box = pdf.Widget()
    box.field_name = "approval_reference"
    box.field_type = pdf.PDF_WIDGET_TYPE_TEXT
    box.field_value = "Approved #214"
    box.rect = pdf.Rect(75, 716, 265, 744)
    box.field_flags = pdf.PDF_FIELD_IS_REQUIRED
    p.add_widget(box)
    p.add_text_annot((280, 718), "Approved fixture note")
    p.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(55, 55, 260, 79), "uri": "https://example.com/invoice"})
    p = doc.new_page()
    p.insert_text((60, 80), "Internal bookmark target")
    p.insert_link({"kind": pdf.LINK_GOTO, "from": pdf.Rect(54, 54, 250, 84), "page": 0, "to": pdf.Point(56, 106)})
    doc.set_toc([[1, "Approval", 1], [2, "Invoice details", 2]])
    doc.embfile_add("invoice-data.csv", b"reference,total\n214,17.50\n", filename="invoice-data.csv")
    doc.set_metadata({"title": "Compression audit invoice", "author": "QA fixture", "subject": "Preserve content"})
    doc.set_xml_metadata('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:description>Retain this XMP description</dc:description></rdf:Description></rdf:RDF></x:xmpmeta>')
    save("form-links-bookmarks-attachment", doc, use_objstms=1)

    doc = pdf.open()
    p = photo_page(doc, raster(photo), "Tagged and archived document fixture")
    catalog = doc.pdf_catalog()
    structure = doc.get_new_xref()
    doc.update_object(structure, "<< /Type /StructTreeRoot /K [] >>")
    doc.xref_set_key(catalog, "StructTreeRoot", f"{structure} 0 R")
    doc.xref_set_key(catalog, "MarkInfo", "<< /Marked true >>")
    doc.xref_set_key(catalog, "Lang", "(en-US)")
    doc.set_xml_metadata('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"><pdfaid:part>2</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance></rdf:Description></rdf:RDF></x:xmpmeta>')
    save("tagged-archive-declaration", doc)

    doc = pdf.open()
    photo_page(doc, raster(photo), "PDF with archival output intent")
    intent = doc.get_new_xref()
    doc.update_object(intent, "<< /Type /OutputIntent /S /GTS_PDFA1 /OutputConditionIdentifier (sRGB) >>")
    doc.xref_set_key(doc.pdf_catalog(), "OutputIntents", f"[{intent} 0 R]")
    save("output-intent", doc)

    doc = pdf.open()
    p = doc.new_page(width=720, height=480)
    p.insert_text((45, 70), "English invoice 214", fontsize=18)
    p.insert_text((45, 110), "日本語の請求書", fontname="japan", fontsize=19)
    p.insert_text((45, 155), "中文帐单", fontname="china-s", fontsize=19)
    p.insert_text((45, 200), "한글 청구서", fontname="korea", fontsize=19)
    for row in range(230):
        p.draw_line((30, 250 + row * 0.75), (680, 251 + row * 0.75), color=(0.2, 0.3, 0.6), width=.2)
    save("unicode-vector", doc)

    doc = pdf.open(files["photo-heavy"])
    doc.set_metadata({"title": "Updated in an incremental revision", "author": "Audit"})
    path = directory / "incremental.pdf"
    doc.save(path)
    doc.close()
    with pdf.open(path) as doc:
        doc[0].insert_text((60, 761), "Latest revision marker", fontsize=11)
        doc.saveIncr()
    files["incremental"] = path

    for name, pw in (("password-protected", "sample-user-password"), ("owner-restricted", "")):
        doc = pdf.open(files["photo-heavy"])
        save(name, doc, encryption=pdf.PDF_ENCRYPT_AES_256, owner_pw="audit-owner", user_pw=pw,
             permissions=pdf.PDF_PERM_PRINT)

    doc = pdf.open()
    for index in range(96):
        p = doc.new_page(width=432, height=576)
        p.insert_text((50, 60), f"Batch report {index + 1:03d} of 096", fontsize=16)
        for line in range(8):
            p.insert_text((50, 100 + line * 22), "Readability and page order reference text.", fontsize=11)
    save("96-pages", doc)

    openssl = shutil.which("openssl")
    if not openssl and os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/usr/bin/openssl.exe"
        if candidate.is_file():
            openssl = str(candidate)
    if openssl:
        # Throwaway credentials generated for these synthetic documents only.
        with tempfile.TemporaryDirectory(prefix="converto-pdf-cert-") as scratch:
            key, cert = [Path(scratch) / f"{stem}.pem" for stem in ("key", "cert")]
            kwargs = {"env": env, "cwd": ROOT, "capture_output": True, "check": True, "timeout": 90}
            subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=Converto synthetic PDF audit", "-keyout", str(key), "-out", str(cert)], **kwargs)
            signed = directory / "signed.pdf"
            make_signed_fixture(files["photo-heavy"], signed, cert, key, openssl, kwargs)
            files["signed"] = signed

    files["unicode path"] = directory / "Faktura 料金 #1.PDF"
    shutil.copyfile(files["tiny-vector"], files["unicode path"])
    files["duplicate-name"] = directory / "other" / "tiny-vector.pdf"
    files["duplicate-name"].parent.mkdir()
    shutil.copyfile(files["photo-heavy"], files["duplicate-name"])
    for name, contents in (("empty", b""), ("wrong-content", b"This is a text file."),
                           ("truncated", files["photo-heavy"].read_bytes()[:50])):
        files[name] = directory / f"{name}.pdf"
        files[name].write_bytes(contents)
    return files


def make_signed_fixture(source, target, cert, key, openssl, kwargs):
    # Build the test signature independently of Converto's signing tool.
    # Only the static fixture and a one-day self-signed test certificate are used.
    with pdf.open(source) as doc:
        page = doc[0]
        widget = pdf.Widget()
        widget.field_name = "audit_signature"
        widget.field_type = pdf.PDF_WIDGET_TYPE_SIGNATURE
        widget.rect = pdf.Rect(56, 720, 282, 751)
        added = page.add_widget(widget)
        reference = doc.get_new_xref()
        reserved = "0" * 32768
        doc.update_object(reference, f"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached "
                          f"/ByteRange [0 1111111111 2222222222 3333333333] /Contents <{reserved}> >>")
        doc.xref_set_key(added.xref, "V", f"{reference} 0 R")
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/SigFlags", "3")
        doc.save(target, garbage=0, deflate=True)
    data = bytearray(target.read_bytes())
    claimed = re.search(br"/Contents\s*<(0{32768})>", data)
    if claimed is None:
        raise ValueError("Signature fixture has no reserved contents")
    begin, end = claimed.start(1) - 1, claimed.end(1) + 1
    for placeholder, number in zip((b"1111111111", b"2222222222", b"3333333333"),
                                   (begin, end, len(data) - end), strict=True):
        offset = data.index(placeholder)
        data[offset:offset + len(placeholder)] = f"{number:010d}".encode("ascii")
    covered = key.with_name("covered.bin")
    covered.write_bytes(data[:begin] + data[end:])
    cms = key.with_name("signature.der")
    subprocess.run([openssl, "cms", "-sign", "-binary", "-in", str(covered), "-signer", str(cert),
                    "-inkey", str(key), "-outform", "DER", "-md", "sha256", "-out", str(cms)], **kwargs)
    subprocess.run([openssl, "cms", "-verify", "-binary", "-inform", "DER", "-in", str(cms),
                    "-content", str(covered), "-noverify", "-out", os.devnull], **kwargs)
    signature = cms.read_bytes().hex().encode("ascii")
    if len(signature) > len(reserved):
        raise ValueError("Signature fixture needs a larger placeholder")
    data[claimed.start(1):claimed.start(1) + len(signature)] = signature
    target.write_bytes(data)
    with pdf.open(target) as doc:
        if not len(doc) or doc.is_repaired or doc.get_sigflags() != 3:
            raise ValueError("Signed test fixture could not be opened cleanly")


def geometry(page):
    return (tuple(page.mediabox), tuple(page.cropbox), tuple(page.trimbox), tuple(page.bleedbox),
            tuple(page.artbox), page.rotation, page.get_label())


def catalog(doc, key):
    return doc.xref_get_key(doc.pdf_catalog(), key)[0] != "null"


def screen_frames(doc):
    # Compare text and geometry on every page. Sample the first, middle and
    # last render for the 96-page stress case to bound memory.
    indices = range(len(doc)) if len(doc) < 20 else (0, len(doc) // 2, len(doc) - 1)
    output = {}
    for i in indices:
        pix = doc[i].get_pixmap(matrix=pdf.Matrix(5 / 3, 5 / 3), alpha=False)
        output[i] = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return output


@functools.lru_cache(maxsize=4)
def snapshot(path, password=""):
    with pdf.open(path) as doc:
        needs_pass = bool(doc.needs_pass)
        if needs_pass and not doc.authenticate(password):
            raise ValueError("PDF needs its user password")
        if not doc.is_pdf or not len(doc):
            raise ValueError("PDF has no readable pages")
        widgets = []
        links = []
        notes = []
        page_geometry, text, images = [], [], []
        for page in doc:
            page_geometry.append(geometry(page))
            text.append(page.get_text("text"))
            widgets.append([
                (item.field_name, item.field_value, item.field_type, item.field_flags, tuple(item.rect),
                 doc.xref_get_key(item.xref, "AP")[0] != "null")
                for item in (page.widgets() or [])
            ])
            notes.append([(item.type, item.info.get("content")) for item in (page.annots() or [])])
            links.append([str({k: v for k, v in link.items() if k not in {"xref", "id"}}) for link in page.get_links()])
            images.append([(img["width"], img["height"], img["bpc"], img["colorspace"])
                           for img in page.get_image_info()])
        return {
            "pageCount": len(doc),
            "geometry": page_geometry,
            "text": text,
            "images": images,
            "metadata": {key: doc.metadata[key] for key in ("title", "author", "subject", "keywords")},
            "xfaOrForms": catalog(doc, "AcroForm"),
            "widgets": widgets,
            "bookmarks": doc.get_toc(),
            "notes": notes,
            "links": links,
            "attachments": {name: hashlib.sha256(doc.embfile_get(name)).hexdigest() for name in doc.embfile_names()},
            "tags": (catalog(doc, "StructTreeRoot"), catalog(doc, "MarkInfo"), doc.xref_get_key(doc.pdf_catalog(), "Lang")[1]),
            "xmp": doc.get_xml_metadata(),
            "permissions": doc.permissions,
            "encrypted": needs_pass or bool(doc.metadata.get("encryption")),
            "needsPassword": needs_pass,
            "signatureFlags": doc.get_sigflags(),
            "repaired": doc.is_repaired,
            "renders": screen_frames(doc),
        }


def compare(source, output, level, fixture):
    password = "sample-user-password" if fixture == "password-protected" else ""
    original = snapshot(str(source), password)
    result = snapshot(str(output), password)
    issues = []
    before, after = source.stat().st_size, output.stat().st_size
    identical = digest(source) == digest(output)
    if after > before:
        issues.append("output larger than the input")
    if after == before and not identical:
        issues.append("same size without returning original bytes")
    if result["repaired"]:
        issues.append("output needed reader repair")
    if (fixture in {"signed", "owner-restricted", "password-protected", "tagged-archive-declaration", "output-intent"}
            and not identical):
        issues.append("protected document was rewritten")
    for key in ("geometry", "text", "metadata", "xfaOrForms", "widgets", "bookmarks", "links", "notes",
                "attachments", "tags", "xmp", "permissions", "encrypted", "needsPassword", "signatureFlags"):
        if original[key] != result[key]:
            issues.append(f"{key} changed")
    rendered = {}
    for index, old in original["renders"].items():
        new = result["renders"].get(index)
        if new is None or old.size != new.size:
            issues.append(f"page {index + 1} rendered geometry changed")
            continue
        diff = ImageChops.difference(old, new)
        mse = sum(x * x for x in ImageStat.Stat(diff).rms) / 3
        score = round(10 * math.log10(255 ** 2 / mse), 2) if mse else None
        rendered[index + 1] = score
        if mse and level == "lossless":
            issues.append(f"page {index + 1} pixels changed in lossless")
        if score is not None and score < {"screen": 21, "ebook": 25, "print": 30, "lossless": 0}[level]:
            issues.append(f"page {index + 1} rendered fidelity below preset floor")
    if level == "lossless" and original["images"] != result["images"]:
        before_dims = [[item[:2] for item in page] for page in original["images"]]
        after_dims = [[item[:2] for item in page] for page in result["images"]]
        if before_dims != after_dims:
            issues.append("lossless mode changed image dimensions")
    return {"before": before, "after": after, "identical": identical, "sha256": digest(output),
            "pageCount": result["pageCount"], "imagesBefore": original["images"], "imagesAfter": result["images"],
            "renderPsnr": rendered, "issues": sorted(set(issues))}


def run_gui(cases, command, folder, files, env):
    requests = []
    for case in cases:
        directory = folder / case["name"]
        if case.get("preexisting"):
            directory.mkdir(parents=True)
            (directory / case["preexisting"]).write_bytes(b"Previous user output")
        requests.append(dict(case, directory=str(directory),
                             inputs=[str(files[name]) for name in case["fixtures"]]))
    run = subprocess.run(
        command,
        input="".join(json.dumps(case) + "\n" for case in requests),
        cwd=ROOT, env=env, encoding="utf-8", check=True, capture_output=True, timeout=360,
    )
    replies = [json.loads(line) for line in run.stdout.splitlines()]
    if len(replies) != len(requests):
        raise RuntimeError(f"GUI driver returned {len(replies)} rows for {len(requests)} cases")
    results = []
    for case, response in zip(requests, replies, strict=True):
        outputs = response.get("outputs", [])
        unexpected = []
        directory = Path(case["directory"])
        children = list(directory.iterdir()) if directory.is_dir() else []
        if len(children) != len(outputs) + int(bool(case.get("preexisting"))) or any(p.is_dir() for p in children):
            unexpected.append("staging files or extra output")
        if case.get("preexisting"):
            previous = directory / case["preexisting"]
            if not previous.exists() or previous.read_bytes() != b"Previous user output":
                unexpected.append("overwrote a previous output")
        if case.get("reject"):
            if not response.get("error") or outputs:
                unexpected.append("invalid request succeeded")
        elif case.get("cancel"):
            if not response.get("cancelled") or outputs:
                unexpected.append("cancelled work published an output")
        elif len(outputs) != len(case["inputs"]):
            unexpected.append(response.get("error", "wrong number of outputs"))
        outputs_checked = []
        if outputs and not case.get("reject") and not case.get("cancel"):
            if [response["sources"].get(path) for path in outputs] != case["inputs"]:
                unexpected.append("output order or provenance changed")
            if response["metrics"]["inputBytes"] != sum(Path(path).stat().st_size for path in case["inputs"]):
                unexpected.append("incorrect input byte count")
            if response["metrics"]["outputBytes"] != sum(Path(path).stat().st_size for path in outputs):
                unexpected.append("incorrect output byte count")
            for name, output in zip(case["fixtures"], outputs):
                try:
                    check = compare(files[name], Path(output), case["level"], name)
                    outputs_checked.append(check)
                    unexpected.extend(check["issues"])
                except Exception as error:
                    unexpected.append(f"cannot verify {name}: {error}")
        if case["name"] in {"photo-heavy-ebook", "searchable-scan-ebook", "form-links-bookmarks-attachment-ebook"}:
            if not outputs_checked or outputs_checked[0]["after"] >= .7 * outputs_checked[0]["before"]:
                unexpected.append("balanced compression did not meaningfully shrink this fixture")
        results.append(dict(case, **response, checks=outputs_checked, issues=sorted(set(unexpected))))
    return results


def matrix(files):
    invalid = {"empty", "wrong-content", "truncated", "password-protected"}
    cases = [dict(name=f"{name}-{level}", fixtures=[name], level=level, reject=name in invalid)
             for name in files if name != "duplicate-name" for level in LEVELS]
    return cases + [
        dict(name="reject-level", fixtures=["tiny-vector"], level="invalid", reject=True),
        dict(name="reject-empty-batch", fixtures=[], level="ebook", reject=True),
        dict(name="multi-file", fixtures=["tiny-vector", "photo-heavy", "searchable-scan"], level="ebook",
             outputName="Invoice batch"),
        dict(name="duplicate-basename", fixtures=["tiny-vector", "duplicate-name"], level="print"),
        dict(name="retain-existing", fixtures=["tiny-vector"], level="lossless", outputName="Existing result",
             preexisting="Existing result.pdf"),
        dict(name="rollback", fixtures=["photo-heavy", "wrong-content"], level="ebook", reject=True,
             preexisting="keep.txt"),
        dict(name="cancel-batch", fixtures=["photo-heavy", "searchable-scan"], level="screen", cancel=True),
    ]


def console_run(arguments, env, exchanges):
    """Drive a real console on Windows and a pseudo-terminal on macOS."""
    if os.name == "nt":
        from winpty import PtyProcess
        child = PtyProcess.spawn(arguments, cwd=str(ROOT), env=env, dimensions=(40, 180))
        descriptor, read, write = child, lambda: child.read(65536), child.write
        running, status = child.isalive, lambda: child.exitstatus
        close = lambda: child.close(force=True)
    else:
        import errno
        import fcntl
        import pty
        import struct
        import termios
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 180, 0, 0))
        child = subprocess.Popen(arguments, cwd=ROOT, env=env, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)

        def read():
            try:
                return os.read(master, 65536).decode("utf-8", errors="replace")
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                raise EOFError from error

        descriptor, write = master, lambda value: os.write(master, value.encode("utf-8"))
        running, status = lambda: child.poll() is None, child.poll

        def close():
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            os.close(master)

    log = ""
    try:
        cursor = 0
        deadline = time.monotonic() + 40
        for expected, answer in exchanges:
            while expected not in ESC.sub("", log[cursor:]):
                if time.monotonic() > deadline:
                    return -1, log + f"\nTimed out waiting for {expected}"
                if select.select([descriptor], [], [], .1)[0]:
                    log += read()
                elif not running():
                    return status(), log
            cursor = len(log)
            # The terminal prints the prompt just before enabling raw input.
            time.sleep(.15)
            write(answer + "\r")
        while time.monotonic() < deadline:
            if select.select([descriptor], [], [], .1)[0]:
                try:
                    log += read()
                except EOFError:
                    exit_deadline = min(deadline, time.monotonic() + 2)
                    while running() and time.monotonic() < exit_deadline:
                        time.sleep(.02)
                    break
            elif not running():
                break
        if running():
            return -1, log + "\nTerminal did not exit"
        return status(), log
    except EOFError:
        return status() if not running() else -1, log + "\nConsole closed early"
    finally:
        close()


def terminal_checks(command, files, root, env):
    executions = []
    for style, fixture_names in (
        ("cli", ["photo-heavy", "searchable-scan", "tiny-vector", "signed", "owner-restricted", "wrong-content", "password-protected"]),
        ("slash", ["photo-heavy", "tiny-vector", "wrong-content", "unicode path"]),
        ("file-menu", ["tiny-vector", "photo-heavy"]),
        ("console-slash", ["photo-heavy"]),
    ):
        for name in fixture_names:
            if name not in files:
                continue
            presets = LEVELS if style == "cli" and name in {"photo-heavy", "searchable-scan"} else ("ebook",)
            for level in presets:
                executions.append((style, name, level, None))
    executions += [("cli", "tiny-vector", "bad-level", None), ("cli", "tiny-vector", "ebook", "source"),
                   ("cli", "tiny-vector", "ebook", "wrong-extension"), ("slash", "tiny-vector", "bad-level", None),
                   ("slash", "tiny-vector", "ebook", "source"), ("cli", "tiny-vector", "ebook", "extra"),
                   ("slash", "tiny-vector", "ebook", "extra"),
                   ("cli", "photo-heavy", "ebook", "hardlink")]
    rows = []
    for style, name, level, option in executions:
        folder = root / f"{style}-{name}-{level}{'-' + option if option else ''}"
        folder.mkdir(parents=True)
        env_for_run = dict(env, CONVERTO_OUTPUT_DIR=str(folder))
        source = files[name]
        output = folder / ("result.txt" if option == "wrong-extension" else "result.pdf")
        if option in {"source", "hardlink"}:
            source = folder.parent / f"{folder.name}-untouched.pdf"
            shutil.copyfile(files[name], source)
            if option == "source":
                output = source
            else:
                os.link(source, output)
        original_hash = digest(source)
        arguments, stdin = [], None
        if style == "cli":
            arguments = ["compress", str(source), "--level", level, "-o", str(output)]
            if option == "extra":
                arguments.append(str(files["photo-heavy"]))
        elif style == "slash":
            extra = f' "{files["photo-heavy"]}"' if option == "extra" else ""
            arguments, stdin = ["interactive"], f'/compress "{source}" {level} -o "{output}"{extra}\n/exit\n'
        else:
            arguments, stdin = [str(source)], f"4\n{level}\n"
        if style == "file-menu":
            code, console = console_run([*command, str(source)], env_for_run,
                                        [("Choose [", "4"), ("Compression level", level), ("Continue", "")])
        elif style == "console-slash":
            code, console = console_run(command, env_for_run,
                                        [("converto ›", f'/compress "{source}" {level} -o "{output}"'),
                                         ("Continue", "/exit")])
        else:
            reply = subprocess.run([*command, *arguments], input=stdin, capture_output=True, cwd=ROOT,
                                   env=env_for_run, encoding="utf-8", errors="replace", timeout=90)
            code, console = reply.returncode, reply.stdout + reply.stderr
        combined = ESC.sub("", console)
        candidates = sorted(folder.glob("*.pdf"))
        rejected = (name in {"wrong-content", "password-protected"} or level == "bad-level" or option is not None)
        if rejected:
            expected_files = [output] if option == "hardlink" else []
            ok = code != 0 and sorted(folder.iterdir()) == expected_files
        else:
            ok = code == 0 and len(candidates) == 1
        report = []
        if not ok:
            report.append("unexpected terminal exit code or output count")
        if digest(source) != original_hash:
            report.append("terminal command modified the source")
        if option == "hardlink" and (not output.exists() or digest(output) != original_hash):
            report.append("terminal command modified the source alias")
        check = None
        if candidates and not rejected:
            try:
                check = compare(source, candidates[0], level, name)
                report.extend(check["issues"])
            except Exception as error:
                report.append(f"cannot verify output: {error}")
        if not rejected and check and check["identical"] and "original" not in combined.lower():
            report.append("terminal did not report that it saved the original")
        rows.append({"name": folder.name, "style": style, "exitCode": code, "checks": check,
                     "log": combined, "issues": report, "outputs": [str(x) for x in candidates]})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dart", default=shutil.which("dart") or "dart")
    parser.add_argument("--binary", type=Path, help="Use a current local CLI bundle for terminal cases")
    parser.add_argument("--worker-binary", type=Path, help="Use a native-asset bundle for desktop worker cases")
    parser.add_argument("--output", type=Path, default=ROOT / "build/audit/pdf-compression")
    parser.add_argument("--photo", type=Path, action="append", default=[])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--skip-terminal", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="run-", dir=args.output.resolve()))
    env = os.environ | {"CONVERTO_DATA_DIR": str(root / "data"), "CONVERTO_OUTPUT_DIR": str(root / "out"),
                        "CONVERTO_DISABLE_HELPERS": "1", "CONVERTO_HISTORY": "off", "PYTHONUTF8": "1",
                        "TERM": "xterm-256color"}
    command = [str(args.binary.resolve())] if args.binary else [args.dart, str(ROOT / "bin/converto.dart")]
    files = fixtures(root / "inputs", env, args.photo)
    hashes = {name: digest(file) for name, file in files.items()}
    print(f"Running Compress PDF matrix using {len(files)} fixtures in {root}", flush=True)
    driver = [str(args.worker_binary.resolve())] if args.worker_binary else [args.dart, "tool/audit_pdf_compression.dart"]
    gui = run_gui(matrix(files), driver, root / "gui", files, env)
    print("Worker cases complete", flush=True)
    terminal = [] if args.skip_terminal else terminal_checks(command, files, root / "terminal", env)
    changes = [name for name, path in files.items() if hashes[name] != digest(path)]
    results = {"platform": platform.platform(), "commit": subprocess.check_output(
                   ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
               "reader": pdf.__version__, "fixtures": {name: str(path) for name, path in files.items()},
               "gui": gui, "terminal": terminal, "changedInputs": changes}
    output = root / "results.json"
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    count = collections.Counter(issue for row in gui + terminal for issue in row["issues"])
    print(f"{len(gui)} GUI worker cases, {len(terminal)} terminal cases, {len(changes)} modified inputs")
    print(f"Findings: {dict(count)}")
    print(output)
    if args.strict and (count or changes or "signed" not in files):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
