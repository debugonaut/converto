#!/usr/bin/env python3
"""Verify Convert files, terminal commands and native console entry points."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from PIL import Image
import pymupdf as pdf

from audit_pdf_compression import ROOT, console_run, digest


def word_fixture(path, jpeg):
    base = 'http://schemas.openxmlformats.org'
    rel = f'{base}/package/2006/relationships'
    office = f'{base}/officeDocument/2006/relationships'
    with ZipFile(path, 'w') as doc:
        doc.writestr('[Content_Types].xml', f'''<Types xmlns="{base}/package/2006/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Default Extension="jpg" ContentType="image/jpeg"/>
          <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
        </Types>''')
        doc.writestr('_rels/.rels', f'''<Relationships xmlns="{rel}">
          <Relationship Id="rDoc" Type="{office}/officeDocument" Target="word/document.xml"/>
        </Relationships>''')
        doc.writestr('word/_rels/document.xml.rels', f'''<Relationships xmlns="{rel}">
          <Relationship Id="rImage" Type="{office}/image" Target="media/blue.jpg"/>
        </Relationships>''')
        doc.writestr('word/media/blue.jpg', jpeg.read_bytes())
        doc.writestr('word/document.xml', f'''<x:document
          xmlns:x="{base}/wordprocessingml/2006/main" xmlns:r="{office}"
          xmlns:wp="{base}/drawingml/2006/wordprocessingDrawing"
          xmlns:a="{base}/drawingml/2006/main" xmlns:pic="{base}/drawingml/2006/picture">
          <x:body>
            <x:p><x:r><x:t>First report</x:t><x:tab/><x:t>Multiple chunks</x:t></x:r></x:p>
            <x:sdt><x:sdtContent><x:p><x:r><x:t>Content control</x:t></x:r></x:p></x:sdtContent></x:sdt>
            <x:tbl><x:tblPr><x:tblW x:w="3600" x:type="dxa"/></x:tblPr>
              <x:tblGrid><x:gridCol x:w="1800"/><x:gridCol x:w="1800"/></x:tblGrid>
              <x:tr><x:tc><x:p><x:r><x:t>Table left</x:t></x:r></x:p></x:tc>
                <x:tc><x:p><x:r><x:t>Table right</x:t></x:r></x:p></x:tc></x:tr>
            </x:tbl>
            <x:p><x:r><x:drawing><wp:inline>
              <wp:extent cx="914400" cy="640080"/><wp:docPr id="1" name="Blue photo"/>
              <a:graphic><a:graphicData uri="{base}/drawingml/2006/picture"><pic:pic>
                <pic:nvPicPr><pic:cNvPr id="1" name="blue.jpg"/><pic:cNvPicPr/></pic:nvPicPr>
                <pic:blipFill><a:blip r:embed="rImage"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
                <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="640080"/></a:xfrm>
                  <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
              </pic:pic></a:graphicData></a:graphic>
            </wp:inline></x:drawing></x:r></x:p>
            <x:p><x:r><x:t>Before break</x:t><x:br x:type="page"/><x:t>Second report page</x:t></x:r></x:p>
            <x:sectPr><x:pgSz x:w="12240" x:h="15840"/>
              <x:pgMar x:top="1440" x:bottom="1440" x:left="1440" x:right="1440"/>
            </x:sectPr>
          </x:body></x:document>''')


def inputs(folder, with_helpers):
    paths = {key: folder / name for key, name in {
        'png': 'Green logo.png', 'jpg': 'Blue photo.jpg', 'oriented': 'Oriented phone photo.jpg',
        'gif': 'Moving picture.gif', 'tiff': 'Two scans.tiff', 'webp': 'Red graphic.webp',
        'lossless-webp': 'Red lossless icon.webp',
        'docx': "Résumé d'été 日本語.docx", 'doc': 'Legacy Word.doc',
        'bad-img': 'Broken.png', 'bad-word': 'Broken.docx',
    }.items()}
    folder.mkdir()
    green = Image.new('RGBA', (90, 60), (33, 78, 255, 0))
    green.paste((0, 220, 0, 255), (15, 10, 75, 50))
    green.save(paths['png'], dpi=(144, 96))
    blue = Image.new('RGB', (100, 70), (22, 31, 221))
    blue.save(paths['jpg'], quality=96)
    exif = blue.getexif()
    exif[274] = 6
    blue.save(paths['oriented'], quality=96, exif=exif)
    red = Image.new('RGB', (64, 45), (234, 29, 34))
    red.save(paths['gif'], save_all=True, append_images=[Image.new('RGB', red.size, 'yellow')], duration=[80, 160])
    red.save(paths['tiff'], save_all=True, append_images=[blue.copy()])
    red.save(paths['webp'], quality=96)
    red.save(paths['lossless-webp'], lossless=True)
    paths['bad-img'].write_bytes(b'invalid image')
    paths['bad-word'].write_bytes(b'invalid DOCX')
    word_fixture(paths['docx'], paths['jpg'])

    if with_helpers:
        soffice = shutil.which('soffice.com' if os.name == 'nt' else 'soffice')
        if os.name == 'nt' and not soffice:
            soffice = r'C:\Program Files\LibreOffice\program\soffice.com'
        assert soffice, 'LibreOffice executable missing'
        profile = (folder / 'fixture-profile').as_uri()
        built = subprocess.run([soffice, f'-env:UserInstallation={profile}', '--headless',
                                '--convert-to', 'doc:MS Word 97', '--outdir', str(folder),
                                str(paths['docx'])], capture_output=True, timeout=120)
        generated = paths['docx'].with_suffix('.doc')
        assert built.returncode == 0 and generated.exists(), built.stderr
        generated.rename(paths['doc'])
    return {key: path for key, path in paths.items() if path.exists()}


def verify_images_pdf(output, keys, paths):
    colors = {'png': (0, 220, 0), 'jpg': (22, 31, 221), 'oriented': (22, 31, 221),
              'gif': (234, 29, 34), 'tiff': (234, 29, 34), 'webp': (234, 29, 34)}
    with pdf.open(output) as document:
        index = 0
        for key in keys:
            expected = [colors[key]]
            if key == 'gif':
                expected.append((255, 255, 0))
            elif key == 'tiff':
                expected.append(colors['jpg'])
            for color in expected:
                page = document[index]
                assert not page.get_text() and len(page.get_images()) == 1
                pixmap = page.get_pixmap()
                center = pixmap.pixel(pixmap.width // 2, pixmap.height // 2)
                assert max(abs(a - b) for a, b in zip(center, color)) < 12, (key, center, color)
                if key in ('jpg', 'oriented'):
                    object_id = page.get_images()[0][0]
                    assert document.extract_image(object_id)['image'] == paths[key].read_bytes()
                if key == 'oriented':
                    bbox = pdf.Rect(page.get_image_info()[0]['bbox'])
                    assert abs(bbox.width / bbox.height - .7) < .001
                index += 1
        assert len(document) == index, (len(document), index)


def verify_word(path, fallback):
    with pdf.open(path) as document:
        assert len(document) == 2, f'Expected the explicit Word page break, found {len(document)} pages'
        text = document[0].get_text()
        tokens = ('First report', 'Multiple chunks', 'Content control', 'Table left', 'Table right', 'Before break')
        assert all(token in text for token in tokens), text
        assert 'Second report page' in document[1].get_text()
        if not fallback:
            assert document[0].get_images(), 'LibreOffice dropped the Word image'
            assert round(document[0].rect.width) == 612, 'Word paper size changed'


def verify_image(path, key, target):
    expected = {'png': 'PNG', 'jpg': 'JPEG', 'webp': 'WEBP', 'bmp': 'BMP',
                'gif': 'GIF', 'tiff': 'TIFF', 'ico': 'ICO'}
    with Image.open(path) as image:
        assert image.format == expected[target]
        image.load()
        dimensions = {'png': (90, 60), 'jpg': (100, 70), 'oriented': (70, 100),
                      'webp': (64, 45), 'lossless-webp': (64, 45)}
        assert image.size == ((90, 90) if target == 'ico' else dimensions[key]), image.size
        rgba = image.convert('RGBA')
        if key == 'png':
            assert rgba.getpixel((45, image.height // 2))[1] > 190
            if target in ('png', 'webp', 'ico', 'tiff'):
                assert rgba.getpixel((0, 0))[3] == 0, 'Alpha channel changed'
            if target == 'jpg':
                assert min(rgba.getpixel((0, 0))[:3]) > 240, 'Transparent background is not white'
                assert all(abs(a-b) < 1 for a,b in zip(image.info['dpi'], (144, 96)))
        if key == 'lossless-webp':
            assert rgba.getpixel((20, 20))[:3] == (234, 29, 34)
        if key == 'webp':
            assert max(abs(a-b) for a,b in zip(rgba.getpixel((20, 20))[:3], (234, 29, 34))) < 7


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    parser.add_argument('--worker', type=Path, required=True)
    parser.add_argument('--helpers', action='store_true')
    args = parser.parse_args()
    cli, worker = str(args.cli.resolve()), str(args.worker.resolve())
    base = ROOT / 'build/audit/convert-files'
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    files = inputs(work / 'inputs', args.helpers)
    before = {path: digest(path) for path in files.values()}
    rows = []

    def run(label, keys, target, *, mode='argv', separate=False, helpers=False,
            error=None, alias=False, seed=False, quality='92'):
        folder = work / label
        folder.mkdir()
        command = ['convert', *[str(files[key]) for key in keys], '-t', target, '-q', quality]
        env = dict(os.environ, CONVERTO_OUTPUT_DIR=str(folder), CONVERTO_HISTORY='off',
                   CONVERTO_DATA_DIR=str(work / 'state'), TERM='xterm-256color')
        if not helpers:
            env['CONVERTO_DISABLE_HELPERS'] = '1'
        else:
            env.pop('CONVERTO_DISABLE_HELPERS', None)
        desired = folder / f'Output {label}.{target}'
        if alias:
            os.link(files[keys[0]], desired)
        if seed:
            desired.write_bytes(b'existing output')
        existing = set(folder.iterdir())
        command.extend(['--separate', '-o', str(folder)] if separate else ['-o', str(desired)])
        row = {'case': label}
        try:
            opts = dict(capture_output=True, cwd=ROOT, env=env, encoding='utf-8', errors='replace', timeout=140)
            if mode == 'gui':
                data = {'paths': [str(files[key]) for key in keys], 'directory': str(folder),
                        'name': None if separate else desired.stem,
                        'options': {'format': target, 'quality': quality, 'pdfOutput': 'separate' if separate else 'combined'}}
                proc = subprocess.run([worker], input=json.dumps(data), **opts)
                code, log = proc.returncode, proc.stdout + proc.stderr
            elif mode == 'slash':
                slash = '/convert ' + ' '.join(f'"{part}"' for part in command[1:])
                code, log = console_run([cli], env, [('converto ›', slash), ('Continue', '/exit')])
            elif mode == 'menu':
                code, log = console_run([cli, str(files[keys[0]])], env,
                                        [('Choose [', '1'), ('Target format', target), ('Continue', '')])
            else:
                proc = subprocess.run([cli, *command], **opts)
                code, log = proc.returncode, proc.stdout + proc.stderr
            row['log'] = log[-5000:]
            if error:
                assert code != 0 and error.lower() in log.lower(), log[-700:]
                assert set(folder.iterdir()) == existing, 'Failed run left files or staging'
                if seed:
                    assert desired.read_bytes() == b'existing output'
                if alias:
                    assert digest(desired) == before[files[keys[0]]]
            else:
                assert code == 0, log[-800:]
                outputs = set(folder.iterdir()) - existing
                if separate:
                    assert len(outputs) == len(keys), outputs
                    for key in keys:
                        output = next(path for path in outputs if path.stem.startswith(files[key].stem))
                        verify_images_pdf(output, (key,), files)
                else:
                    assert len(outputs) == 1, outputs
                    output = outputs.pop()
                    if target == 'pdf' and keys[0] in ('docx', 'doc'):
                        verify_word(output, fallback=not helpers)
                        if not helpers:
                            assert 'Built-in DOCX' in log, 'Word fallback was not disclosed'
                    elif target == 'pdf':
                        verify_images_pdf(output, keys, files)
                    else:
                        verify_image(output, keys[0], target)
            row['status'] = 'pass'
        except Exception as exc:
            row.update(status='fail', error=(str(exc) or type(exc).__name__)[-850:])
        rows.append(row)
        print(f"{row['status'].upper()} {label} {row.get('error', '')}", flush=True)

    for mode in ('argv', 'gui'):
        run(f'{mode}-ordered-image-pdf', ('oriented', 'png', 'jpg'), 'pdf', mode=mode)
        run(f'{mode}-separate-image-pdfs', ('png', 'jpg'), 'pdf', mode=mode, separate=True)
        run(f'{mode}-animated-and-multipage', ('gif', 'tiff'), 'pdf', mode=mode)
        run(f'{mode}-word-built-in', ('docx',), 'pdf', mode=mode)
        run(f'{mode}-png-to-jpg', ('png',), 'jpg', mode=mode)
        run(f'{mode}-webp-to-png', ('webp',), 'png', mode=mode)
        if args.helpers:
            run(f'{mode}-word-layout', ('docx',), 'pdf', mode=mode, helpers=True)
            run(f'{mode}-legacy-word', ('doc',), 'pdf', mode=mode, helpers=True)
            run(f'{mode}-png-to-webp', ('png',), 'webp', mode=mode, helpers=True)
            run(f'{mode}-decode-lossless-webp', ('lossless-webp',), 'png', mode=mode, helpers=True)
    for target in ('bmp', 'gif', 'tiff', 'ico'):
        run(f'png-to-{target}', ('png',), target)
    run('photo-orientation-to-png', ('oriented',), 'png')
    run('corrupt-later-image-rollback', ('png', 'bad-img'), 'pdf', error='Broken.png', seed=True)
    run('corrupt-later-image-app', ('png', 'bad-img'), 'pdf', error='Broken.png', mode='gui')
    run('corrupt-word', ('bad-word',), 'pdf', error='central directory')
    run('invalid-quality', ('png',), 'jpg', quality='120', error='quality')
    run('protect-hard-linked-input', ('png',), 'png', alias=True, error='separate from the input')
    run('webp-helper-unavailable', ('png',), 'webp', error='cwebp')
    run('lossless-webp-helper-unavailable', ('lossless-webp',), 'png', error='dwebp')
    run('slash-separate-images', ('png', 'jpg'), 'pdf', mode='slash', separate=True)
    run('file-menu-image-pdf', ('png',), 'pdf', mode='menu')
    if args.helpers:
        run('legacy-word-helper-unavailable', ('doc',), 'pdf', error='LibreOffice')

    assert all(digest(path) == expected for path, expected in before.items()), 'An input file changed'
    (work / 'results.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    assert all(row['status'] == 'pass' for row in rows), f'Failures in {work / "results.json"}'


if __name__ == '__main__':
    main()
