#!/usr/bin/env python3
"""Verify Split PDF page data, destinations, size limits and native consoles."""
import argparse
import json
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

import pymupdf as pdf

from audit_merge_pdf import make_inputs as merge_fixtures
from audit_pdf_compression import ROOT, console_run, digest


def make_inputs(folder):
    prior = merge_fixtures(folder)
    files = {'rich': prior['later'], 'locked': prior['locked'], 'broken': prior['bad'],
             'many': folder / 'Twelve pages.pdf', 'large': folder / 'Large middle page.pdf'}
    for key, count in [('many', 12), ('large', 4)]:
        with pdf.open() as document:
            for index in range(count):
                page = document.new_page(width=186 + index * 3, height=158 + index)
                page.insert_text((25, 34), f'Page identifier {index + 1}')
                if key == 'large' and index == 2:
                    noise = random.Random(13).randbytes(150 * 150 * 3)
                    raster = pdf.Pixmap(pdf.csRGB, 150, 150, noise, False)
                    page.insert_image(pdf.Rect(25, 48, 145, 146), pixmap=raster)
                page.set_rotation((index % 4) * 90)
            document.set_toc([[1, f'Page {number}', number] for number in range(1, count + 1)])
            document.save(files[key], deflate=True, use_objstms=1)
    return files


def check_result(path, source, selection, rich=False):
    with pdf.open(path) as result, pdf.open(source) as original:
        assert len(result) == len(selection), (len(result), selection)
        visible = {result.page_xref(index) for index in range(len(result))}
        assert len(visible) == len(result), 'Repeated outputs must have distinct PDF page references'
        stored = {xref for xref in range(1, result.xref_length())
                  if result.xref_get_key(xref, 'Type')[1] == '/Page'}
        assert stored == visible, f'Output still contains omitted pages: {stored - visible}'
        for index, number in enumerate(selection):
            old = original[number - 1]
            new = result[index]
            assert old.rect == new.rect and old.rotation == new.rotation
            assert old.get_text() == new.get_text(), (number, old.get_text(), new.get_text())
            assert old.get_pixmap().samples == new.get_pixmap().samples, f'Page {number} rendered differently'
            assert [(w.field_name, w.field_value) for w in old.widgets()] == [
                    (w.field_name, w.field_value) for w in new.widgets()]
            if rich and number in (1, 2):
                links = new.get_links()
                local = [link['page'] for link in links if link['kind'] == pdf.LINK_GOTO]
                assert local == ([selection.index(3)] if 3 in selection else []), links
                if number == 1:
                    assert any(link.get('uri') == 'https://example.com/report' for link in links)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    parser.add_argument('--worker', type=Path, required=True)
    args = parser.parse_args()
    cli, worker = str(args.cli.resolve()), str(args.worker.resolve())
    base = ROOT / 'build/audit/split-pdf'
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    files = make_inputs(work / 'inputs')
    originals = {path: digest(path) for path in files.values()}
    rows = []

    def run(label, keys=('rich',), *, switches=(), options=None, groups=None, mode='argv',
            limit=None, allow_large=False, error=None, seed=False, cancel=False):
        folder = work / label
        folder.mkdir()
        inputs = [str(files[key]) for key in keys]
        env = dict(os.environ, CONVERTO_OUTPUT_DIR=str(folder),
                   CONVERTO_DATA_DIR=str(work / 'state'), TERM='xterm-256color')
        existing = folder / (f'{files[keys[0]].stem}_part1.pdf' if mode != 'gui' else 'Sections.pdf')
        if seed:
            existing.write_bytes(b'existing output')
        before = set(folder.iterdir())
        command = ['split', *inputs, *switches, '-o', str(folder)]
        row = {'case': label}
        try:
            process_options = dict(capture_output=True, cwd=ROOT, env=env, encoding='utf-8', errors='replace', timeout=90)
            outputs = None
            if mode == 'gui':
                request = {'paths': inputs, 'directory': str(folder), 'name': 'Sections',
                           'options': options or {}, 'cancel': cancel}
                proc = subprocess.run([worker], input=json.dumps(request), **process_options)
                code, log = proc.returncode, proc.stdout + proc.stderr
                if code == 0:
                    outputs = [Path(path) for path in json.loads(proc.stdout.splitlines()[-1])['outputs']]
            elif mode in ('slash', 'pipe'):
                slash = '/split ' + ' '.join(f'"{arg}"' for arg in command[1:])
                if mode == 'pipe':
                    proc = subprocess.run([cli, 'interactive'], input=slash+'\n/exit\n', **process_options)
                    code, log = proc.returncode, proc.stdout + proc.stderr
                else:
                    code, log = console_run([cli], env, [('converto ›', slash), ('Continue', '/exit')])
            elif mode == 'menu':
                code, log = console_run([cli, inputs[0]], env, [('Choose [', '3'),
                                        ('Split every N pages', 'one 3,1'), ('Continue', '')])
            else:
                proc = subprocess.run([cli, *command], **process_options)
                code, log = proc.returncode, proc.stdout + proc.stderr
            row['log'] = log[-5000:]
            if seed:
                assert existing.read_bytes() == b'existing output'
            if error:
                assert code != 0 and error.lower() in log.lower(), log[-800:]
                assert set(folder.iterdir()) == before, 'Failure left output parts or staging'
            else:
                assert code == 0, log[-800:]
                new = set(folder.iterdir()) - before
                if outputs is None:
                    outputs = sorted(new, key=lambda path: int(re.search(r'_part(\d+)', path.stem)[1]))
                assert set(outputs) == new and outputs
                if groups is None:
                    groups = []
                    start = 1
                    for output in outputs:
                        with pdf.open(output) as document:
                            groups.append(tuple(range(start, start + len(document))))
                            start += len(document)
                    with pdf.open(files[keys[0]]) as source:
                        assert start == len(source) + 1, groups
                assert len(outputs) == len(groups)
                for output, selection in zip(outputs, groups, strict=True):
                    check_result(output, files[keys[0]], selection, keys[0] == 'rich')
                    if limit is not None and output.stat().st_size > limit:
                        assert allow_large and len(selection) == 1, (output, output.stat().st_size)
                if allow_large:
                    assert any(output.stat().st_size > limit for output in outputs)
                    assert 'exceed the target size' in log
                row['parts'] = len(outputs)
                row['pages'] = sum(len(selection) for selection in groups)
            row['status'] = 'pass'
        except Exception as exc:
            row.update(status='fail', error=(str(exc) or type(exc).__name__)[-850:])
        rows.append(row)
        print(f"{row['status'].upper()} {label} {row.get('error', '')}", flush=True)

    run('count-with-remainder', switches=('--every','2'), groups=[(1,2),(3,)])
    run('numeric-order-beyond-nine', ('many',), groups=[(n,) for n in range(1,13)])
    run('large-count', switches=('--every','2147483647'), groups=[(1,2,3)])
    run('ranges-in-supplied-order', switches=('--pages','2-3,1,2'), groups=[(2,3),(1,),(2,)])
    run('one-ordered-pdf-with-repeat', switches=('--pages','3,1,3,2','--combine'), groups=[(3,1,3,2)])
    run('one-page-selection', switches=('--pages','2','--combine'), groups=[(2,)])
    run('colliding-name', switches=('--every','2'), groups=[(1,2),(3,)], seed=True)
    run('size-check-after-link-rewrite', switches=('--size','2.5KB'), limit=2560)
    run('size-reject-oversized-later-page', ('large',), switches=('--size','15KB'), error='Page 3', seed=True)
    run('size-keep-oversized-page', ('large',), switches=('--size','15KB','--allow-oversized'), limit=15360, allow_large=True)
    run('reject-out-of-range', switches=('--pages','1,4'), error='outside 1-3', seed=True)
    run('reject-conflicting-options', switches=('--every','2','--pages','1'), error='one split mode')
    run('reject-second-input', ('rich','many'), error='exactly one PDF')
    run('reject-empty-page-selection', switches=('--pages',''), error='Empty page selection')
    run('reject-locked-pdf', ('locked',), error='password')
    run('reject-corrupt-pdf', ('broken',), error='cross-reference')
    run('slash-ranges', switches=('--pages','3,1','--combine'), groups=[(3,1)], mode='slash')
    run('slash-conflicting-options', switches=('--every','2','--size','5KB'), error='one split mode', mode='pipe')
    run('native-file-menu-selection', groups=[(3,1)], mode='menu')
    run('app-count', groups=[(1,2),(3,)], mode='gui', options={'splitMode':'count','every':2,'pages':'garbage'})
    run('app-ranges', groups=[(2,3),(1,)], mode='gui', options={'splitMode':'ranges','pages':'2-3,1'})
    run('app-combine-and-name-collision', groups=[(3,1,3)], mode='gui', seed=True,
        options={'splitMode':'selection','pages':'3,1,3'})
    run('app-size-keeps-large-page', ('large',), mode='gui', limit=15360, allow_large=True,
        options={'splitMode':'size','maxSizeMb':15360 / (1024*1024)})
    run('app-cancellation', ('many',), mode='gui', cancel=True, error='cancelled')
    run('app-rolls-back-earlier-input', ('rich','broken'), mode='gui', error='Broken.pdf', seed=True)

    assert all(digest(path) == sha for path, sha in originals.items()), 'An input changed'
    (work / 'results.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
    assert all(row['status'] == 'pass' for row in rows), f'Failures in {work / "results.json"}'


if __name__ == '__main__':
    main()
