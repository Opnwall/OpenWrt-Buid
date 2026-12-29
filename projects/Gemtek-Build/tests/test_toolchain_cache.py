import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'scripts/toolchain_cache.py'
spec = importlib.util.spec_from_file_location('toolchain_cache', MODULE)
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


class ToolchainCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.src = Path(self.temp.name)
        subprocess.run(['git', 'init', '-q', str(self.src)], check=True)
        for name in ('tools/cmake/Makefile', 'toolchain/gcc/Makefile',
                     'include/kernel-version.mk', 'target/linux/airoha/Makefile',
                     'scripts/rust-cc-wrapper.sh', 'package/example/Makefile'):
            path = self.src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('version=1\n')
        subprocess.run(['git', '-C', str(self.src), 'add', '.'], check=True)
        (self.src / '.config').write_text('CONFIG_TARGET_airoha=y\nCONFIG_VERSION_NUMBER="today"\n')
        self.mock_host = patch.object(cache.subprocess, 'check_output', side_effect=self.output)
        self.mock_host.start()
        self.addCleanup(self.mock_host.stop)

    original_output = staticmethod(subprocess.check_output)

    def output(self, command, **kwargs):
        if command[0] == 'dpkg-query':
            return b'gcc=13\nlibc6=2.39\n'
        return self.original_output(command, **kwargs)

    def install(self, key):
        files = ('staging_dir/host/stamp/.tools_compile_yyy',
                 'staging_dir/toolchain-aarch64/stamp/.toolchain_compile',
                 'staging_dir/toolchain-aarch64/stamp/.gcc_final_installed',
                 'staging_dir/toolchain-aarch64/bin/aarch64-openwrt-linux-musl-gcc',
                 'build_dir/target-aarch64/linux/.built')
        for name in files:
            path = self.src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            os.utime(path, (100, 100))
        (self.src / cache.MARKER).write_text(key + '\n')

    def test_build_inputs_and_host_image_invalidate(self):
        original = cache.fingerprint(self.src)
        for name in ('tools/cmake/Makefile', 'toolchain/gcc/Makefile',
                     'include/kernel-version.mk', 'target/linux/airoha/Makefile',
                     'scripts/rust-cc-wrapper.sh'):
            path = self.src / name
            path.write_text('version=2\n')
            self.assertNotEqual(original, cache.fingerprint(self.src), name)
            path.write_text('version=1\n')
        with patch.dict(os.environ, {'ImageVersion': 'new-image'}):
            self.assertNotEqual(original, cache.fingerprint(self.src))
        (self.src / '.config').write_text('CONFIG_TARGET_other=y\n')
        self.assertNotEqual(original, cache.fingerprint(self.src))

    def test_date_changes_do_not_invalidate(self):
        original = cache.fingerprint(self.src)
        (self.src / '.config').write_text('CONFIG_TARGET_airoha=y\nCONFIG_VERSION_NUMBER="tomorrow"\n')
        self.assertEqual(original, cache.fingerprint(self.src))
        # Target packages are intentionally rebuilt rather than cached.
        (self.src / 'package/example/Makefile').write_text('version=2\n')
        self.assertEqual(original, cache.fingerprint(self.src))
        (self.src / 'scripts/untracked-binary').write_text('generated')
        self.assertEqual(original, cache.fingerprint(self.src))

    def test_exact_hit_renews_only_aggregate_stamps(self):
        self.install('matched')
        cache.refresh(self.src, 'matched')
        for stamp in cache.installed_stamps(self.src):
            self.assertGreater(stamp.stat().st_mtime, 100)
        self.assertEqual(100, (self.src / 'build_dir/target-aarch64/linux/.built').stat().st_mtime)
        self.assertEqual(100, (self.src / 'staging_dir/toolchain-aarch64/stamp/.gcc_final_installed').stat().st_mtime)

    def test_mismatch_and_partial_cache_rebuild(self):
        self.install('old')
        cache.refresh(self.src, 'new')
        self.assertFalse((self.src / 'staging_dir/host').exists())
        self.assertFalse((self.src / 'staging_dir/toolchain-aarch64').exists())
        self.install('new')
        (self.src / 'staging_dir/toolchain-aarch64/stamp/.gcc_final_installed').unlink()
        cache.refresh(self.src, 'new')
        self.assertFalse((self.src / 'staging_dir/host').exists())

    def test_record_skips_partial_cache_without_failing_firmware(self):
        self.assertFalse(cache.record(self.src, 'key'))
        self.install('old')
        self.assertTrue(cache.record(self.src, 'new'))
        self.assertEqual('new', (self.src / cache.MARKER).read_text().strip())
        (self.src / 'staging_dir/toolchain-aarch64/stamp/.gcc_final_installed').unlink()
        self.assertFalse(cache.record(self.src, 'partial'))
        self.assertFalse((self.src / cache.MARKER).exists())

    def test_stale_directory_and_alias_do_not_hide_valid_toolchain(self):
        self.install('key')
        (self.src / 'staging_dir/toolchain-stale').mkdir()
        (self.src / 'staging_dir/toolchain-alias').symlink_to('toolchain-aarch64')
        self.assertEqual(2, len(cache.installed_stamps(self.src)))


if __name__ == '__main__':
    unittest.main()
