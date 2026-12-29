#!/usr/bin/env python3
"""Exact, shared cache for native Go SDKs and their OpenWrt host build stamps.

Only installed Go SDKs and completion stamps are saved, not bootstrap source
and object trees. Source mtimes are normalized before the first build so
OpenWrt's mtime-based prepared-stamp names survive a fresh feed checkout.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

FEED = 'feeds/packages/lang/golang'
CACHE = '.go-host-cache'
EPOCH = 946684800
HOST_CONFIG = ('CONFIG_GOLANG_', 'CONFIG_HOST_', 'CONFIG_OPTIMIZE_HOST_TOOLS',
               'CONFIG_AUTOREBUILD', 'CONFIG_AUTOREMOVE', 'CONFIG_CCACHE')


def source_files(src):
    return sorted(path for path in (src / FEED).rglob('*')
                  if path.is_file() and '.git' not in path.parts)


def key(src):
    files = source_files(src)
    if not files:
        raise ValueError('Go feed not installed')
    digest = hashlib.sha256()

    def add(name, data):
        digest.update(name.encode() + b'\0' + len(data).to_bytes(8, 'big') + data)

    tracked = subprocess.check_output(
        ['git', '-C', str(src), 'ls-files', '-z', '--', 'rules.mk', 'include', 'scripts']
    ).decode().split('\0')
    for name in sorted(filter(None, tracked)):
        path = src / name
        add(name, os.readlink(path).encode() if path.is_symlink() else path.read_bytes())
    for path in files:
        add(path.relative_to(src).as_posix(), path.read_bytes())
        os.utime(path, (EPOCH, EPOCH))
    config = sorted(line for line in (src / '.config').read_text().splitlines()
                    if line.removeprefix('# ').startswith(HOST_CONFIG))
    # External bootstrap installations cannot be fully represented by this cache.
    if any(line.startswith('CONFIG_GOLANG_EXTERNAL_BOOTSTRAP_ROOT=')
           and line != 'CONFIG_GOLANG_EXTERNAL_BOOTSTRAP_ROOT=""' for line in config):
        raise ValueError('External Go bootstrap configured; skip shared host cache')
    add('host-config', '\n'.join(config).encode())
    add('workspace', str(src.resolve()).encode())
    add('runner', (os.environ.get('ImageOS', '') + ':' +
                   os.environ.get('ImageVersion', '')).encode())
    add('native-packages', subprocess.check_output(
        ['dpkg-query', '-W', '-f=${binary:Package}=${Version}\n']))
    add('cache-format', Path(__file__).read_bytes())
    return digest.hexdigest()


def default_version(src):
    text = (src / FEED / 'golang-values.mk').read_text()
    match = re.search(r'^GO_DEFAULT_VERSION\s*:?=\s*(\d+\.\d+)\s*$', text, re.M)
    if not match:
        raise ValueError('Cannot determine default Go SDK version')
    return match[1]


def validate(src):
    version = default_version(src)
    host = src / 'staging_dir/hostpkg'
    sdk = host / f'lib/go-{version}'
    binary = sdk / 'bin/go'
    for path in (binary, sdk / 'bin/gofmt', sdk / 'src/runtime/runtime.go',
                 host / 'bin/go-strip-helper', host / f'stamp/.golang{version}_installed',
                 host / 'stamp/.golang_installed'):
        if not path.is_file():
            raise ValueError(f'Missing completed Go SDK file: {path}')
    if not list((sdk / 'pkg/tool').glob('*/compile')) or not list((sdk / 'pkg/tool').glob('*/link')):
        raise ValueError('Incomplete Go compiler tool directory')
    env = dict(os.environ, GOTOOLCHAIN='local', GOROOT=str(sdk.resolve()), GOENV='off')
    actual = subprocess.check_output([str(binary), 'version'], env=env, timeout=20).decode()
    if not re.search(rf'\bgo{re.escape(version)}(?:\.|\s)', actual):
        raise ValueError(f'Unexpected staged Go version: {actual.strip()}')
    # Preserve the dummy/default package and all built bootstrap/version stages.
    dirs = [p for p in (src / 'build_dir/hostpkg').glob('*')
            if p.is_dir() and re.fullmatch(r'(?:go|golang)-\d[\w.+-]*', p.name)]
    if not dirs or any(not (p / '.built').is_file() or not (p / '.configured').is_file()
                       or not list(p.glob('.prepared*')) for p in dirs):
        raise ValueError('Missing native Go build completion stamps')
    return dirs


def copy_path(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        destination.unlink(missing_ok=True)
        destination.symlink_to(os.readlink(source))
    elif source.is_dir():
        shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)
    else:
        shutil.copy2(source, destination)


def record(src, fingerprint):
    cache = src / CACHE
    shutil.rmtree(cache, ignore_errors=True)
    try:
        dirs = validate(src)
        host = src / 'staging_dir/hostpkg'
        paths = list((host / 'lib').glob('go-*'))
        paths += [p for p in (host / 'bin').glob('go*')
                  if p.name == 'go-strip-helper' or re.fullmatch(r'(?:go|gofmt)(?:\d[\d.]*)?', p.name)]
        paths += list((host / 'stamp').glob('.golang*_installed'))
        for directory in dirs:
            paths += [p for p in directory.iterdir() if p.is_file() and
                      (p.name in ('.built', '.configured') or
                       (p.name.startswith('.prepared') and '_check' not in p.name))]
        names = [p.relative_to(src).as_posix() for p in paths]
        for path, name in zip(paths, names):
            copy_path(path, cache / 'files' / name)
        (cache / 'metadata.json').write_text(json.dumps({'key': fingerprint, 'paths': names}))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        shutil.rmtree(cache, ignore_errors=True)
        print(f'::warning::Skipping optional Go host cache: {error}')
        return False
    print(f'Prepared shared Go SDK cache ({len(paths)} entries; no bootstrap object trees)')
    return True


def restore(src, fingerprint):
    cache = src / CACHE
    installed = []
    try:
        data = json.loads((cache / 'metadata.json').read_text())
        if data['key'] != fingerprint:
            raise ValueError('Go host cache key mismatch')
        for name in data['paths']:
            path = Path(name)
            allowed = (
                r'staging_dir/hostpkg/(?:lib/go-[\w.+-]+|'
                r'bin/(?:go-strip-helper|(?:go|gofmt)(?:[0-9][0-9.]*)?)|'
                r'stamp/\.golang[\w.+-]*_installed)|'
                r'build_dir/hostpkg/(?:go|golang)-[0-9][\w.+-]*/'
                r'(?:\.built|\.configured|\.prepared[^/]*)'
            )
            if path.is_absolute() or '..' in path.parts or not re.fullmatch(allowed, name):
                raise ValueError('Invalid Go cache path')
            source = cache / 'files' / path
            if not source.exists() and not source.is_symlink():
                raise ValueError(f'Missing Go cache entry: {name}')
            # The current checkout has no native Go SDKs; never overwrite other
            # host package trees such as Cargo, Python or Rust.
            installed.append(src / path)
            copy_path(source, src / path)
        validate(src)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        for path in reversed(installed):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        print(f'::warning::Discarding invalid Go host cache, rebuilding normally: {error}')
        return False
    print(f'Restored native Go {default_version(src)} SDK and host completion stamps')
    return True


def output(name, value):
    filename = os.environ.get('GITHUB_OUTPUT')
    if filename:
        with open(filename, 'a') as stream:
            stream.write(f'{name}={value}\n')


if __name__ == '__main__':
    action, directory, *args = sys.argv[1:]
    src = Path(directory).resolve()
    if action == 'key':
        output('key', key(src))
    elif action == 'record':
        output('ready', str(record(src, args[0])).lower())
    elif action == 'restore':
        restore(src, args[0])
    else:
        raise ValueError(f'Unknown action: {action}')
