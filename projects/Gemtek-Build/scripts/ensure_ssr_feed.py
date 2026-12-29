#!/usr/bin/env python3
"""Add the SSR feed without joining an unterminated upstream final line."""
from pathlib import Path
import sys

ENTRY = 'src-git helloworld https://github.com/fw876/helloworld.git'


def ensure(src):
    src = Path(src)
    # scripts/feeds prioritizes feeds.conf over feeds.conf.default. Upstream
    # ships both, so updating only the fallback silently has no effect.
    for path in (src / 'feeds.conf', src / 'feeds.conf.default'):
        if not path.is_file():
            continue
        lines = path.read_text().splitlines()
        if not any(line.split()[:2] == ['src-git', 'helloworld'] for line in lines):
            lines.append(ENTRY)
        path.write_text('\n'.join(lines) + '\n')
        print(f'Configured SSR feed in {path.name}')



if __name__ == '__main__':
    ensure(sys.argv[1])
