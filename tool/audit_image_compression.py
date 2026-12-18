"""Measure Converto Image editor exports with an independent decoder.

Requires Pillow with JPEG, WebP and TIFF support and the project's Dart packages.
Optional --photo paths add photographic fixtures to the generated test set.
"""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import random
import shutil
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFilter, ImageOps, ImageStat, PngImagePlugin
from PIL import __version__ as pillow_version

ROOT = Path(__file__).resolve().parents[1]
FORMATS = {
    "png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP",
    "bmp": "BMP", "tiff": "TIFF", "tif": "TIFF", "gif": "GIF", "ico": "ICO",
}
QUALITY_POINTS = (1, 25, 50, 75, 85, 95, 100)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixtures(directory, photos):
    directory.mkdir()
    cases = {}
    rng = random.Random(1043)

    def save(name, extension, image, **options):
        path = directory / f"{name}.{extension}"
        image.save(path, **options)
        cases[name] = path

    screen = Image.new("RGB", (641, 419), "#f4f5f8")
    draw = ImageDraw.Draw(screen)
    draw.rectangle((0, 0, 640, 39), fill="#18263e")
    draw.text((16, 11), "Image quality test  •  Screen capture", fill="white", font_size=17)
    for row in range(17):
        y = 54 + row * 20
        if row % 2 == 0:
            draw.rectangle((8, y - 2, 620, y + 16), fill="#e9edf4")
        draw.text((17, y), f"Invoice {row:02}   Sample text   0123456789", fill="#12213e", font_size=12)
        draw.text((340, y), "One-pixel coloured lines", fill="#a10c75", font_size=12)
        draw.line((553, y + 1, 615, y + 1), fill="#0075ff")
        draw.line((553, y + 2, 615, y + 2), fill="#ff0024")
    save("screenshot", "png", screen, optimize=True)
    save("screen-as-jpeg", "jpg", screen, quality=96, subsampling=0, optimize=True)
    luma = Image.frombytes("L", (513, 321), rng.randbytes(513 * 321)).filter(
        ImageFilter.GaussianBlur(1.4)
    )
    texture = ImageOps.colorize(luma, "#0e2151", "#f4d48a")
    photo = texture
    for index, photo_path in enumerate(photos, 1):
        with Image.open(photo_path) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1800, 1800))
            if index == 1:
                photo = image.copy()
            save(f"photo-{index}", "jpg", image, quality=96, optimize=True, progressive=True)
    save("quality-source", "jpg", photo, quality=96, optimize=True, progressive=True)
    save("quality-webp", "webp", photo, quality=92, method=6)
    save("already-small", "jpeg", photo, quality=45, optimize=True, progressive=True)
    save("gray", "jpg", screen.convert("L"), quality=92, optimize=True)
    save("print-cmyk", "jpg", screen.convert("CMYK"), quality=93)
    save("baseline", "jpg", texture, quality=97, subsampling=0)
    save("raw-bmp", "bmp", screen)

    gradient = Image.linear_gradient("L").resize((400, 400))
    colors = ImageOps.colorize(gradient, "#102050", "#f4a43b")
    rgba = colors.convert("RGBA")
    rgba.putalpha(gradient.transpose(Image.Transpose.ROTATE_90))
    save("alpha", "png", rgba, optimize=True)
    save("alpha-webp", "webp", rgba, lossless=True, exact=True)
    indexed = rgba.quantize(colors=32)
    save("indexed-alpha", "png", indexed, optimize=True)
    save("one-bit", "png", screen.convert("1"), optimize=True)
    depth = Image.frombytes(
        "I;16", (257, 257), b"".join((i % 65536).to_bytes(2, "little") for i in range(257 * 257))
    )
    save("gray-16-bit", "png", depth, optimize=True)
    save("gray-16-tiff", "tiff", depth, compression="tiff_lzw")
    save("rgb-noise", "png", Image.frombytes("RGB", (383, 251), rng.randbytes(383 * 251 * 3)), optimize=True)

    frames = []
    for index, color in enumerate(("#ee241a", "#00ce46", "#009ef4")):
        frame = Image.new("RGBA", (128, 96), (0, 0, 0, 0))
        ImageDraw.Draw(frame).rectangle((12 + index * 17, 20, 55 + index * 17, 71), fill=color)
        frames.append(frame)
    animation = dict(save_all=True, append_images=frames[1:], duration=[80, 160, 240], loop=2)
    save("animated-gif", "gif", frames[0], disposal=2, **animation)
    save("animated-png", "png", frames[0], **animation)
    save("animated-webp", "webp", frames[0], lossless=True, **animation)
    save("multipage", "tiff", frames[0], save_all=True, append_images=frames[1:], compression="tiff_deflate")
    save("tif-alias", "tif", screen, compression="tiff_lzw")
    save("multi-icon", "ico", rgba, sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256)])

    badge = screen.resize((321, 185))
    for orientation in range(1, 9):
        exif = badge.getexif()
        exif[274] = orientation
        exif[271] = "Audit camera"
        exif[36867] = "2026:01:01 12:30:00"
        save(f"orientation-{orientation}", "jpg", badge, quality=97, exif=exif, dpi=(300, 300))
    profile = Path("/System/Library/ColorSync/Profiles/Display P3.icc")
    icc = profile.read_bytes() if profile.is_file() else ImageCms.ImageCmsProfile(
        ImageCms.createProfile("sRGB")
    ).tobytes()
    profile_name = "wide-gamut" if profile.is_file() else "profiled"
    save(f"{profile_name}-jpeg", "jpg", colors, quality=95, icc_profile=icc)
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Description", "Image compression audit fixture")
    save(f"{profile_name}-png", "png", colors, icc_profile=icc, pnginfo=metadata, dpi=(300, 300))
    save("one-pixel", "png", Image.new("RGBA", (1, 1), (10, 75, 221, 60)))
    save("row-image", "png", colors.resize((1023, 1)))
    save("column-image", "png", colors.resize((1, 1023)))
    save("24-megapixel", "jpg", photo.resize((6000, 4000), Image.Resampling.LANCZOS), quality=96, optimize=True)
    save("café 東京 test [1]", "PNG", screen, format="PNG")
    save("avif-input", "avif", photo)
    heic = Path("/System/Library/Desktop Pictures/.thumbnails/Big Sur Shore Rocks.heic")
    if heic.is_file():
        cases["heic-input"] = directory / "heic-input.heic"
        shutil.copyfile(heic, cases["heic-input"])
    save("small", "png", Image.new("RGB", (27, 23), "orange"))
    cases["project-logo"] = ROOT / "test_assets/logo.png"
    bad = {
        "empty.png": b"",
        "invalid.jpg": b"This is plain text.",
        "truncated.jpg": cases["quality-source"].read_bytes()[:55],
        "mismatched.jpg": cases["screenshot"].read_bytes(),
    }
    for filename, contents in bad.items():
        path = directory / filename
        path.write_bytes(contents)
        cases[path.stem] = path
    clone = directory / "second" / cases["small"].name
    clone.parent.mkdir()
    shutil.copyfile(cases["screenshot"], clone)
    cases["duplicate-basename"] = clone
    return cases


def srgb_rgba(image, profile):
    if image.mode.startswith("I;16"):
        image = image.convert("I").point(lambda value: value / 257).convert("L")
    rgba = image.convert("RGBA")
    if profile:
        rgb = ImageCms.profileToProfile(
            image if image.mode == "CMYK" else rgba.convert("RGB"),
            ImageCms.ImageCmsProfile(io.BytesIO(profile)),
            ImageCms.createProfile("sRGB"), outputMode="RGB",
        )
        rgb.putalpha(rgba.getchannel("A"))
        return rgb
    return rgba


def image_info(image):
    info = image.info.copy()
    profile = info.get("icc_profile")
    dpi = info.get("dpi")
    exif = image.getexif()
    count = getattr(image, "n_frames", 1)
    durations = []
    for index in range(count):
        image.seek(index)
        image.load()
        durations.append(image.info.get("duration"))
    image.seek(0)
    return {
        "format": image.format,
        "mode": image.mode,
        "dimensions": list(image.size),
        "frames": count,
        "orientation": exif.get(274, 1),
        "icc": hashlib.sha256(profile).hexdigest() if profile else None,
        "camera": exif.get(271),
        "captureDate": exif.get(36867),
        "dpi": [float(value) for value in dpi] if dpi is not None else None,
        "description": info.get("Description"),
        "loop": info.get("loop"),
        "frameDurationsMs": durations if any(value is not None for value in durations) else None,
        "iconSizes": sorted(image.ico.sizes()) if image.format == "ICO" else None,
    }


def compare(source_path, output_path):
    record = {
        "inputBytes": source_path.stat().st_size,
        "outputBytes": output_path.stat().st_size,
        "sha256": digest(output_path),
    }
    record["sizeChangePercent"] = round(100 * (record["outputBytes"] / record["inputBytes"] - 1), 3)
    if output_path.suffix.lower() == ".pdf":
        record["pdfSignature"] = output_path.read_bytes().startswith(b"%PDF-")
        if shutil.which("pdfinfo"):
            pdf = subprocess.run(["pdfinfo", str(output_path)], capture_output=True, text=True, timeout=15)
            record["pdfPages"] = next((int(line.split()[-1]) for line in pdf.stdout.splitlines()
                                       if line.startswith("Pages:")), None)
        return record
    try:
        with Image.open(output_path) as output:
            record["output"] = image_info(output)
            with Image.open(source_path) as source:
                record["input"] = image_info(source)
                before = ImageOps.exif_transpose(source)
                after = ImageOps.exif_transpose(output)
                record["displayDimensionsMatch"] = before.size == after.size
                record["sourceDisplayDimensions"] = list(before.size)
                if before.size != after.size:
                    return record
                record["nativePixelsMatch"] = before.mode == after.mode and before.tobytes() == after.tobytes()
                if before.mode.startswith("I;16") and after.mode.startswith("I;16"):
                    record["nativePixelsMatch"] = before.convert("I").tobytes() == after.convert("I").tobytes()
                # Full-resolution decode and geometry above. For the 24 MP stress case,
                # measure the same center crop from both images to bound metric memory.
                if before.width * before.height > 8_000_000:
                    x, y = before.width // 2, before.height // 2
                    crop = (x - 512, y - 512, x + 512, y + 512)
                    before, after = before.crop(crop), after.crop(crop)
                    record["metricRegion"] = "center 1024×1024"
                a = srgb_rgba(before, source.info.get("icc_profile"))
                b = srgb_rgba(after, output.info.get("icc_profile"))
                alpha_a, alpha_b = a.getchannel("A"), b.getchannel("A")
                record["alphaRange"] = [alpha_a.getextrema(), alpha_b.getextrema()]
                record["alphaMatch"] = alpha_a.tobytes() == alpha_b.tobytes()
                if record["input"]["frames"] == record["output"]["frames"] > 1:
                    record["framesPixelsMatch"] = True
                    for frame in range(record["input"]["frames"]):
                        source.seek(frame)
                        output.seek(frame)
                        if source.convert("RGBA").tobytes() != output.convert("RGBA").tobytes():
                            record["framesPixelsMatch"] = False
                            break
                # Use displayed RGB on white so alpha changes count and invisible RGB does not.
                background = Image.new("RGBA", a.size, "white")
                a = Image.alpha_composite(background, a).convert("RGB")
                b = Image.alpha_composite(background, b).convert("RGB")
                delta = ImageChops.difference(a, b)
                mse = sum(value ** 2 for value in ImageStat.Stat(delta).rms) / 3
                record["rgbPsnr"] = round(10 * math.log10(255 ** 2 / mse), 2) if mse else None
                record["displayPixelsMatch"] = mse == 0
    except (OSError, ValueError, SyntaxError, EOFError) as err:
        record["decodeError"] = str(err)
    return record


def matrix(inputs):
    cases = []

    def add(name, keys, target, q=None, group="same-format", **controls):
        options = {"format": target, **controls.pop("options", {})}
        if q is not None:
            options["quality"] = str(q)
        paths = [str(inputs[key]) if key in inputs else key for key in keys]
        cases.append(dict(case=name, inputs=paths, options=options, group=group, **controls))

    representative = ("quality-source", "already-small", "screenshot", "quality-webp",
                      "raw-bmp", "animated-gif", "multipage", "tif-alias", "multi-icon")
    for key in representative:
        for target in (*FORMATS, "pdf"):
            same = FORMATS.get(target) == FORMATS[inputs[key].suffix.lower()[1:]]
            group = "same-format" if same else "format-matrix"
            controls = {}
            if key == "animated-gif" and target not in {"gif", "png", "pdf"}:
                group = "reject"
                controls["errorContains"] = "keep all animation frames"
            elif key == "multipage" and target not in {"tiff", "tif", "pdf"}:
                group = "reject"
                controls["errorContains"] = "keep all pages"
            add(f"matrix-{key}-{target}", [key], target, group=group, **controls)

    for q in range(1, 101):
        add(f"quality-jpeg-{q:03}", ["quality-source"], "jpg", q, group="quality-sweep")
        add(f"quality-webp-{q:03}", ["quality-webp"], "webp", q, group="quality-sweep")
    for q in QUALITY_POINTS:
        for key in ("already-small", "screen-as-jpeg", "gray", "print-cmyk", "baseline", "alpha-webp"):
            add(f"preset-{key}-{q}", [key], inputs[key].suffix[1:], q, group="preset")
    for key in ("screenshot", "animated-gif", "raw-bmp", "multipage", "multi-icon"):
        for q in (1, 100):
            add(f"quality-control-{key}-{q}", [key], inputs[key].suffix[1:], q, group="quality-control")

    for key in ("alpha", "indexed-alpha", "one-bit", "gray-16-bit", "gray-16-tiff", "rgb-noise",
                "animated-png", "animated-webp", "one-pixel", "row-image", "column-image",
                "24-megapixel", "café 東京 test [1]", "project-logo"):
        target = inputs[key].suffix[1:].lower()
        add(f"edge-{key}", [key], target, group="same-format")
    for target in ("jpg", "webp", "gif", "bmp", "tiff"):
        add(f"alpha-export-{target}", ["alpha"], target, group="format-matrix")
    for orientation in range(1, 9):
        key = f"orientation-{orientation}"
        add(key, [key], "jpg")
    for key in (key for key in inputs if key.startswith(("photo-", "wide-gamut-", "profiled-"))):
        add(key, [key], inputs[key].suffix[1:])
        if key.endswith("-png") and not key.startswith("photo-"):
            for target in ("jpg", "webp", "tiff"):
                add(f"{key}-to-{target}", [key], target, group="format-matrix")
            for target in ("gif", "bmp"):
                add(f"{key}-to-{target}", [key], target, group="reject", errorContains="embedded color profile")

    for q in ("0", "-1", "101", "1.5", "invalid"):
        add(f"reject-quality-{q}", ["quality-source"], "jpg", q, group="reject")
    for key in ("empty", "invalid", "truncated", "avif-input"):
        add(f"reject-{key}", [key], "jpg", group="reject")
    if "heic-input" in inputs:
        add("reject-heic-input", ["heic-input"], "jpg", group="reject")
    add("reject-no-inputs", [], "jpg", group="reject")
    add("reject-missing-file", [str(inputs["small"].parent / "missing.jpg")], "jpg", group="reject")
    add("reject-target", ["quality-source"], "avif", group="reject")
    add("same-tif-target", ["tif-alias"], "tif", expectedOriginal=True)
    add("keep-compressed-jpeg", ["already-small"], "jpeg", expectedOriginal=True)
    add("new-16-bit-tiff", ["gray-16-bit"], "tiff", group="format-matrix")
    add("new-16-bit-png", ["gray-16-tiff"], "png", group="format-matrix")
    add("reject-16-bit-to-jpeg", ["gray-16-tiff"], "jpg", group="reject", errorContains="bit depth")
    add("icon-narrow", ["row-image"], "ico", group="format-matrix")
    add("decode-by-content", ["mismatched"], "jpg", group="format-matrix")
    add("quality-empty-default", ["quality-source"], "jpg", "", group="preset")
    add("ui-default-tif-fallback", ["tif-alias"], "png", group="format-matrix")

    for name, options, dimensions in (
        ("rotate-and-flip", {"degrees": "90", "flipHorizontal": True, "flipVertical": True}, [419, 641]),
        ("crop", {"cropX": "12", "cropY": "15", "cropWidth": "380", "cropHeight": "200"}, [380, 200]),
        ("resize-proportional", {"width": "320"}, [320, 209]),
        ("resize-explicit", {"width": "100", "height": "100"}, [100, 100]),
    ):
        add(name, ["screenshot"], "png", group="geometry", options=options, dimensions=dimensions)
    add("reject-partial-crop", ["screenshot"], "png", group="reject", options={"cropX": "10"})
    add("reject-crop-outside", ["screenshot"], "png", group="reject",
        options={"cropX": "630", "cropY": "0", "cropWidth": "30", "cropHeight": "30"})
    add("reject-zero-width", ["screenshot"], "png", group="reject", options={"width": "0"})

    add("batch-three-types", ["quality-source", "screenshot", "alpha"], "jpg",
        group="batch", outputName="Audit export")
    add("batch-name-collision", ["small", "duplicate-basename"], "png", group="batch",
        outputName="Existing export", existing="Existing export_1.png")
    add("no-overwrite-existing", ["small"], "png", group="batch",
        outputName="Existing export", existing="Existing export.png")
    add("batch-rollback", ["small", "invalid"], "png", group="reject", existing="keep.txt")
    add("batch-cancel-after-first", ["small", "screenshot"], "png", group="cancel",
        cancelAfterFirst=True)
    add("animated-webp-to-png", ["animated-webp"], "png", group="reject",
        errorContains="Animated WebP can be saved in its original format")
    add("multipage-tiff-rotate", ["multipage"], "tiff", group="geometry",
        options={"degrees": "90"}, dimensions=[96, 128], frames=3)
    add("animated-png-resize", ["animated-png"], "png", group="geometry",
        options={"width": "64"}, dimensions=[64, 48], frames=3)
    return cases


def assess(case, response):
    group = case["group"]
    outputs = response.get("outputs", [])
    expected_existing = int("existing" in case)
    directory = Path(case["directory"])
    files = list(directory.iterdir()) if directory.exists() else []
    issues, observations = [], []
    expected_formats = {**FORMATS, "pdf": "PDF"}
    target = case["options"]["format"]
    if len(files) != len(outputs) + expected_existing or any(path.is_dir() for path in files):
        issues.append("unexpected output or staging files")
    if expected_existing:
        existing = directory / case["existing"]
        if not existing.is_file() or existing.read_bytes() != b"Existing user file":
            issues.append("pre-existing file changed")
    pairs = []
    if group in {"reject", "cancel", "unavailable"}:
        if outputs or not response.get("cancelled" if group == "cancel" else "error"):
            issues.append(f"expected {group}")
        message = case.get("errorContains")
        if group == "unavailable":
            message = "encoder"
        if message and message not in response.get("error", ""):
            issues.append("expected an explanation for the unavailable export")
        return issues, observations, pairs
    if len(outputs) != len(case["inputs"]):
        issues.append(response.get("error", "wrong number of output files"))
        return issues, observations, pairs
    sources = response["sources"]
    if list(sources.values()) != case["inputs"]:
        issues.append("output-to-source mapping mismatch")
    metrics = response["metrics"]
    if (metrics["inputBytes"] != sum(Path(path).stat().st_size for path in case["inputs"])
            or metrics["outputBytes"] != sum(Path(path).stat().st_size for path in outputs)):
        issues.append("size metrics mismatch")
    for output_path in outputs:
        source, output = Path(sources[output_path]), Path(output_path)
        result = compare(source, output)
        pairs.append(result)
        if target == "pdf":
            if not result["pdfSignature"] or ("pdfPages" in result and not result["pdfPages"]):
                issues.append("PDF could not be independently verified")
            continue
        if "decodeError" in result or result["output"]["format"] != expected_formats[target]:
            issues.append("invalid or unexpected output format")
            continue
        before, after = result["input"], result["output"]
        if case.get("expectedOriginal"):
            if result["sha256"] != digest(source) or not response.get("details"):
                issues.append("original bytes or retention message missing")
        if group == "geometry":
            if after["dimensions"] != case["dimensions"]:
                issues.append("unexpected transformed dimensions")
            if after["frames"] != case.get("frames", 1):
                issues.append("unexpected transformed frame count")
            if before["frameDurationsMs"] and (
                (before["frameDurationsMs"], before["loop"]) != (after["frameDurationsMs"], after["loop"])
            ):
                issues.append("transformed animation timing or looping changed")
            if case["case"] == "crop":
                with Image.open(source) as original, Image.open(output) as cropped:
                    if original.crop((12, 15, 392, 215)).tobytes() != cropped.tobytes():
                        issues.append("crop pixels mismatch")
            if case["case"] == "rotate-and-flip":
                with Image.open(source) as original, Image.open(output) as transformed:
                    if original.transpose(Image.Transpose.ROTATE_90).tobytes() != transformed.tobytes():
                        issues.append("rotation/flip pixels mismatch")
            continue
        same_format = before["format"] == after["format"]
        width, height = result["sourceDisplayDimensions"]
        edge = max(16, min(256, max(width, height)))
        fitted_icon = target == "ico" and before["format"] != "ICO" and after["dimensions"] == [edge, edge]
        if not result["displayDimensionsMatch"] and not fitted_icon:
            issues.append("display dimensions changed")
        if case["case"] == "icon-narrow":
            with Image.open(output) as icon:
                if icon.convert("RGBA").getchannel("A").getbbox() != (0, 127, 256, 128):
                    issues.append("narrow icon was stretched or misplaced")
        if result["sizeChangePercent"] > 0:
            (issues if same_format else observations).append("output grew")
        if before["frames"] != after["frames"]:
            (issues if same_format or target in {"png", "gif", "webp", "tiff"} else observations).append(
                "frames or pages lost"
            )
        if before["frames"] == after["frames"] > 1:
            if before["frameDurationsMs"] and (
                (before["frameDurationsMs"], before["loop"]) != (after["frameDurationsMs"], after["loop"])
            ):
                issues.append("animation timing or looping changed")
            if same_format and target not in {"webp", "jpg", "jpeg"} and not result.get("framesPixelsMatch"):
                issues.append("frame pixels changed")
        if before["iconSizes"] and target == "ico" and before["iconSizes"] != after["iconSizes"]:
            issues.append("icon resolutions lost")
        if before["icc"] != after["icc"] and before["icc"]:
            issues.append("ICC profile changed or missing")
        if before["mode"].startswith("I;16") and not after["mode"].startswith("I;16"):
            (issues if same_format else observations).append("16-bit precision lost")
        if (before["mode"].startswith("I;16") and after["mode"].startswith("I;16")
                and not result.get("nativePixelsMatch")):
            issues.append("16-bit samples changed")
        if before["mode"] == "CMYK" and after["mode"] != "CMYK":
            (issues if same_format else observations).append("CMYK converted to RGB")
        if before["dpi"] and before["dpi"] != after["dpi"]:
            observations.append("DPI metadata changed or missing")
        if before["description"] and before["description"] != after["description"]:
            observations.append("image description changed or missing")
        if before["camera"] and before["camera"] != after["camera"]:
            observations.append("camera metadata changed or missing")
        if not result.get("alphaMatch", True):
            (issues if same_format or target in {"png", "webp", "tiff"} else observations).append("alpha changed")
        if same_format and target not in {"jpg", "jpeg", "webp", "ico"} and not result.get("displayPixelsMatch"):
            issues.append("display pixels changed in same-format lossless export")
        quality = int(case["options"].get("quality") or 85)
        if (target in {"jpg", "jpeg", "webp"} and quality >= 85
                and result.get("rgbPsnr") is not None and result["rgbPsnr"] < 30
                and before["mode"] != "CMYK"):
            observations.append("high-quality output below 30 dB on white")
    return sorted(set(issues)), sorted(set(observations)), pairs


def run_worker(dart, cases, root, env, helpers):
    job_env = dict(env)
    if helpers:
        job_env.pop("CONVERTO_DISABLE_HELPERS", None)
    else:
        job_env["CONVERTO_DISABLE_HELPERS"] = "1"
    for case in cases:
        folder = root / case["case"]
        case["directory"] = str(folder)
        if "existing" in case:
            folder.mkdir(parents=True)
            (folder / case["existing"]).write_bytes(b"Existing user file")
    run = subprocess.run(
        [dart, "tool/audit_image_compression.dart"],
        input="".join(f"{json.dumps(case)}\n" for case in cases),
        cwd=ROOT, env=job_env, encoding="utf-8", capture_output=True, timeout=480,
        check=True,
    )
    responses = [json.loads(line) for line in run.stdout.splitlines()]
    if len(responses) != len(cases):
        raise RuntimeError(f"Worker returned {len(responses)} responses for {len(cases)} requests")
    rows = []
    for case, response in zip(cases, responses, strict=True):
        issues, observations, pairs = assess(case, response)
        rows.append(dict(case, **response, helpers=helpers, issues=issues,
                         observations=observations, comparisons=pairs))
    return rows


def run_cli(dart, inputs, root, env):
    rows = []
    argv = [dart, "bin/converto.dart"]
    for name, key, target, quality, flags, rejects in (
        ("default-jpeg", "quality-source", "jpg", None, [], False),
        ("minimum-jpeg", "quality-source", "jpg", 1, [], False),
        ("high-jpeg", "quality-source", "jpg", 100, [], False),
        ("png-low", "screenshot", "png", 1, [], False),
        ("png-high", "screenshot", "png", 100, [], False),
        ("webp", "quality-webp", "webp", 85, [], False),
        ("tif-default", "tif-alias", "tif", 85, [], False),
        ("bad-quality", "quality-source", "jpg", 101, [], True),
        ("bad-file", "invalid", "jpg", 85, [], True),
        ("bad-extension", "quality-source", "png", 85, [], True),
        ("rotate-flip", "screenshot", "png", 85, ["--rotate", "90", "--flip-h"], False),
        ("crop", "screenshot", "png", 85, ["--crop", "0,0,10,10"], False),
        ("crop-invalid", "screenshot", "png", 85, ["--crop", "0,0,bad,10"], True),
        ("keep-original", "already-small", "jpeg", None, [], False),
        ("protect-source", "quality-source", "jpg", 1, [], True),
    ):
        directory = root / name
        directory.mkdir(parents=True)
        output = directory / f"output.{target}"
        if name == "bad-extension":
            output = output.with_suffix(".jpg")
        if name == "protect-source":
            output = inputs[key]
        args = [*argv, "edit-image", str(inputs[key]), "--output", str(output)]
        if name in {"webp", "bad-extension"}:
            args += ["--to", target]
        if quality is not None:
            args += ["--quality", str(quality)]
        completed = subprocess.run(args + flags, cwd=ROOT, env=env, encoding="utf-8",
                                   errors="replace", capture_output=True, timeout=90)
        if rejects:
            succeeded = completed.returncode != 0 and (not output.exists() or name == "protect-source")
        else:
            succeeded = completed.returncode == 0 and output.is_file()
        comparison = compare(inputs[key], output) if not rejects and output.is_file() else None
        if name == "crop":
            succeeded = succeeded and comparison.get("output", {}).get("dimensions") == [10, 10]
        if name == "keep-original":
            succeeded = succeeded and comparison["sha256"] == digest(inputs[key])
        rows.append({
            "case": name,
            "exitCode": completed.returncode,
            "expectedRejection": rejects,
            "ranAsExpected": succeeded,
            "comparison": comparison,
            "output": str(output) if comparison else None,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        })
    return rows


def native_decode(paths, root, env):
    if platform.system() == "Darwin":
        binary = root / "imageio-probe"
        subprocess.run(
            ["swiftc", "-module-cache-path", str(root / "swift-cache"),
             str(ROOT / "tool/audit_image_compression.swift"), "-o", str(binary)],
            check=True, timeout=120,
        )
        completed = subprocess.run([str(binary), *paths], capture_output=True, text=True, timeout=120)
        (root / "native-imageio.txt").write_text(completed.stdout + completed.stderr, encoding="utf-8")
        lines = [line for line in completed.stdout.splitlines() if re.match(r"^(PASS|FAIL) ", line)]
        if len(lines) != len(paths):
            raise RuntimeError(f"ImageIO returned {len(lines)} responses for {len(paths)} outputs")
        return [{"path": path, "status": line.split(" ", 1)[0].lower(), "detail": line}
                for path, line in zip(paths, lines, strict=True)]
    if platform.system() == "Windows":
        manifest = root / "native-inputs.json"
        manifest.write_text(json.dumps(paths), encoding="utf-8")
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
             str(ROOT / "tool/audit_image_compression_windows.ps1"),
             str(manifest)], env=env, capture_output=True, encoding="utf-8", check=True, timeout=120,
        )
        return json.loads(completed.stdout)
    raise RuntimeError("Native decoding is available on macOS and Windows.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dart", default=shutil.which("dart") or "dart")
    parser.add_argument("--photo", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, default=ROOT / "build/audit/image-compression")
    parser.add_argument("--skip-cli", action="store_true")
    parser.add_argument("--native", action="store_true", help="Also decode raster outputs with the host OS")
    parser.add_argument("--strict", action="store_true", help="Fail on regressions after writing results")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="run-", dir=args.output.resolve()))
    inputs = fixtures(root / "inputs", args.photo)
    hashes = {key: digest(path) for key, path in inputs.items()}
    env = os.environ | {"CONVERTO_DATA_DIR": str(root / "data"),
                        "CONVERTO_OUTPUT_DIR": str(root / "default-output")}
    cases = matrix(inputs)
    if not shutil.which("cwebp"):
        for case in cases:
            if (case["options"]["format"] == "webp" and case["group"] != "reject"
                    and not all(Path(path).suffix.lower() == ".webp" for path in case["inputs"])):
                case["group"] = "unavailable"
    print(f"Running {len(cases)} GUI worker requests in {root}", flush=True)
    rows = run_worker(args.dart, cases, root / "gui", env, True)
    offline = []
    for name, source, target, group in (
        ("without-helper-jpeg", "quality-source", "jpg", "same-format"),
        ("without-helper-png", "screenshot", "png", "same-format"),
        ("without-helper-webp-copy", "quality-webp", "webp", "same-format"),
        ("without-helper-webp-input", "quality-webp", "png", "format-matrix"),
        ("without-helper-webp-encode", "alpha", "webp", "unavailable"),
    ):
        offline.append(dict(case=name, inputs=[str(inputs[source])], options={"format": target},
                            group=group, expectedOriginal=name == "without-helper-webp-copy"))
    rows.extend(run_worker(args.dart, offline, root / "gui", env, False))
    print("GUI worker complete. Checking CLI." if not args.skip_cli else "GUI worker complete.", flush=True)
    cli = [] if args.skip_cli else run_cli(args.dart, inputs, root / "cli", env)
    input_changes = [key for key, path in inputs.items() if digest(path) != hashes[key]]
    native = []
    if args.native:
        paths = [path for row in rows for path in row.get("outputs", []) if Path(path).suffix != ".pdf"]
        paths.extend(row["output"] for row in cli if row["output"])
        native = native_decode(paths, root, env)
    result = {
        "platform": platform.platform(),
        "dart": subprocess.run([args.dart, "--version"], capture_output=True, text=True).stdout.strip(),
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "pillow": pillow_version,
        "cwebp": shutil.which("cwebp"),
        "fixtures": {key: {"path": str(path), "sha256": hashes[key]} for key, path in inputs.items()},
        "inputChanges": input_changes,
        "gui": rows,
        "cli": cli,
        "nativeDecode": native,
    }
    path = root / "results.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} GUI worker requests, {sum(bool(row['issues']) for row in rows)} flagged")
    print(f"{len(cli)} CLI runs, {sum(not row['ranAsExpected'] for row in cli)} unexpected exit/file outcomes")
    print(f"{len(input_changes)} source files changed")
    if args.native:
        print(f"{sum(row['status'] == 'pass' for row in native)} native decode passes, "
              f"{sum(row['status'] == 'fail' for row in native)} failures, "
              f"{sum(row['status'] == 'skipped' for row in native)} skipped")
    print(path)
    if args.strict and (
        input_changes or any(row["issues"] for row in rows)
        or any(not row["ranAsExpected"] for row in cli)
        or any(row["status"] == "fail" for row in native)
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
