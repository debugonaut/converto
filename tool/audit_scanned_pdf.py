#!/usr/bin/env python3
"""Verify image-only output with PyMuPDF and exercise the native terminal."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageStat
import pymupdf as pdf

from audit_pdf_compression import ROOT, console_run, digest


def make_inputs(folder):
    folder.mkdir()
    paths = {name: folder / filename for name, filename in {
        'pages': "Scans d'été 日本語.pdf", 'compressed': 'Compressed objects.pdf',
        'photo': 'Transparent photo.png', 'text': 'Notes.txt', 'csv': 'Budget.csv',
        'broken': 'Broken image.png', 'locked': 'Locked.pdf', 'large': 'Large.pdf',
    }.items()}
    with pdf.open() as document:
        for index, angle in enumerate((0, 90, 180, 270)):
            page = document.new_page(width=250, height=180)
            page.draw_rect(pdf.Rect(32, 30, 94, 118), color=None, fill=(.8, .2, .1))
            page.draw_rect(pdf.Rect(110, 72, 198, 144), color=None, fill=(.2, .6, .8))
            page.insert_text((73, 63), 'Searchable text', fontsize=11)
            page.set_cropbox(pdf.Rect(18, 21, 227, 159))
            page.set_rotation(angle)
            document.xref_set_key(page.xref, 'UserUnit', str(1 + index * .25))
        document.new_page(width=122, height=95)
        document.save(paths['pages'])
        document.save(paths['compressed'], use_objstms=1, deflate=True)
        document.save(paths['locked'], encryption=pdf.PDF_ENCRYPT_AES_256,
                      owner_pw='test owner', user_pw='test user')
    with pdf.open() as document:
        document.new_page(width=120, height=90)
        document.new_page(width=1800, height=1800)
        document.save(paths['large'])
    photo = Image.new('RGBA', (72, 48), (0, 0, 0, 0))
    photo.paste((35, 170, 80, 255), (24, 12, 48, 36))
    photo.save(paths['photo'])
    paths['text'].write_text('Sample day sheet\nPage content\n', encoding='utf-8')
    paths['csv'].write_text('Item,Cost\nPaper,1\n', encoding='utf-8')
    paths['broken'].write_bytes(b'Not a PNG')
    return paths


def check_pdf(path, source, dpi, mode, contrast, brightness, threshold, mixed=False):
    with pdf.open(path) as output, pdf.open(source) as original:
        assert len(output) == len(original) + (3 if mixed else 0), 'Wrong page count'
        for page in output:
            assert page.get_text() == '', 'Output still contains searchable text'
            assert len(page.get_images()) == 1, 'Expected exactly one image per page'
            image = page.get_image_info()[0]
            assert max(abs(a - b) for a, b in zip(image['bbox'], page.rect)) < .03
            for pixels, points in zip((image['width'], image['height']), (page.rect.width, page.rect.height)):
                assert abs(pixels - points * dpi / 72) < 2, (page.number, pixels, points, dpi)

        def adjust(value):
            return min(255, max(0, round((value - 127.5) * contrast + 127.5 + brightness * 255)))

        for old, new in zip(original, list(output)[1:1 + len(original)] if mixed else output):
            assert max(abs(a - b) for a, b in zip(old.rect, new.rect)) < .03, (
                new.number, old.rect, new.rect)
            xref = new.get_images()[0][0]
            with Image.open(io.BytesIO(output.extract_image(xref)['image'])) as raster:
                pixmap = old.get_pixmap(dpi=dpi, colorspace=pdf.csRGB)
                reference = Image.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples)
                reference = reference.resize(raster.size, Image.Resampling.BILINEAR)
                if mode != 'color':
                    reference = reference.convert('L').point(adjust)
                    if mode == 'black-and-white':
                        reference = reference.point(lambda value: 255 if value >= threshold * 255 else 0)
                    red, green, blue = raster.convert('RGB').split()
                    assert ImageChops.difference(red, green).getbbox() is None
                    assert ImageChops.difference(red, blue).getbbox() is None
                else:
                    reference = reference.point(adjust)
                error = sum(ImageStat.Stat(ImageChops.difference(raster.convert('RGB'), reference.convert('RGB'))).mean) / 3
                assert error < 4, f'Page {old.number + 1} RGB error {error:.2f}'
        if mixed:
            pixmap = output[0].get_pixmap()
            assert pixmap.pixel(1, 1) == (255, 255, 255), 'Transparent background is not white'
            green = pixmap.pixel(pixmap.width // 2, pixmap.height // 2)
            assert green[1] > green[0] + 60, 'Photo missing or in the wrong position'
        return len(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    args = parser.parse_args()
    binary = str(args.cli.resolve())
    base = ROOT / 'build/audit/scanned-pdf'
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    paths = make_inputs(work / 'inputs')
    hashes = {path: digest(path) for path in paths.values()}
    rows = []

    def run(label, keys=('pages',), *, mode='grayscale', dpi=150, contrast=120,
            bright=0, cutoff=60, channel='argv', output=None, reject=None, collision=False,
            extra=()):
        folder = work / label
        folder.mkdir()
        env = dict(os.environ, CONVERTO_OUTPUT_DIR=str(folder),
                   CONVERTO_DATA_DIR=str(work / 'state'), TERM='xterm-256color')
        inputs = [str(paths[key]) for key in keys]
        options = ['--mode', mode, '--dpi', str(dpi), '--contrast', str(contrast),
                   '--brightness', str(bright), '--threshold', str(cutoff), *extra]
        seeded = folder / output if collision else None
        if seeded:
            seeded.write_bytes(b'existing result')
        if output:
            options += ['-o', str(folder / output)]
        command = ['scan-pdf', *inputs, *options]
        result = {'case': label}
        try:
            if channel == 'argv':
                child = subprocess.run([binary, *command], env=env, cwd=ROOT,
                                       capture_output=True, encoding='utf-8', errors='replace', timeout=90)
                code, log = child.returncode, child.stdout + child.stderr
            elif channel == 'slash':
                slash = '/scan-pdf ' + ' '.join(f'"{part}"' for part in command[1:])
                code, log = console_run([binary], env, [('converto ›', slash), ('Saved:', '/exit')])
            else:
                code, log = console_run([binary, inputs[0]], env,
                                        [('Create scanned PDF (grayscale)', '8')])
            result['log'] = log
            actual = set(folder.iterdir())
            preserved = {seeded} if seeded else set()
            if seeded:
                assert seeded.read_bytes() == b'existing result'
            if reject:
                assert code != 0 and reject.lower() in log.lower(), log
                assert actual == preserved, 'Rejected job left files or staging'
            else:
                assert code == 0, log
                name = output or ('scanned.pdf' if len(keys) > 1 else f'{Path(inputs[0]).stem}_scanned.pdf')
                if seeded:
                    name = f'{seeded.stem}_1.pdf'
                candidate = folder / name
                assert actual == preserved | {candidate}, actual
                original = paths['pages' if len(keys) > 1 else keys[0]]
                result['pages'] = check_pdf(candidate, original, dpi, mode, contrast / 100,
                                            bright / 100, cutoff / 100, mixed=len(keys) > 1)
            result['status'] = 'pass'
        except Exception as error:
            result.update(status='fail', error=(str(error) or type(error).__name__)[-1000:])
        rows.append(result)
        print(f"{result['status'].upper()} {label} {result.get('error', '')}", flush=True)

    for mode in ('grayscale', 'color', 'black-and-white'):
        for dpi in (150, 200, 300):
            run(f'{mode}-{dpi}', mode=mode, dpi=dpi, contrast=135, bright=-10, cutoff=72)
    run('compressed-page-geometry', ('compressed',))
    run('mixed-ordered', ('photo', 'pages', 'text', 'csv'), mode='color', contrast=100)
    run('named-collision', output='Scan set.pdf', collision=True)
    run('corrupt-later-source', ('pages', 'broken'), output='Existing.pdf',
        collision=True, reject='Broken image.png')
    run('password-protected', ('locked',), reject='password')
    run('oversized-later-page', ('large',), dpi=300, reject='Page 2')
    run('bad-paper-cutoff', cutoff=91, reject='cutoff')
    run('bad-brightness', bright='NaN', reject='brightness')
    run('bad-dpi', dpi=72, reject='dpi')
    run('bad-output-extension', output='wrong.txt', reject='.pdf')
    run('slash-console', ('compressed',), channel='slash', mode='color', output='Slash scan.pdf')
    run('file-menu', ('compressed',), channel='menu')

    assert all(digest(path) == value for path, value in hashes.items()), 'An input changed'
    (work / 'results.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    assert all(row['status'] == 'pass' for row in rows), f'Failures in {work / "results.json"}'


if __name__ == '__main__':
    main()
