#!/usr/bin/env bash
set -euo pipefail

# Hosted runners may route Ubuntu downloads through a slow Azure mirror.
# Support both legacy .list files and Ubuntu 24.04 deb822 .sources files.
sudo python3 - <<'PYTHON'
from pathlib import Path
import re

paths = [Path('/etc/apt/sources.list')]
paths += list(Path('/etc/apt/sources.list.d').glob('*.list'))
paths += list(Path('/etc/apt/sources.list.d').glob('*.sources'))
for path in paths:
    if not path.is_file():
        continue
    original = path.read_text()
    updated = re.sub(
        r'(?:mirror\+file:/[^\s]+|https?://azure\.archive\.ubuntu\.com/ubuntu/?)',
        'https://archive.ubuntu.com/ubuntu',
        original,
    )
    if updated != original:
        path.write_text(updated)
        print(f'Using Ubuntu archive in {path}')
PYTHON

APT_OPTS=(-o Acquire::Retries=3 -o Acquire::http::Timeout=30
          -o Acquire::https::Timeout=30 -o Acquire::Languages=none
          -o APT::Update::Error-Mode=any)
PACKAGES=(
  ack antlr3 asciidoc autoconf automake autopoint binutils bison build-essential
  bzip2 ccache clang cmake cpio curl device-tree-compiler file flex gawk gettext
  gcc-multilib g++-multilib git gperf haveged help2man intltool
  lib32gcc-s1 libc6-dev-i386 libelf-dev libglib2.0-dev libgmp3-dev libltdl-dev
  libmpc-dev libmpfr-dev libncurses-dev libpython3-dev libreadline-dev
  libssl-dev libtool libyaml-dev lld llvm ninja-build p7zip p7zip-full patch
  pkgconf python3 python3-pip python3-ply python3-docutils python3-pyelftools
  qemu-utils re2c rsync scons squashfs-tools subversion swig texinfo time
  uglifyjs upx-ucl unzip wget xmlto xsltproc xxd zlib1g-dev zstd
)

# A per-request timeout cannot detect a mirror that keeps transferring slowly.
# Bound each complete command; never install using stale indexes after failure.
for attempt in 1 2; do
  if sudo timeout --kill-after=30s 5m apt-get "${APT_OPTS[@]}" update &&
     sudo timeout --kill-after=30s 10m apt-get "${APT_OPTS[@]}" install -y --no-install-recommends "${PACKAGES[@]}"; then
    exit 0
  fi
  echo "::warning::Dependency installation attempt ${attempt}/2 failed or timed out"
  if [ "$attempt" -lt 2 ]; then
    sleep 10
  fi
done

echo '::error::Unable to install build dependencies after two bounded attempts'
exit 1
