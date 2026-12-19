from pathlib import Path
import hashlib
import shutil
import sys
import tarfile
import zipfile

root = Path(sys.argv[1])
assets = root / 'release'
assets.mkdir(exist_ok=True)
targets = {
    'macos-app-AppleSilicon': ['Converto-macOS-arm64.zip', 'Converto-macOS-arm64.dmg'],
    'macos-app-Intel': ['Converto-macOS-x86_64.zip', 'Converto-macOS-x86_64.dmg'],
    'windows-app-x64': ['Converto-Windows-x64.zip'],
    'linux-app-x64': ['Converto-Linux-x64.tar.gz', 'Converto-Linux-amd64.deb'],
    'cli-macOS': ['Converto-Darwin-arm64-CLI.zip'],
    'cli-Windows': ['Converto-Windows-AMD64-CLI.zip'],
    'cli-Linux': ['Converto-Linux-x86_64-CLI.zip'],
    'ios-simulator-preview': ['Converto-iOS-Simulator.zip'],
    'ios-device-unsigned': ['Converto-iOS-unsigned.zip'],
    'android-preview-apks': [
        (f'app-{abi}-release.apk', f'Converto-Android-{abi}.apk')
        for abi in ('arm64-v8a', 'armeabi-v7a', 'x86_64')
    ],
}
desktop_only = '--desktop-and-android' in sys.argv
if desktop_only:
    targets = {name: items for name, items in targets.items() if not name.startswith('ios-')}
checks = []
for artifact, members in targets.items():
    [directory] = [path for path in root.rglob(artifact) if path.is_dir()]
    for member in members:
        name, release_name = (member, member) if isinstance(member, str) else member
        [source] = list(directory.rglob(name))
        assert source.stat().st_size > 100_000, (name, source.stat().st_size)
        if name.endswith(('.zip', '.apk')):
            with zipfile.ZipFile(source) as archive:
                assert archive.testzip() is None, name
                names = archive.namelist()
                if '-CLI.zip' in name:
                    executable = 'converto.exe' if '-Windows-' in name else 'converto'
                    assert f'bin/{executable}' in names
                    assert any(item.startswith('lib/') for item in names)
                elif name.endswith('.apk'):
                    assert 'AndroidManifest.xml' in names and 'classes.dex' in names
                elif name == 'Converto-Windows-x64.zip':
                    assert 'Converto.exe' in names
                elif name.startswith('Converto-macOS-'):
                    assert 'Converto.app/Contents/MacOS/Converto' in names
                else:
                    assert any(item.endswith('.app/Info.plist') for item in names)
        elif name.endswith('.dmg'):
            with source.open('rb') as stream:
                stream.seek(-512, 2)
                assert stream.read(4) == b'koly', name
        elif name.endswith('.deb'):
            with source.open('rb') as stream:
                assert stream.read(8) == b'!<arch>\n', name
        elif name.endswith('.tar.gz'):
            with tarfile.open(source) as archive:
                assert any(member.name.endswith('/converto') and member.isfile() for member in archive), name
        release_file = assets / release_name
        shutil.copyfile(source, release_file)
        with release_file.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        checks.append(f'{digest}  {release_name}')
        print(release_name, release_file.stat().st_size)
assert len(checks) == (13 if desktop_only else 15)
if not desktop_only:
    (assets / 'SHA256SUMS.txt').write_text('\n'.join(sorted(checks)) + '\n', encoding='utf-8')
