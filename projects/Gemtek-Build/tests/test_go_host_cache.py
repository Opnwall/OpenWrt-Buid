import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import go_host_cache as cache


class GoHostCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.src = Path(self.temp.name)
        subprocess.run(['git', 'init', '-q', str(self.src)], check=True)
        self.feed = self.src / cache.FEED
        (self.feed / 'golang1.27').mkdir(parents=True)
        (self.feed / 'golang-values.mk').write_text('GO_DEFAULT_VERSION:=1.27\n')
        (self.feed / 'golang1.27/Makefile').write_text('PKG_VERSION:=1.27.5\n')
        (self.src / 'rules.mk').write_text('rules-v1')
        (self.src / '.config').write_text('CONFIG_GOLANG_BUILD_BOOTSTRAP=y\nCONFIG_AUTOREBUILD=y\n')
        subprocess.run(['git', '-C', str(self.src), 'add', 'rules.mk'], check=True)
        original = subprocess.check_output
        self.mock_host = patch.object(cache.subprocess, 'check_output', side_effect=lambda cmd, **kw:
            b'gcc=13\n' if cmd[0] == 'dpkg-query' else original(cmd, **kw))
        self.mock_host.start()
        self.addCleanup(self.mock_host.stop)

    def install(self):
        sdk = self.src / 'staging_dir/hostpkg/lib/go-1.27'
        for name in ('bin/go', 'bin/gofmt', 'src/runtime/runtime.go',
                     'pkg/tool/linux_amd64/compile', 'pkg/tool/linux_amd64/link'):
            path = sdk / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('#!/bin/sh\necho go version go1.27.5 linux/amd64\n')
            path.chmod(0o755)
        host = self.src / 'staging_dir/hostpkg'
        for name in ('bin/go-strip-helper', 'stamp/.golang_installed',
                     'stamp/.golang1.27_installed'):
            path = host / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (host / 'bin/go1.27').symlink_to('../lib/go-1.27/bin/go')
        for version in ('go-1.27.5', 'go-1.24.13', 'golang-1.27'):
            build = self.src / 'build_dir/hostpkg' / version
            build.mkdir(parents=True)
            for name in ('.prepared-fingerprint', '.configured', '.built', 'huge-object.o'):
                (build / name).touch()

    def test_key_tracks_go_inputs_and_normalizes_mtimes(self):
        first = cache.key(self.src)
        source = self.feed / 'golang1.27/Makefile'
        source.touch()
        self.assertEqual(first, cache.key(self.src))
        self.assertEqual(cache.EPOCH, source.stat().st_mtime)
        with (self.src / '.config').open('a') as stream:
            stream.write('CONFIG_PACKAGE_luci-app-ssr-plus=y\nCONFIG_TARGET_PROFILE="another-device"\n')
        self.assertEqual(first, cache.key(self.src))
        source.write_text('PKG_VERSION:=1.27.6\n')
        self.assertNotEqual(first, cache.key(self.src))

    def test_round_trip_keeps_sdk_links_and_stamps_without_objects(self):
        fingerprint = cache.key(self.src)
        self.install()
        self.assertTrue(cache.record(self.src, fingerprint))
        snapshot = self.src / cache.CACHE
        self.assertFalse(list(snapshot.rglob('huge-object.o')))
        shutil.rmtree(self.src / 'staging_dir')
        shutil.rmtree(self.src / 'build_dir')
        self.assertTrue(cache.restore(self.src, fingerprint))
        self.assertTrue((self.src / 'staging_dir/hostpkg/bin/go1.27').is_file())
        self.assertTrue((self.src / 'build_dir/hostpkg/go-1.27.5/.built').is_file())
        self.assertFalse((self.src / 'build_dir/hostpkg/go-1.27.5/huge-object.o').exists())

    def test_bad_key_missing_sdk_and_path_escape_are_rejected(self):
        fingerprint = cache.key(self.src)
        self.install()
        self.assertTrue(cache.record(self.src, fingerprint))
        shutil.rmtree(self.src / 'staging_dir')
        shutil.rmtree(self.src / 'build_dir')
        self.assertFalse(cache.restore(self.src, 'different-key'))
        meta = self.src / cache.CACHE / 'metadata.json'
        data = json.loads(meta.read_text())
        data['paths'].insert(0, '../escape')
        meta.write_text(json.dumps(data))
        self.assertFalse(cache.restore(self.src, fingerprint))
        self.assertFalse((self.src.parent / 'escape').exists())
        self.assertFalse(cache.record(self.src, fingerprint))

    def test_host_settings_and_runner_changes_invalidate(self):
        first = cache.key(self.src)
        with patch.dict(os.environ, {'ImageVersion': 'new-runner'}):
            self.assertNotEqual(first, cache.key(self.src))
        with (self.src / '.config').open('a') as stream:
            stream.write('CONFIG_HOST_EXTRA_CFLAGS="-O3"\n')
        self.assertNotEqual(first, cache.key(self.src))


if __name__ == '__main__':
    unittest.main()
