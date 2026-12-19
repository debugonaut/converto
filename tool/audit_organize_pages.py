#!/usr/bin/env python3
"""Verify Organize pages in the app worker, command line, and native console."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pymupdf as pdf

from audit_merge_pdf import make_inputs
from audit_pdf_compression import ROOT, console_run, digest


def check_output(path, source, selection, rotations, rich):
    with pdf.open(path) as result, pdf.open(source) as original:
        assert len(result) == len(selection), (len(result), selection)
        retained = {result.page_xref(index) for index in range(len(result))}
        stored = {xref for xref in range(1, result.xref_length())
                  if result.xref_get_key(xref, 'Type')[1] == '/Page'}
        assert len(retained) == len(result), 'Repeated pages share a PDF page object'
        assert retained == stored, f'Output contains omitted pages: {stored - retained}'
        for index, (number, angle) in enumerate(zip(selection, rotations, strict=True)):
            old = original[number - 1]
            new = result[index]
            start = old.rotation
            expected = (start + angle) % 360
            assert new.rotation == expected, (index, new.rotation, expected)
            if angle:
                old.set_rotation(expected)
            assert old.rect == new.rect and old.cropbox == new.cropbox, (old.rect, new.rect)
            assert old.get_text() == new.get_text(), (number, old.get_text(), new.get_text())
            assert old.get_pixmap().samples == new.get_pixmap().samples, (
                f'Page {number} rotated by {angle} renders differently'
            )
            assert [(w.field_name, w.field_value) for w in old.widgets()] == [
                (w.field_name, w.field_value) for w in new.widgets()]
            assert [(a.type, a.info['content']) for a in old.annots()] == [
                (a.type, a.info['content']) for a in new.annots()]
            if angle:
                old.set_rotation(start)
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
    base = ROOT / 'build/audit/organize-pages'
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='run-', dir=base))
    files = make_inputs(work / 'inputs')
    originals = {path: digest(path) for path in files.values()}
    rows = []

    def run(label, keys=('later',), *, switches=(), selection=(), rotations=None,
            mode='argv', options=None, error=None, seed=False, destination=None, cancel=False):
        folder = work / label
        folder.mkdir()
        input_paths = [str(files[key]) for key in keys]
        env = dict(os.environ, CONVERTO_OUTPUT_DIR=str(folder),
                   CONVERTO_DATA_DIR=str(work / 'state'), TERM='xterm-256color')
        output = folder / 'Arranged.pdf'
        if destination == 'source':
            output = files[keys[0]]
        elif destination == 'hardlink':
            os.link(files[keys[0]], output)
        elif seed:
            output.write_bytes(b'previous output')
        before = {path: digest(path) for path in folder.iterdir()}
        command = [*input_paths, *switches]
        if destination != 'default':
            command.extend(['-o', str(output)])
        row = {'case': label}
        try:
            process_options = dict(capture_output=True, cwd=ROOT, env=env,
                                   encoding='utf-8', errors='replace', timeout=90)
            outputs = None
            if mode == 'gui':
                request = {'paths': input_paths, 'directory': str(folder), 'name': 'Arranged',
                           'options': options or {}, 'cancel': cancel}
                proc = subprocess.run([worker], input=json.dumps(request), **process_options)
                code, log = proc.returncode, proc.stdout + proc.stderr
                if code == 0:
                    outputs = [Path(path) for path in json.loads(proc.stdout.splitlines()[-1])['outputs']]
            elif mode in ('slash', 'pipe'):
                slash = '/organize ' + ' '.join(f'"{arg}"' for arg in command)
                if mode == 'pipe':
                    proc = subprocess.run([cli, 'interactive'], input=slash+'\n/exit\n', **process_options)
                    code, log = proc.returncode, proc.stdout + proc.stderr
                else:
                    code, log = console_run([cli], env, [('converto ›', slash), ('Continue', '/exit')])
            elif mode == 'menu':
                code, log = console_run([cli, input_paths[0]], env, [
                    ('Choose [', '9'), ('New page order', ''), ('Pages to delete', '2'),
                    ('Clockwise rotations', '90,270'), ('Continue', '')])
            else:
                proc = subprocess.run([cli, 'organize', *command], **process_options)
                code, log = proc.returncode, proc.stdout + proc.stderr
            row['log'] = log[-5000:]
            if error:
                assert code != 0 and error.lower() in log.lower(), log[-900:]
                assert set(folder.iterdir()) == before.keys(), 'Failure left output or staging'
                assert all(digest(path) == hashed for path, hashed in before.items())
            else:
                assert code == 0, log[-900:]
                new = set(folder.iterdir()) - before.keys()
                if seed and mode != 'gui':
                    new.add(output)
                if outputs is None:
                    outputs = list(new)
                assert set(outputs) == new and len(outputs) == 1, outputs
                if mode == 'gui' and seed:
                    assert digest(output) == before[output]
                if destination == 'default':
                    suffix = 'pages-removed' if '--delete' in switches or mode == 'menu' else 'organized'
                    assert outputs[0].name == f'{files[keys[0]].stem}_{suffix}.pdf'
                elif mode != 'gui':
                    assert outputs == [output]
                check_output(outputs[0], files[keys[0]], selection,
                             rotations or [0] * len(selection), keys[0] == 'later')
                row['pages'] = len(selection)
            row['status'] = 'pass'
        except Exception as exc:
            row.update(status='fail', error=(str(exc) or type(exc).__name__)[-900:])
        rows.append(row)
        print(f"{row['status'].upper()} {label} {row.get('error', '')}", flush=True)

    run('reorder', switches=('--order', '3,1-2'), selection=(3, 1, 2), destination='default')
    run('delete-by-omission', switches=('--order', '2,1'), selection=(2, 1))
    run('delete-explicit', switches=('--delete', '3'), selection=(1, 2), destination='default')
    run('delete-range', switches=('--delete', '1-2'), selection=(3,))
    run('rotate-unrotated', ('first',), switches=('-r', '180,90'), selection=(1, 2), rotations=(180, 90))
    run('rotate-inherited', switches=('--rotate', '270,90,180'), selection=(1, 2, 3),
        rotations=(270, 90, 180))
    run('reorder-rotate-and-duplicate', switches=('--order', '3,1,3,2', '-r', '90,0,180,270'),
        selection=(3, 1, 3, 2), rotations=(90, 0, 180, 270))
    run('duplicate-linked-page', switches=('--order', '1,1,3', '-r', '0,90,0'),
        selection=(1, 1, 3), rotations=(0, 90, 0))
    run('delete-and-rotate', switches=('--delete', '2', '-r', '90,270'),
        selection=(1, 3), rotations=(90, 270), seed=True)
    run('reject-remove-all', switches=('--delete', '1-3'), error='at least one page', seed=True)
    run('reject-out-of-range', switches=('--order', '1,4'), error='outside 1-3')
    run('reject-empty-order', switches=('--order', ''), error='empty page selection')
    run('reject-invalid-angles', switches=('--rotate', '45,90,0'), error='0, 90, 180 or 270')
    run('reject-invalid-rotation-list', switches=('--rotate', '90,,180'), error='comma-separated')
    run('reject-length-mismatch', switches=('--order', '3,1', '-r', '90'), error='do not match', seed=True)
    run('reject-conflicting-options', switches=('--order', '1,2', '--delete', '3'), error='either')
    run('reject-missing-edit', error='Provide --order')
    run('reject-second-input', ('later', 'first'), switches=('--order', '1'), error='exactly one PDF')
    run('reject-source-alias', switches=('--order', '1'), destination='source', error='aliases the input')
    run('reject-hardlink-alias', switches=('--order', '1'), destination='hardlink', error='aliases the input')
    run('reject-locked-pdf', ('locked',), switches=('--order', '1'), error='password')
    run('reject-corrupt-pdf', ('bad',), switches=('--order', '1'), error='cross-reference')
    run('slash-positional-order', switches=('3,1', '--rotate=180,90'), mode='slash',
        selection=(3, 1), rotations=(180, 90))
    run('slash-delete', switches=('--delete', '3'), mode='pipe', selection=(1, 2))
    run('slash-rejects-conflicting-options', switches=('--order', '1', '--delete', '3'), mode='pipe',
        error='either')
    run('native-file-menu', mode='menu', destination='default', selection=(1, 3), rotations=(90, 270))
    run('app-reorder-rotate-delete', mode='gui', options={'pages': '3,1', 'pageRotations': [90, 180]},
        selection=(3, 1), rotations=(90, 180))
    run('app-removes-links-to-deleted-pages', mode='gui', options={'pages': '2,1'},
        selection=(2, 1))
    run('app-repeated-page-with-distinct-rotations', mode='gui', seed=True,
        options={'pages': '3,1,3,2', 'pageRotations': [270, 0, 90, 180]},
        selection=(3, 1, 3, 2), rotations=(270, 0, 90, 180))
    run('app-rejects-empty-selection', mode='gui', options={'pages': ''}, error='empty page selection')
    run('app-cancellation', mode='gui', cancel=True, options={'pages': '3,2,1'}, error='cancelled')
    run('app-rolls-back-on-bad-second-input', ('later', 'bad'), mode='gui', seed=True,
        options={'pages': '1'}, error='Broken.pdf')
    assert all(digest(path) == hashed for path, hashed in originals.items()), 'An input was modified'
    (work / 'results.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding='utf-8')
    failed = sum(row['status'] == 'fail' for row in rows)
    print(f'{len(rows) - failed} passed, {failed} failed. Results in {work}')
    return int(failed > 0)


if __name__ == '__main__':
    raise SystemExit(main())
