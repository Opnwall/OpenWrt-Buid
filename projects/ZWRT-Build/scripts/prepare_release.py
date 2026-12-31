#!/usr/bin/env python3
"""Validate all six existing device artifacts and prepare collision-free assets."""
import hashlib
from pathlib import Path
import re
import shutil
import sys

DEVICES = ('SG350H', 'F7005MV3', 'G7615AV5', 'G7715V5', 'G7615V1', 'HX5-FM1Pro')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def prepare(source, destination):
    copies = []
    names = set()
    for device in DEVICES:
        folder = source / ('firmware-' + device)
        if not (folder / f'source-{device}.txt').is_file():
            raise ValueError(f'Missing source revision: {device}')
        manifest = folder / 'SHA256_MANIFEST.txt'
        if not manifest.is_file() or not list(folder.glob('*squashfs-sysupgrade.bin')):
            raise ValueError(f'Missing completed firmware/manifest: {device}')
        listed = set()
        for line in manifest.read_text().splitlines():
            match = re.fullmatch(r'([0-9a-f]{64}) [ *](.+)', line)
            if not match:
                raise ValueError(f'Invalid checksum entry: {device}: {line}')
            digest, name = match.groups()
            if Path(name).name != name or name in listed:
                raise ValueError(f'Invalid/duplicate filename: {device}: {name}')
            path = folder / name
            if not path.is_file() or sha256(path) != digest:
                raise ValueError(f'Checksum mismatch: {device}: {name}')
            listed.add(name)
        actual = {p.name for p in folder.iterdir() if p.is_file()} - {manifest.name}
        if listed != actual:
            raise ValueError(f'Manifest does not cover all files: {device}')
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            name = f'SHA256_MANIFEST-{device}.txt' if path == manifest else path.name
            if name in names:
                raise ValueError(f'Release asset filename collision: {name}')
            names.add(name)
            copies.append((path, name))
        print(f'PASS {device}: {len(listed)} files verified')
    if destination.exists() and any(destination.iterdir()):
        raise ValueError(f'Output directory must be empty: {destination}')
    destination.mkdir(parents=True, exist_ok=True)
    for path, name in copies:
        shutil.copy2(path, destination / name)
    sums = ''.join(f'{sha256(path)}  {path.name}\n'
                   for path in sorted(destination.iterdir()))
    (destination / 'SHA256SUMS').write_text(sums)
    print(f'Prepared {len(copies)} assets + SHA256SUMS in {destination}')


if __name__ == '__main__':
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
