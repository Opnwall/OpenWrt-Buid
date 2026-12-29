-- Re-declare Lua-defined menu entries with character-count ascending order.
-- Filename sorts after all package controllers so these orders take effect.
module("luci.controller.zzz_be6500_menu_order", package.seeall)

function index()
	local CMD = { "parted", "blkid", "smartctl" }
	local available = true
	for _, cmd in ipairs(CMD) do
		if not luci.sys.exec("/usr/bin/which " .. cmd):match(cmd) then
			available = false
			break
		end
	end
	if available then
		entry({"admin", "system", "diskman"}, alias("admin", "system", "diskman", "disks"), _("Disk Man"), 48)
	end

	local ft = entry({"admin", "system", "filetransfer"}, form("filetransfer"), _("FileTransfer"), 49)
	ft.dependent = true
	ft.acl_depends = { "luci-app-filetransfer" }

	local v6 = entry({"admin", "network", "ipv6set"}, cbi("ipv6set"), _("IPv6 Settings"), 68)
	v6.dependent = true
end
