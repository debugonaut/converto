#!/usr/bin/env python3
"""Check ordered merges with an independent PDF reader and native consoles."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image
import pymupdf as pdf

from audit_pdf_compression import ROOT, console_run, digest


def make_inputs(folder):
    folder.mkdir()
    paths = {name: folder / filename for name, filename in {
        'first': "First report.pdf", 'later': "Résumé d'été 日本語.pdf",
        'png': 'Transparent green.png', 'jpg': 'Blue photo.jpg',
        'locked': 'Locked.pdf', 'bad': 'Broken.pdf',
        'broken-photo': 'Broken.png', 'unsupported': 'Unrelated.txt',
    }.items()}
    with pdf.open() as doc:
        for index in range(2):
            page = doc.new_page(width=270, height=180 + index * 9)
            page.insert_text((40, 70), f'First report {index}')
            page.draw_rect(pdf.Rect(29, 42, 202, 106), color=(0, 0, 1))
        doc.save(paths['first'])
        doc.save(paths['locked'], encryption=pdf.PDF_ENCRYPT_AES_256,
                 owner_pw='audit owner', user_pw='audit user')
    with pdf.open() as doc:
        for index in range(3):
            page = doc.new_page(width=310, height=210)
            page.insert_text((40, 80), f'Later report {index}')
            page.draw_rect(pdf.Rect(58, 89, 162, 145), color=None, fill=(.8, .2, .3))
        first = doc[0]
        first.insert_link({'kind': pdf.LINK_GOTO, 'from': pdf.Rect(20, 20, 40, 40),
                           'page': 2, 'to': pdf.Point(35, 40)})
        first.insert_link({'kind': pdf.LINK_URI, 'from': pdf.Rect(50, 25, 80, 45),
                           'uri': 'https://example.com/report'})
        note = first.add_rect_annot(pdf.Rect(95, 24, 143, 49))
        note.set_colors(stroke=(1, 0, 0))
        note.set_info(content='Keep this note')
        note.update()
        widget = pdf.Widget()
        widget.field_name = 'department'
        widget.field_type = pdf.PDF_WIDGET_TYPE_TEXT
        widget.field_value = 'Audit department'
        widget.rect = pdf.Rect(100, 146, 200, 180)
        doc[1].add_widget(widget)

        # Inherit all four page-tree attributes through an indirect parent.
        parent = int(doc.xref_get_key(doc.page_xref(0), 'Parent')[1].split()[0])
        doc.xref_set_key(parent, 'Resources', doc.xref_get_key(doc.page_xref(0), 'Resources')[1])
        for key, value in {'MediaBox': '[0 0 310 210]', 'CropBox': '[10 15 292 199]',
                           'Rotate': '90', 'Resources': None}.items():
            if value is not None:
                doc.xref_set_key(parent, key, value)
            for index in range(3):
                doc.xref_set_key(doc.page_xref(index), key, 'null')
        doc.xref_set_key(doc.page_xref(2), 'UserUnit', '1.25')

        named = doc.xref_length()
        doc.update_object(doc.get_new_xref(), f'<< /Names [(last page) [{doc.page_xref(2)} 0 R /Fit]] >>')
        doc.xref_set_key(doc.pdf_catalog(), 'Names', f'<< /Dests {named} 0 R >>')
        # Save once to expose the annotation xrefs to PyMuPDF.
        interim = folder / 'source catalog.pdf'
        doc[1].insert_link({'kind': pdf.LINK_GOTO, 'from': pdf.Rect(25, 25, 45, 45),
                            'page': 2, 'to': pdf.Point(0, 0)})
        doc.save(interim)
    with pdf.open(interim) as doc:
        link = doc[1].get_links()[0]['xref']
        doc.xref_set_key(link, 'A', '<< /S /GoTo /D (last page) >>')
        doc.save(paths['later'], deflate=True, use_objstms=1)
    interim.unlink()

    image = Image.new('RGBA', (64, 45), (0, 0, 0, 0))
    image.paste((0, 175, 0, 255), (16, 10, 48, 35))
    image.save(paths['png'])
    Image.new('RGB', (53, 66), (25, 40, 215)).save(paths['jpg'], quality=92)
    for key in ('bad', 'broken-photo', 'unsupported'):
        paths[key].write_text('Invalid test input', encoding='utf-8')
    return paths


def check_pdf(path, keys, files):
    with pdf.open(path) as merged:
        offset = 0
        for key in keys:
            if key in ('png', 'jpg'):
                page = merged[offset]
                assert len(page.get_images()) == 1 and not page.get_text()
                pix = page.get_pixmap()
                r, g, b = pix.pixel(pix.width // 2, pix.height // 2)
                if key == 'png':
                    assert g > 155 and r < 25 and b < 25
                    assert pix.pixel(1, 1) == (255, 255, 255)
                else:
                    assert b > 180 and r < 60 and g < 60
                    xref = page.get_images()[0][0]
                    assert merged.extract_image(xref)['image'] == files[key].read_bytes()
                offset += 1
                continue
            with pdf.open(files[key]) as original:
                assert not original.is_encrypted
                for source in original:
                    result = merged[offset + source.number]
                    assert tuple(result.rect) == tuple(source.rect), (offset, source.number, result.rect, source.rect)
                    assert tuple(result.cropbox) == tuple(source.cropbox)
                    assert result.rotation == source.rotation
                    assert result.get_text() == source.get_text(), (offset, source.number, result.get_text(), source.get_text())
                    # Validate that resources, drawing commands and annotation appearances survived.
                    assert result.get_pixmap().samples == source.get_pixmap().samples
                    assert [(a.type, a.info['content']) for a in result.annots()] == [
                        (a.type, a.info['content']) for a in source.annots()]
                    assert [(w.field_name, w.field_value) for w in result.widgets()] == [
                        (w.field_name, w.field_value) for w in source.widgets()]
                    if key == 'later' and source.number in (0, 1):
                        links = result.get_links()
                        assert links[0]['kind'] == pdf.LINK_GOTO and links[0]['page'] == offset + 2, links
                        if source.number == 0:
                            assert links[0]['to'] == source.get_links()[0]['to']
                            assert links[1]['uri'] == 'https://example.com/report'
                offset += len(original)
        assert len(merged) == offset
        return offset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    args = parser.parse_args()
    cli = str(args.cli.resolve())
    base = ROOT / 'build/audit/merge-pdf'
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    files = make_inputs(work / 'inputs')
    hashes = {path: digest(path) for path in files.values()}
    rows = []

    def run(label, keys=('first', 'later'), *, channel='argv', output=None, reject=None,
            seed=False, alias=None, extra=()):
        folder = work / label
        folder.mkdir()
        env = dict(os.environ, CONVERTO_OUTPUT_DIR=str(folder),
                   CONVERTO_DATA_DIR=str(work / 'state'), TERM='xterm-256color')
        inputs = [str(files[key]) for key in keys]
        destination = folder / (output or 'merged.pdf')
        if alias == 'source':
            destination = files[keys[0]]
        if alias == 'hardlink':
            os.link(inputs[0], destination)
        if seed:
            destination.write_bytes(b'Existing result')
        existing = set(folder.iterdir())
        tail = [*inputs, *extra]
        if output or alias:
            tail += ['--output', str(destination)]
        result = {'case': label}
        try:
            if channel == 'argv' or channel == 'pipe':
                command = [cli, 'merge', *tail] if channel == 'argv' else [cli, 'interactive']
                shell_input = '/merge ' + ' '.join(f'"{part}"' for part in tail) + '\n/exit\n'
                child = subprocess.run(command, input=shell_input if channel == 'pipe' else None,
                                       cwd=ROOT, env=env, capture_output=True, encoding='utf-8',
                                       errors='replace', timeout=90)
                code, log = child.returncode, child.stdout + child.stderr
            elif channel == 'slash':
                slash = '/merge ' + ' '.join(f'"{part}"' for part in tail)
                code, log = console_run([cli], env, [('converto ›', slash), ('Continue', '/exit')])
            elif channel == 'prompt':
                code, log = console_run([cli], env, [('converto ›', f'/merge "{inputs[0]}"'),
                                                    ('Add PDFs or images', f'"{inputs[1]}"'),
                                                    ('Continue', '/exit')])
            else:
                code, log = console_run([cli, inputs[0]], env, [('Choose [', '2'),
                                                               ('Add PDFs or images', f'"{inputs[1]}"'),
                                                               ('Continue', '')])
            result['log'] = log[-5000:]
            if reject:
                assert code != 0 and reject.lower() in log.lower(), log[-700:]
                assert set(folder.iterdir()) == existing, 'Failure left artifacts'
                if seed:
                    assert destination.read_bytes() == b'Existing result'
            else:
                assert code == 0, log[-700:]
                if seed and output is None:
                    assert destination.read_bytes() == b'Existing result'
                    destination = folder / 'merged_1.pdf'
                assert set(folder.iterdir()) == existing | {destination}
                result['pages'] = check_pdf(destination, keys, files)
            result['status'] = 'pass'
        except Exception as error:
            result.update(status='fail', error=str(error) or type(error).__name__)
        rows.append(result)
        print(f"{result['status'].upper()} {label} {result.get('error', '')}", flush=True)

    run('inherited-geometry-links-forms')
    run('reverse-order', ('later', 'first'))
    run('repeated-input', ('later', 'first', 'later'))
    run('mixed-input-order', ('png', 'first', 'jpg', 'later'), output='Combined résumé.pdf')
    run('images-only', ('jpg', 'png'))
    run('default-name-collision', seed=True)
    run('replace-existing-result', seed=True, output='Explicit.pdf')
    run('corrupt-later-pdf', ('first', 'bad'), seed=True, output='Preserve.pdf', reject='Broken.pdf')
    run('corrupt-later-image', ('first', 'png', 'broken-photo'), reject='Broken.png')
    run('locked-first', ('locked', 'first'), reject='password')
    run('locked-later', ('first', 'locked'), reject='password')
    run('unsupported-source', ('first', 'unsupported'), reject='Unrelated.txt')
    run('one-input', ('first',), reject='at least two')
    run('source-alias', alias='source', reject='separate from the input')
    run('hardlink-alias', alias='hardlink', reject='separate from the input')
    run('wrong-output-extension', output='Wrong.txt', reject='extension')
    run('slash-missing-output', channel='pipe', extra=('-o',), reject='Missing value')
    run('slash-output', ('first', 'png'), channel='slash', output='Slash output.pdf')
    run('slash-one-file-prompt', ('first', 'png'), channel='prompt')
    run('file-menu-mixed', ('first', 'png'), channel='menu')

    assert all(digest(path) == value for path, value in hashes.items()), 'An input changed'
    (work / 'results.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    assert all(row['status'] == 'pass' for row in rows), f'Failures in {work / "results.json"}'


if __name__ == '__main__':
    main()
