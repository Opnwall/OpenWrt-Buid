#!/usr/bin/env python3
"""Cache installed OpenWrt host tools/toolchain with exact compatibility keys."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

# These build inputs cover tools, compiler, libc, kernel headers and build rules.
INPUTS = ('Makefile', 'rules.mk', 'tools', 'toolchain', 'include', 'config',
          'scripts', 'target/linux')
VOLATILE_CONFIG = ('CONFIG_VERSION_NUMBER=', 'CONFIG_VERSION_CODE=')
MARKER = 'staging_dir/host/stamp/.gemtek-cache-key'


def fingerprint(src: Path) -> str:
    digest = hashlib.sha256()

    def add(name: str, data: bytes) -> None:
        digest.update(name.encode() + b'\0' + len(data).to_bytes(8, 'big') + data)

    paths = subprocess.check_output(
        ['git', '-C', str(src), 'ls-files', '-z', '--', *INPUTS]
    ).decode().split('\0')
    for name in sorted(filter(None, paths)):
        path = src / name
        data = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
        add(name, data)
    config = '\n'.join(sorted(line for line in (src / '.config').read_text().splitlines()
                              if not line.startswith(VOLATILE_CONFIG)))
    add('.config', config.encode())
    add('cache-script', Path(__file__).read_bytes())
    # Native binaries embed absolute paths and link against runner libraries.
    add('workspace', str(src.resolve()).encode())
    add('runner-image', (os.environ.get('ImageOS', '') + ':' +
                         os.environ.get('ImageVersion', '')).encode())
    add('host-packages', subprocess.check_output(
        ['dpkg-query', '-W', '-f=${binary:Package}=${Version}\n']))
    return digest.hexdigest()


def installed_stamps(src: Path) -> list[Path]:
    tools = list((src / 'staging_dir/host/stamp').glob('.tools_compile*'))
    candidates = list((src / 'staging_dir').glob('toolchain-*'))
    # Ignore empty/stale toolchain directories and deduplicate symlink aliases.
    chains = {path.resolve(): path for path in candidates
              if path.is_dir() and (path / 'stamp/.gcc_final_installed').is_file()
              and list((path / 'stamp').glob('.toolchain_compile*'))
              and list((path / 'bin').glob('*-gcc'))}
    if not tools:
        raise ValueError('Missing aggregate tools completion stamp')
    if len(chains) != 1:
        raise ValueError(f'Expected one completed toolchain, found {len(chains)} '
                         f'(candidates: {[path.name for path in candidates]})')
    chain = next(iter(chains.values()))
    stamps = list((chain / 'stamp').glob('.toolchain_compile*'))
    return tools + stamps


def refresh(src: Path, key: str) -> None:
    try:
        if (src / MARKER).read_text().strip() != key:
            raise ValueError('Toolchain cache fingerprint mismatch')
        stamps = installed_stamps(src)
    except (OSError, ValueError) as error:
        print(f'::warning::{error}; discarding tools cache and rebuilding')
        shutil.rmtree(src / 'staging_dir/host', ignore_errors=True)
        for path in (src / 'staging_dir').glob('toolchain-*'):
            shutil.rmtree(path)
        return
    # A new checkout has new mtimes even when its content is identical. After
    # exact-key validation, renew only the aggregate completion stamps so
    # OpenWrt's timestamp.pl does not rebuild these unchanged installed tools.
    # Never touch target/kernel/package stamps: firmware is rebuilt normally.
    for stamp in stamps:
        stamp.touch()
    print(f'Reused installed tools/toolchain ({len(stamps)} completion stamps)')


def record(src: Path, key: str) -> bool:
    try:
        installed_stamps(src)
        (src / MARKER).write_text(key + '\n')
    except (OSError, ValueError) as error:
        (src / MARKER).unlink(missing_ok=True)
        print(f'::warning::Skipping optional toolchain cache: {error}')
        return False
    return True


def main() -> None:
    action, directory, *args = sys.argv[1:]
    src = Path(directory)
    if action == 'key':
        print('key=' + fingerprint(src))
    elif action == 'refresh':
        refresh(src, args[0])
    elif action == 'record':
        ready = record(src, args[0])
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
                output.write(f'ready={str(ready).lower()}\n')
    else:
        raise ValueError(f'Unknown action: {action}')


if __name__ == '__main__':
    main()
