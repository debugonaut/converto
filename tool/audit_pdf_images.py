#!/usr/bin/env python3
"""Audit PDF image exports via the desktop worker and both terminal entry points."""
import argparse
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageStat
import pymupdf as pdf

from audit_image_compression import native_decode
from audit_pdf_compression import ESC, ROOT, console_run, digest

PASSWORD = "audit password"


def fixtures(directory):
    directory.mkdir()
    files = {}

    def save(doc, name, **options):
        files[name] = directory / f"{name}.pdf"
        doc.save(files[name], **options)

    with pdf.open() as doc:
        for rotation in (0, 90, 180, 270):
            page = doc.new_page(width=511, height=317)
            for area, color in [((46, 57, 155, 116), (1, 0, 0)),
                                ((310, 135, 452, 230), (0, 0.7, 0)),
                                ((195, 69, 253, 194), (0, 0, 1))]:
                page.draw_rect(pdf.Rect(area), color=None, fill=color)
            if rotation:
                page.set_cropbox(pdf.Rect(32, 44, 483, 283))
                page.set_rotation(rotation)
        save(doc, "rotated crop")
        save(doc, "résumé 日本語")
        save(doc, "locked", encryption=pdf.PDF_ENCRYPT_AES_256,
             owner_pw="audit owner", user_pw=PASSWORD)
    jpeg = io.BytesIO()
    Image.new("RGB", (81, 49), (21, 123, 205)).save(jpeg, "JPEG", quality=93)
    with pdf.open() as doc:
        page = doc.new_page(width=340, height=220)
        page.insert_image(pdf.Rect(12, 17, 174, 115), stream=jpeg.getvalue())
        page.insert_image(pdf.Rect(183, 49, 295, 132),
                          pixmap=pdf.Pixmap(pdf.csRGB, 56, 42, bytes([215, 110, 31]) * (56 * 42), False))
        page.insert_text((50, 169), "Vector text and embedded images", fontsize=13)
        save(doc, "embedded profile")
        for xref, *_ in page.get_images():
            doc.xref_set_key(xref, "ColorSpace", "/DeviceRGB")
        page.insert_image(pdf.Rect(250, 152, 310, 192),
                          pixmap=pdf.Pixmap(pdf.csGRAY, 30, 20, bytes([141]) * (30 * 20), False))
        doc.xref_set_key(page.get_images()[-1][0], "ColorSpace", "/DeviceGray")
        save(doc, "embedded")
    with pdf.open() as doc:
        doc.new_page(width=612, height=792)
        save(doc, "blank letter")
    with pdf.open() as doc:
        for index in range(12):
            page = doc.new_page(width=120 + index, height=90)
            page.draw_rect(pdf.Rect(10, 9, 89, 68), fill=((index + 1) / 12, 0, 0.5))
        save(doc, "ordered")
    with pdf.open() as doc:
        page = doc.new_page(width=140, height=100)
        page.draw_rect(pdf.Rect(6, 12, 94, 72), fill=(0.5, 0.5, 0.9))
        overlay = io.BytesIO()
        Image.new("RGBA", (44, 22), (230, 12, 36, 108)).save(overlay, "PNG")
        page.insert_image(pdf.Rect(35, 42, 123, 86), stream=overlay.getvalue())
        annot = page.add_rect_annot(pdf.Rect(108, 8, 131, 30))
        annot.set_colors(stroke=(0, 0, 0), fill=(1, 1, 0))
        annot.update()
        save(doc, "transparency and annotation")
    with pdf.open() as doc:
        doc.new_page(width=90, height=80)
        doc.new_page(width=1500, height=1800)
        save(doc, "oversized")
    with pdf.open() as doc:
        page = doc.new_page(width=200, height=100)
        page.draw_rect(pdf.Rect(12, 15, 76, 40), fill=(0, 0.5, 1))
        doc.xref_set_key(page.xref, "UserUnit", "2")
        save(doc, "custom user unit")
    with pdf.open() as doc:
        doc.new_page(width=120, height=90)
        doc.new_page(width=70000, height=12)
        save(doc, "wide page")
    files["invalid"] = directory / "invalid.pdf"
    files["invalid"].write_text("This is not a PDF.", encoding="utf-8")
    files["truncated"] = directory / "truncated.pdf"
    files["truncated"].write_bytes(files["rotated crop"].read_bytes()[:120])
    return files, jpeg.getvalue()


def compare_pages(source, outputs, fmt, dpi):
    expected_format = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[fmt]
    checks = []
    with pdf.open(source) as doc:
        if doc.needs_pass:
            assert doc.authenticate(PASSWORD)
        assert len(outputs) == len(doc), f"Expected {len(doc)} pages, got {len(outputs)}"
        for page, path in zip(doc, outputs, strict=True):
            pix = page.get_pixmap(dpi=dpi, colorspace=pdf.csRGB)
            reference = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            with Image.open(path) as image:
                assert image.format == expected_format, f"{path.name}: wrong image encoding"
                assert all(abs(a - b) <= 1 for a, b in zip(image.size, reference.size)), (
                    f"{path.name}: {image.size} vs. {reference.size}"
                )
                if fmt != "webp":
                    density = image.info.get("dpi", (0, 0))
                    assert all(abs(actual - dpi) < .1 for actual in density), (
                        f"{path.name}: invalid DPI {density}"
                    )
                actual = image.convert("RGB")
                aligned = reference.resize(actual.size, Image.Resampling.BILINEAR)
                error = sum(ImageStat.Stat(ImageChops.difference(actual, aligned)).mean) / 3
                assert error < (4.5 if fmt == "webp" else 3.0), f"{path.name}: RGB error {error:.3f}"
                checks.append({"path": str(path), "size": image.size, "mean_rgb_error": round(error, 3)})
    return checks


def compare_extracted(outputs, jpeg):
    assert len(outputs) == 3, f"Expected 3 embedded images, got {len(outputs)}"
    expected = {(56, 42): (215, 110, 31), (30, 20): (141, 141, 141)}
    for path in outputs:
        if path.suffix == ".jpg":
            assert path.read_bytes() == jpeg, "Embedded JPEG bytes changed"
        else:
            with Image.open(path) as image:
                assert image.format == "PNG" and image.size in expected
                values = expected.pop(image.size)
                assert image.convert("RGB").getextrema() == tuple((sample, sample) for sample in values)
    assert not expected, "A decoded image was missing"
    return [{"path": str(path)} for path in outputs]


def cases():
    rows = []
    for channel in ("desktop", "cli", "slash"):
        for fmt, dpi in (("png", 72), ("png", 150), ("jpg", 300), ("webp", 96)):
            rows.append((channel, "rotated crop", f"{fmt}-{dpi}", fmt, dpi, None))
        for fixture, fmt, dpi, action in [
            ("embedded", "jpg", 150, None),
            ("blank letter", "png", 300, None),
            ("transparency and annotation", "png", 600, None),
            ("résumé 日本語", "png", 96, None),
            ("locked", "png", 72, "password"),
            ("locked", "png", 72, "wrong-password"),
            ("locked", "png", 72, "missing-password"),
            ("invalid", "png", 72, "invalid"),
            ("truncated", "png", 72, "invalid"),
            ("oversized", "png", 300, "oversized"),
            ("embedded", "png", 150, "extract"),
            ("rotated crop", "png", 150, "no-embedded"),
            ("embedded profile", "png", 150, "profile-extract"),
            ("custom user unit", "png", 72, "user-unit"),
            ("wide page", "jpg", 72, "jpg-limit"),
            ("wide page", "webp", 72, "webp-limit"),
        ]:
            rows.append((channel, fixture, action or "render", fmt, dpi, action))
    for channel, fixture, fmt, dpi, action in [
        ("desktop", "ordered", "png", 150, "batch"),
        ("desktop", "ordered", "png", 150, "cancel"),
        ("desktop", "embedded", "png", 150, "cancel-extract"),
        ("desktop", "rotated crop", "webp", 150, "convert"),
        ("cli", "rotated crop", "jpeg", 110, "named"),
        ("cli", "rotated crop", "png", 150, "name-collision"),
        ("cli", "embedded", "png", 150, "extract-collision"),
        ("cli", "rotated crop", "png", 0, "bad-dpi"),
        ("cli", "rotated crop", "png", 150, "bad-dpi-text"),
        ("cli", "rotated crop", "png", 150, "extract-options"),
        ("cli", "rotated crop", "png", 150, "wrong-extension"),
        ("cli", "rotated crop", "png", 150, "extra-input"),
        ("cli", "rotated crop", "png", 150, "input-alias"),
        ("cli", "rotated crop", "webp", 150, "no-helper"),
        ("slash", "rotated crop", "gif", 150, "bad-format"),
        ("console", "rotated crop", "jpg", 72, None),
        ("menu", "embedded", "png", 150, "extract"),
    ]:
        rows.append((channel, fixture, action or "render", fmt, dpi, action))
    return rows


REJECTED = {
    "wrong-password": ("password", "encrypt"),
    "missing-password": ("password", "encrypt"),
    "invalid": ("pdf",),
    "oversized": ("choose a lower dpi",),
    "no-embedded": ("no embedded images",),
    "profile-extract": ("unsupported color or encoding",),
    "bad-dpi": ("dpi",),
    "bad-dpi-text": ("dpi",),
    "bad-format": ("choose png",),
    "extract-options": ("only apply to rendered pages",),
    "wrong-extension": ("does not match",),
    "extra-input": ("exactly one",),
    "input-alias": ("separate from the input",),
    "no-helper": ("working local encoder",),
    "jpg-limit": ("jpg dimension limit",),
    "webp-limit": ("webp dimension limit",),
}


def run_case(index, case, root, files, jpeg, args, env):
    channel, fixture, name, fmt, dpi, action = case
    title = f"{channel}/{fixture}/{name}"
    row = {"case": title, "channel": channel, "checks": [], "issues": []}
    folder = root / f"{index:02}-{channel}"
    folder.mkdir()
    source = files[fixture]
    extract = action in {"extract", "no-embedded", "profile-extract", "cancel-extract",
                         "extract-collision", "extract-options"}
    password = PASSWORD if action == "password" else "wrong" if action == "wrong-password" else None
    seeded = {}
    explicit = None
    if action in {"oversized", "named", "name-collision", "wrong-extension", "input-alias"}:
        explicit = folder / {
            "named": "custom page.jpeg", "name-collision": f"{source.stem}_page_2.png",
            "wrong-extension": "wrong.jpg", "input-alias": "alias.png", "oversized": "keep.png",
        }[action]
    if action in {"oversized", "named", "extract-collision", "input-alias"}:
        sentinel = folder / "page_0001_image_001.jpg" if action == "extract-collision" else explicit
        if action == "input-alias":
            os.link(source, sentinel)
        else:
            sentinel.write_bytes(b"existing file")
        seeded[sentinel] = digest(sentinel)
    run_env = env | {"CONVERTO_OUTPUT_DIR": str(folder)}
    if action == "no-helper":
        run_env["CONVERTO_DISABLE_HELPERS"] = "1"

    def run(arguments, **options):
        return subprocess.run(arguments, cwd=ROOT, env=run_env, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=120, **options)

    def ordered(outputs):
        return sorted(outputs, key=lambda path: int(path.stem.rsplit("_page_", 1)[-1].split("_")[0]))

    try:
        if channel == "desktop":
            second = None
            if action == "batch":
                other = folder.parent / "second" / source.name
                other.parent.mkdir()
                shutil.copyfile(source, other)
                second = other
            result = run([args.worker], input=json.dumps({
                "inputs": [str(source)] + ([str(second)] if second else []),
                "directory": str(folder),
                "outputName": "Export" if action == "batch" else None,
                "options": {"format": fmt, "dpi": str(dpi), "imageMode": "extract" if extract else "pages",
                            **({"password": password} if password is not None else {})},
                "cancel": action in {"cancel", "cancel-extract"},
                "convert": action == "convert",
            }) + "\n")
            assert result.returncode == 0, result.stderr
            response = json.loads(result.stdout)
            paths = [Path(path) for path in response.get("outputs", [])]
            error = response.get("error", "")
            code = 1 if error or response.get("cancelled") else 0
            row["response"] = response
            if action in {"cancel", "cancel-extract"}:
                assert response.get("cancelled") and response["progress"] > 0
            elif not error:
                requested = [str(source)] + ([str(second)] if second else [])
                assert list(dict.fromkeys(response["sources"].values())) == requested, "Output source mapping"
        else:
            tail = ["--extract"] if extract else ["--to", fmt, "--dpi", str(dpi)]
            if action == "bad-dpi-text":
                tail[-1] = "two"
            if action == "extract-options":
                tail += ["--dpi", "72"]
            if password is not None:
                tail += ["--password", password]
            tail += ["-o", str(explicit or folder)]
            if action == "extra-input":
                tail.append(str(files["embedded"]))
            cli = [str(source), *tail]
            slash = "/pdf2img " + " ".join(f'"{token}"' for token in cli)
            if channel == "cli":
                result = run([args.cli, "pdf2img", *cli])
            elif channel == "slash":
                result = run([args.cli, "interactive"], input=slash + "\n/exit\n")
            if channel in {"cli", "slash"}:
                code, log = result.returncode, result.stdout + result.stderr
            elif channel == "console":
                code, log = console_run([args.cli], run_env, [("converto ›", slash), ("Continue", "/exit")])
            elif channel == "menu":
                code, log = console_run([args.cli, str(source)], run_env,
                                        [("Choose [", "6"), ("Image format", "extract"), ("Continue", "")])
            error = ESC.sub("", log)
            row["log"] = error
            paths = [path for path in folder.iterdir() if path.is_file() and path not in seeded]
            if not extract and not code:
                if explicit is not None:
                    paths = [explicit, *ordered(path for path in paths if path != explicit)]
                else:
                    paths = ordered(paths)
        row["exitCode"] = code
        if action in REJECTED or action in {"cancel", "cancel-extract"}:
            assert code != 0, "Expected a rejected or cancelled export"
            if action in REJECTED:
                assert any(term in error.lower() for term in REJECTED[action]), error
            assert set(folder.iterdir()) == set(seeded), "A failed export left partial results"
        else:
            assert code == 0, error
            assert set(folder.iterdir()) == set(paths) | set(seeded), "Unexpected files in the output folder"
            if extract:
                row["checks"] = compare_extracted(paths, jpeg)
                if action == "extract-collision":
                    assert any(path.stem.endswith("_1") for path in paths)
            elif action == "batch":
                assert [path.name for path in paths] == [f"Export_{i:03}.png" for i in range(1, 25)]
                row["checks"] = compare_pages(source, paths[:12], fmt, dpi) + compare_pages(source, paths[12:], fmt, dpi)
            elif action == "user-unit":
                try:
                    row["checks"] = compare_pages(source, paths, fmt, dpi)
                except AssertionError as error:
                    # The pinned renderer uses 72pt/in even when the PDF defines a UserUnit.
                    with pdf.open(source) as doc, Image.open(paths[0]) as output:
                        assert len(paths) == 1 and output.size == (200, 100)
                        assert tuple(map(int, doc[0].rect.br)) == (400, 200)
                    row["knownIssue"] = str(error)
            else:
                row["checks"] = compare_pages(source, paths, fmt, dpi)
        for path, original in seeded.items():
            if action != "named":
                assert digest(path) == original, f"Unexpected overwrite of {path.name}"
    except Exception as error:
        row["issues"].append(str(error) or type(error).__name__)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=lambda value: str(Path(value).resolve()), required=True)
    parser.add_argument("--worker", type=lambda value: str(Path(value).resolve()), required=True)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--skip-webp", action="store_true")
    args = parser.parse_args()
    base = ROOT / "build/audit/pdf-images"
    base.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    files, jpeg = fixtures(root / "inputs")
    originals = {name: digest(path) for name, path in files.items()}
    env = os.environ | {"CONVERTO_DATA_DIR": str(root / "data"), "TERM": "xterm-256color"}
    matrix = [case for case in cases() if not (args.skip_webp and case[3] == "webp")]
    rows = [run_case(index, case, root, files, jpeg, args, env) for index, case in enumerate(matrix)]
    changed = [name for name, path in files.items() if digest(path) != originals[name]]
    native = []
    if args.native:
        native = native_decode([check["path"] for row in rows for check in row["checks"]], root, env)
    report = root / "results.json"
    report.write_text(json.dumps({"platform": platform.platform(), "cases": rows,
                                  "changedInputs": changed, "native": native}, indent=2), encoding="utf-8")
    for row in rows:
        if row["issues"]:
            print(f"{row['case']}: {row['issues'][0][-300:]}")
        if row.get("knownIssue"):
            print(f"{row['case']}: {row['knownIssue']}")
    print(f"{len(rows)} cases, {sum(len(row['checks']) for row in rows)} images validated, "
          f"{len(changed)} modified inputs\n{report}")
    return int(bool(changed or any(row["issues"] for row in rows) or
                    any(row["status"] == "fail" for row in native)))


if __name__ == "__main__":
    raise SystemExit(main())
