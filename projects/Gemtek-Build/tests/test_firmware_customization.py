import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import menu
import verify
import install_easytier
import ensure_ssr_feed
import cleanup_runs
import customize


class FirmwareCustomizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.src = Path(self.temp.name)

    def test_both_device_menu_orders_and_onu_cleanup(self):
        for device in ('xr1710g', 'xg2010g'):
            with self.subTest(device=device):
                src = self.src / device
                package = src / 'feeds/custom/luci-app-test'
                menu_dir = package / 'root/usr/share/luci/menu.d'
                views = package / 'htdocs/luci-static/resources/view/onu'
                menu_dir.mkdir(parents=True)
                views.mkdir(parents=True)
                (package / 'Makefile').touch()
                entries = {
                    'admin/network/firewall': {'title': '防火墙', 'order': 99},
                    'admin/network/diagnostics': {'title': '网络诊断', 'order': 1},
                    'admin/network/arpbind': {'title': 'IP/MAC 绑定', 'order': 90},
                    'admin/services/shadowsocksr': {'title': 'SSR Plus+', 'order': 10},
                }
                if device == 'xg2010g':
                    entries['admin/onu'] = {'title': 'ONU', 'action': {'type': 'firstchild'}}
                    for page in ('status', 'identity', 'internet', 'iptv', 'voice', 'diagnostics'):
                        entries['admin/onu/' + page] = {
                            'title': page, 'action': {'type': 'view', 'path': 'onu/' + page}}
                        (views / (page + '.js')).write_text('view fixture')
                    entries['admin/onu/hardware'] = {
                        'action': {'type': 'alias', 'path': 'admin/onu/identity'}}
                menu_file = menu_dir / 'menus.json'
                menu_file.write_text(json.dumps(entries))
                first = menu.apply(src)
                result = json.loads(menu_file.read_text())
                paths = [row['path'] for row in first['second_level'] if row['path'].startswith('admin/network/')]
                self.assertEqual(paths, ['admin/network/firewall', 'admin/network/diagnostics', 'admin/network/arpbind'])
                if device == 'xg2010g':
                    visible = {p for p, spec in result.items() if p.startswith('admin/onu/') and spec.get('title')}
                    self.assertEqual(visible, {'admin/onu/status', 'admin/onu/identity'})
                    self.assertIn('admin/onu/hardware', result)
                    for page in ('internet', 'iptv', 'voice', 'diagnostics'):
                        self.assertFalse((views / (page + '.js')).exists())
                    self.assertTrue((views / 'identity.js').is_file())
                before = menu_file.read_bytes()
                menu.apply(src)
                self.assertEqual(before, menu_file.read_bytes())

    def test_ssr_plus_requires_all_aarch64_client_binaries(self):
        installed = {'luci-app-ssr-plus', 'luci-i18n-ssr-plus-zh-cn', 'xray-core',
                     'shadowsocksr-libev-ssr-local', 'shadowsocksr-libev-ssr-redir'}
        header = bytearray(20)
        header[:6] = b'\x7fELF\x02\x01'
        header[18:20] = b'\xb7\x00'
        for name in ('ssr-local', 'ssr-redir', 'xray'):
            binary = self.src / 'usr/bin' / name
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.write_bytes(header)
            binary.chmod(0o755)
        for name in ('etc/init.d/shadowsocksr', 'etc/config/shadowsocksr',
                     'usr/lib/lua/luci/controller/shadowsocksr.lua'):
            path = self.src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        verify.verify_ssr_plus(self.src, installed)
        with self.assertRaises(AssertionError):
            verify.verify_ssr_plus(self.src, installed - {'shadowsocksr-libev-ssr-local'})
        with self.assertRaises(AssertionError):
            verify.verify_ssr_plus(self.src, installed | {'luci-app-homeproxy'})
        for name in ('ssr-local', 'ssr-redir', 'xray'):
            binary = self.src / 'usr/bin' / name
            binary.chmod(0o644)
            with self.assertRaises(AssertionError):
                verify.verify_ssr_plus(self.src, installed)
            binary.chmod(0o755)
            wrong = bytearray(header)
            wrong[18:20] = b'\x3e\x00'
            binary.write_bytes(wrong)
            with self.assertRaises(AssertionError):
                verify.verify_ssr_plus(self.src, installed)
            binary.write_bytes(header)

    def test_rootfs_menu_check_rejects_leftover_onu_page(self):
        entries = {
            'admin/network/firewall': {'title': 'Firewall', 'order': 10},
            'admin/network/diagnostics': {'title': 'Diagnostics', 'order': 20},
            'admin/onu/status': {'title': 'Status'},
            'admin/onu/identity': {'title': 'Identity'},
        }
        verify.verify_device_menus(self.src, entries, True)
        entries['admin/onu/internet'] = {'title': 'Internet'}
        with self.assertRaises(AssertionError):
            verify.verify_device_menus(self.src, entries, True)
        del entries['admin/onu/internet']
        entries['admin/network/firewall']['order'] = 30
        with self.assertRaises(AssertionError):
            verify.verify_device_menus(self.src, entries, True)

    def test_local_easytier_core_and_luci_override_all_feeds(self):
        provider = self.src / 'feeds/provider'
        provider.mkdir(parents=True)
        local = self.src / 'package/custom/luci-app-easytier/easytier/files'
        local.mkdir(parents=True)
        (local / 'easytier-core').write_bytes(b'local-2.7.2')
        for feed, package in (('packages', 'easytier'), ('easytier', 'easytier'), ('easytier', 'luci-app-easytier')):
            link = self.src / 'package/feeds' / feed / package
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(provider)
        untouched = self.src / 'package/feeds/packages/other'
        untouched.symlink_to(provider)
        install_easytier.remove_conflicting_feed_links(self.src)
        self.assertFalse((self.src / 'package/feeds/packages/easytier').is_symlink())
        self.assertFalse((self.src / 'package/feeds/easytier/luci-app-easytier').is_symlink())
        self.assertTrue(untouched.is_symlink())
        self.assertEqual(b'local-2.7.2', (local / 'easytier-core').read_bytes())

    def test_device_seeds_replace_homeproxy_and_remove_voice_dependencies(self):
        import re
        repo = SCRIPTS.parent
        for device in ('xg2010g', 'xr1710g'):
            config = (repo / f'configs/{device}.config').read_text()
            for package in ('luci-app-ssr-plus', 'shadowsocksr-libev-ssr-local',
                            'shadowsocksr-libev-ssr-redir', 'xray-core'):
                self.assertIn(f'CONFIG_PACKAGE_{package}=y', config)
            for package in ('luci-app-homeproxy', 'sing-box', 'airoha-voice-ctl'):
                self.assertNotIn(f'CONFIG_PACKAGE_{package}=y', config)
            self.assertIsNone(re.search(r'^CONFIG_PACKAGE_asterisk(?:-[\w-]+)?=[ym]$', config, re.M))

    def test_ssr_feed_is_separate_and_idempotent_without_final_newline(self):
        path = self.src / 'feeds.conf.default'
        upstream = 'src-git ac_agent https://github.com/example/agent.git'
        path.write_text(upstream)
        ensure_ssr_feed.ensure(self.src)
        expected = upstream + '\n' + ensure_ssr_feed.ENTRY + '\n'
        self.assertEqual(expected, path.read_text())
        ensure_ssr_feed.ensure(self.src)
        self.assertEqual(expected, path.read_text())

    def test_ssr_feed_updates_active_override_and_fallback(self):
        for filename in ('feeds.conf', 'feeds.conf.default'):
            (self.src / filename).write_text('src-git packages https://example.test/packages.git')
        ensure_ssr_feed.ensure(self.src)
        for filename in ('feeds.conf', 'feeds.conf.default'):
            self.assertIn('\n' + ensure_ssr_feed.ENTRY + '\n', (self.src / filename).read_text())

    def test_cleanup_never_deletes_active_or_current_runs(self):
        runs = [{'id': i, 'status': status} for i, status in enumerate(
            ('completed', 'completed', 'completed', 'in_progress', 'queued', 'completed', 'completed'))]
        self.assertEqual([5], [r['id'] for r in cleanup_runs.old_completed_runs(runs, 3, '6')])

    def test_xray_uses_the_upx_host_package_install_prefix(self):
        path = self.src / 'feeds/helloworld/xray-core/Makefile'
        path.parent.mkdir(parents=True)
        path.write_text('$(STAGING_DIR_HOST)/bin/upx --lzma --best $(PKG_BUILD_DIR)/xray\n')
        customize.patch_xray_upx_host_path(self.src)
        expected = '$(STAGING_DIR_HOSTPKG)/bin/upx --lzma --best $(PKG_BUILD_DIR)/xray\n'
        self.assertEqual(expected, path.read_text())
        customize.patch_xray_upx_host_path(self.src)
        self.assertEqual(expected, path.read_text())


if __name__ == '__main__':
    unittest.main()
