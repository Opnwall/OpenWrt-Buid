#!/usr/bin/env python3
"""PonWrt AN7581 LuCI 菜单排序（按中文标题字数升序 + 指定相对位置覆盖）。

排序逻辑参考 Opnwall/Gemtek-Build 的 scripts/menu.py：
对 状态/系统/服务/网络 四大菜单下的二级菜单（含 JSON menu.d 与 Lua controller），
按 zh_cn 标题中的汉字数量升序重排；同字数时保留原 order。
另施加三处相对位置覆盖：
  - 系统下「LED 配置」放在「备份与更新」上面
  - 网络下「网络诊断」放在「防火墙」后面
  - 网络下「无线」放在「路由」上面
「服务」下菜单不做固定顺序覆盖，严格按字数升序排列。
裁剪系统下「插件」入口（admin/system/plugins，来自 luci-mod-system）。

Usage:
    python3 scripts/menu.py <openwrt-src>
    python3 scripts/menu.py --check <openwrt-src>   # 仅报告，不写入
"""

import json
import os
import pathlib
import re
import sys

# 去除系统菜单下的「插件」（luci-mod-system 内置菜单，无法靠关闭可选包移除）
REMOVE_PATHS = ('admin/system/plugins',)

# 本工程不按包名裁剪菜单
REMOVE_PKGS = frozenset()

TOP_GROUPS = ('status', 'system', 'services', 'network')


def should_remove_key(key, spec):
    if is_removed(key):
        return True
    depends = spec.get('depends') if isinstance(spec, dict) else None
    if isinstance(depends, dict):
        pkgs = depends.get('pkg')
        if isinstance(pkgs, str):
            pkgs = [pkgs]
        if isinstance(pkgs, (list, tuple)) and any(p in REMOVE_PKGS for p in pkgs):
            return True
    return False

HAN_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
PO_LANGS = ('zh_Hans', 'zh-cn')
SCAN_DIRS = ('feeds', 'package', 'files', 'target')


def han_count(text):
    return len(HAN_RE.findall(text or ''))


def iter_project_files(src):
    """Yield unique source files relevant to LuCI menus, views and translations."""
    seen = set()
    for top in SCAN_DIRS:
        root = src / top
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in ('.git', '.svn')]
            for name in filenames:
                p = pathlib.Path(dirpath) / name
                rel = p.relative_to(src).as_posix()
                if not (
                    ('/usr/share/luci/menu.d/' in rel and rel.endswith('.json'))
                    or ('/controller/' in rel and rel.endswith('.lua'))
                    or ('/resources/view/' in rel and rel.endswith('.js'))
                    or ('/po/zh_Hans/' in rel and rel.endswith('.po'))
                    or ('/po/zh-cn/' in rel and rel.endswith('.po'))
                ):
                    continue
                key = os.path.realpath(p)
                if key not in seen:
                    seen.add(key)
                    yield p


def unquote_po(value):
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        value = value[1:-1]
    return (value.replace('\\n', '\n').replace('\\t', '\t')
                 .replace('\\"', '"').replace('\\\\', '\\'))


def parse_po(path):
    """Minimal gettext .po parser: returns {msgid: msgstr}."""
    catalog = {}
    msgid = msgstr = None
    mode = None

    def flush():
        nonlocal msgid, msgstr, mode
        if msgid is not None and msgstr:
            catalog[msgid] = msgstr
        msgid = msgstr = mode = None

    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            flush()
            continue
        if line.startswith('msgctxt '):
            # Skip contextualized entries so they cannot shadow plain msgids.
            flush()
            mode = 'skip'
        elif line.startswith('msgid_plural '):
            flush()
            mode = 'skip'
        elif line.startswith('msgid '):
            flush()
            msgid = unquote_po(line[len('msgid '):])
            mode = 'id'
        elif line.startswith('msgstr['):
            flush()
            mode = 'skip'
        elif line.startswith('msgstr '):
            if mode == 'id' or msgid is not None:
                msgstr = unquote_po(line[len('msgstr '):])
                mode = 'str'
            else:
                mode = 'skip'
        elif line.startswith('"') and mode in ('id', 'str'):
            if mode == 'id':
                msgid += unquote_po(line)
            else:
                msgstr += unquote_po(line)
        else:
            flush()
    flush()
    return catalog


def package_po_dir(path):
    """Find the nearest po/zh_Hans or po/zh-cn directory for a package file."""
    cur = path.parent
    while cur != cur.parent:
        for lang in PO_LANGS:
            cand = cur / 'po' / lang
            if cand.is_dir():
                return cand
        cur = cur.parent
    return None


def package_root(path):
    """Find the package root (directory containing Makefile or htdocs)."""
    cur = path.parent
    while cur != cur.parent:
        if (cur / 'Makefile').is_file() or (cur / 'htdocs').is_dir():
            return cur
        cur = cur.parent
    return None


def is_removed(path):
    return any(path == r or path.startswith(r + '/') for r in REMOVE_PATHS)


def as_order(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 1000


def second_level(path):
    parts = path.split('/')
    return (len(parts) == 3 and parts[0] == 'admin'
            and parts[1] in TOP_GROUPS and '*' not in path)


def split_lua_args(text):
    """Split a Lua call's argument text on top-level commas."""
    args = []
    depth_p = depth_b = 0
    quote = None
    esc = False
    start = 0
    for i, ch in enumerate(text):
        if quote:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == '(':
            depth_p += 1
        elif ch == ')':
            depth_p -= 1
        elif ch == '{':
            depth_b += 1
        elif ch == '}':
            depth_b -= 1
        elif ch == ',' and depth_p == 0 and depth_b == 0:
            args.append((start, i, text[start:i].strip()))
            start = i + 1
    args.append((start, len(text), text[start:].strip()))
    return args


def find_lua_entries(text):
    """Yield (full_start, full_end, [arg spans]) for entry(...) calls."""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        # Skip line comments, block comments and string literals.
        if text.startswith('--[[', i):
            end = text.find(']]', i + 4)
            i = n if end < 0 else end + 2
            continue
        if text.startswith('--', i):
            end = text.find('\n', i)
            i = n if end < 0 else end + 1
            continue
        if ch in ('"', "'"):
            q = ch
            i += 1
            while i < n:
                if text[i] == '\\':
                    i += 2
                    continue
                if text[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if text.startswith('entry', i) and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == '_')):
            j = i + 5
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] == '(':
                depth = 0
                quote = None
                esc = False
                k = j
                while k < n:
                    c = text[k]
                    if quote:
                        if esc:
                            esc = False
                        elif c == '\\':
                            esc = True
                        elif c == quote:
                            quote = None
                    elif c in ('"', "'"):
                        quote = c
                    elif c == '(':
                        depth += 1
                    elif c == ')':
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                if depth == 0 and k < n:
                    args = [(start + j + 1, end + j + 1, val)
                            for start, end, val in split_lua_args(text[j + 1:k])]
                    yield i, k + 1, args
                    i = k + 1
                    continue
        i += 1


LUA_TABLE_RE = re.compile(r'\{\s*((?:"[^"]*"|\'[^\']*\')\s*(?:,\s*(?:"[^"]*"|\'[^\']*\')\s*)*)\}')
LUA_STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'')
LUA_TITLE_RE = re.compile(r'^(?:_|N_)?\s*(?:\(\s*"((?:[^"\\]|\\.)*)"\s*\)|"((?:[^"\\]|\\.)*)")\s*$')
LUA_ORDER_RE = re.compile(r'^\d+$')


def lua_title(text):
    m = LUA_TITLE_RE.match(text.strip())
    if not m:
        return None
    raw = m.group(1) or m.group(2) or ''
    return raw.replace('\\"', '"').replace("\\'", "'").replace('\\n', '\n')


def load_json(path):
    text = path.read_text(encoding='utf-8')
    # Upstream menu.d files occasionally contain trailing commas accepted by ucode.
    text = re.sub(r',(\s*[}\]])', r'\1', text)
    try:
        return json.loads(text)
    except (ValueError, OSError) as e:
        raise SystemExit(f'Cannot parse {path}: {e}')


def write_json(path, data):
    indent = '\t' if '\n\t' in path.read_text(encoding='utf-8') else 2
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + '\n', encoding='utf-8')


def apply(src, check=False):
    src = pathlib.Path(src).resolve()
    files = sorted(iter_project_files(src))
    pos = [p for p in files if '/usr/share/luci/menu.d/' in p.as_posix() and p.suffix == '.json']
    lua = [p for p in files if '/controller/' in p.as_posix() and p.suffix == '.lua']
    views = [p for p in files if '/resources/view/' in p.as_posix() and p.suffix == '.js']
    po_files = [p for p in files if p.suffix == '.po']

    global_catalog = {}
    local_catalogs = {}
    for p in po_files:
        cat = parse_po(p)
        for k, v in cat.items():
            global_catalog.setdefault(k, v)
        d = package_po_dir(p)
        if d:
            local_catalogs.setdefault(d, {}).update(cat)

    def translate(title, json_path):
        d = package_po_dir(json_path)
        local = local_catalogs.get(d, {}) if d else {}
        return local.get(title) or global_catalog.get(title) or title

    # --- 1. Remove target LuCI programs -------------------------------------
    removed_views = set()
    removed_nodes = set()
    for p in pos:
        data = load_json(p)
        changed = False
        for key, spec in list(data.items()):
            if not isinstance(spec, dict):
                continue
            target = key
            action = spec.get('action')
            if isinstance(action, dict) and action.get('type') in ('alias', 'rewrite'):
                target = action.get('path', key)
            if should_remove_key(key, spec) or is_removed(target):
                del data[key]
                removed_nodes.add(key)
                changed = True
                if isinstance(action, dict) and action.get('type') == 'view' and isinstance(action.get('path'), str):
                    root = package_root(p)
                    if root:
                        view = root / 'htdocs/luci-static/resources/view' / (action['path'] + '.js')
                        if view.is_file():
                            removed_views.add(view)
        if changed and not check:
            write_json(p, data)

    # Remove view scripts of deleted nodes and neutralize links to them.
    removed_view_names = {v.relative_to(package_root(v) / 'htdocs/luci-static/resources/view').as_posix()[:-3]
                          for v in removed_views if package_root(v)}
    for p in views:
        rel = p.as_posix()
        if any('/resources/view/' + name + '.js' in rel for name in removed_view_names):
            removed_views.add(p)
            continue
        text = p.read_text(encoding='utf-8')
        new = text
        for r in REMOVE_PATHS:
            new = new.replace("L.url('" + r, "L.url('admin/network")
            new = new.replace('L.url("' + r, 'L.url("admin/network')
        if new != text and not check:
            p.write_text(new, encoding='utf-8')

    if not check:
        for v in removed_views:
            if v.is_file():
                v.unlink()

    # --- 2. Collect second-level nodes --------------------------------------
    # node -> {'title', 'orig_order', 'zh', 'han', 'json': [(file, key)], 'lua': [(file, span)]}
    nodes = {}

    def record(path, title, orig_order, source, json_path=None, span=None):
        zh = translate(title, json_path) if json_path else (global_catalog.get(title) or title)
        entry = nodes.setdefault(path, {
            'title': title, 'orig_order': orig_order, 'zh': zh,
            'han': han_count(zh), 'json': [], 'lua': [],
        })
        # Lua controllers are processed after JSON files and take precedence.
        if source == 'lua' or not entry['json']:
            entry['title'] = title
            entry['orig_order'] = orig_order
            entry['zh'] = zh
            entry['han'] = han_count(zh)
        if source == 'lua':
            entry['lua'].append(span)
        else:
            entry['json'].append(json_path)

    for p in pos:
        data = load_json(p)
        for key, spec in data.items():
            if not second_level(key) or should_remove_key(key, spec) or not isinstance(spec, dict):
                continue
            title = spec.get('title')
            if not isinstance(title, str):
                continue
            record(key, title, as_order(spec.get('order')), 'json', p)

    for p in lua:
        text = p.read_text(encoding='utf-8')
        for _, _, args in find_lua_entries(text):
            if len(args) < 4:
                continue
            table = args[0][2]
            m = LUA_TABLE_RE.fullmatch(table)
            if not m:
                continue
            parts = [LUA_STR_RE.fullmatch(s.strip())
                     for s in table.strip()[1:-1].split(',') if s.strip()]
            strings = [(x.group(1) or x.group(2)).replace('\\"', '"') for x in parts if x]
            if len(strings) != 3 or strings[0] != 'admin':
                continue
            title = lua_title(args[2][2])
            order = args[3][2].strip()
            if title is None or not LUA_ORDER_RE.fullmatch(order):
                continue
            path = '/'.join(strings)
            if is_removed(path):
                continue
            record(path, title, int(order), 'lua', span=(p, args[3][0], args[3][1]))

    # --- 3. Sort by Chinese character count and assign new order ------------
    ordered = sorted(nodes.items(), key=lambda kv: (kv[1]['han'], kv[1]['orig_order'], kv[0]))

    # 指定的相对位置覆盖（after=False 表示紧挨在锚点上面，True 表示紧挨在锚点下面）
    RELATIVE_OVERRIDES = (
        # 系统：LED 配置放在 备份与更新 上面
        ('admin/system/leds', 'admin/system/flash', False),
        # 网络：网络诊断放在 防火墙 后面
        ('admin/network/diagnostics', 'admin/network/firewall', True),
        # 网络：无线放在 路由 上面
        ('admin/network/wireless', 'admin/network/routes', False),
    )
    # 服务菜单不做固定顺序覆盖，严格按中文标题字数升序
    SERVICES_ORDER = ()

    def reposition(items, moving, anchor, after):
        paths = [k for k, _ in items]
        if moving not in paths or anchor not in paths:
            return items
        result = [it for it in items if it[0] != moving]
        pos = next(i for i, (k, _) in enumerate(result) if k == anchor) + (1 if after else 0)
        result.insert(pos, next(it for it in items if it[0] == moving))
        return result

    for moving, anchor, after in RELATIVE_OVERRIDES:
        ordered = reposition(ordered, moving, anchor, after)

    # 显式保证「服务」分组内始终按字数升序（不受相对位置覆盖影响）
    svc_positions = [i for i, (k, _) in enumerate(ordered) if k.startswith('admin/services/')]
    if svc_positions:
        svc_sorted = sorted((ordered[i] for i in svc_positions),
                            key=lambda kv: (kv[1]['han'], kv[1]['orig_order'], kv[0]))
        for pos, item in zip(svc_positions, svc_sorted):
            ordered[pos] = item

    plan = {
        'rule': ('second-level LuCI menus sorted ascending by Chinese character count of zh_cn '
                 'title, with explicit relative-position overrides and 服务-group ascending sort'),
        'relative_overrides': [
            {'moving': m, 'anchor': a, 'after': a_flag} for m, a, a_flag in RELATIVE_OVERRIDES
        ],
        'services_order': list(SERVICES_ORDER),
        'services_sorted_by_han': True,
        'removed': list(REMOVE_PATHS),
        'removed_views': sorted(v.relative_to(src).as_posix() for v in removed_views),
        'second_level': [],
    }
    for idx, (path, info) in enumerate(ordered):
        order = 10 + 10 * idx
        plan['second_level'].append({
            'path': path, 'title': info['title'], 'zh_title': info['zh'],
            'han_count': info['han'], 'order': order,
        })
        if check:
            continue
        for p in info['json']:
            data = load_json(p)
            if path in data and isinstance(data[path], dict):
                data[path]['order'] = order
                write_json(p, data)
    if not check:
        lua_edits = {}
        for item in plan['second_level']:
            for p, start, end in nodes[item['path']]['lua']:
                lua_edits.setdefault(p, []).append((start, end, item['order']))
        for p, edits in lua_edits.items():
            text = p.read_text(encoding='utf-8')
            for start, end, order in sorted(edits, reverse=True):
                text = text[:start] + str(order) + text[end:]
            p.write_text(text, encoding='utf-8')

    if not check:
        (src / 'menu-plan.json').write_text(
            json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    return plan


def main():
    args = sys.argv[1:]
    check = '--check' in args
    args = [a for a in args if a != '--check']
    if len(args) != 1:
        raise SystemExit('Usage: python3 scripts/menu.py [--check] <openwrt-src>')
    plan = apply(args[0], check=check)
    print(f"{'CHECK' if check else 'APPLIED'}: removed {len(plan['removed'])} menu paths, "
          f"{len(plan['removed_views'])} view scripts; sorted {len(plan['second_level'])} second-level menus")
    for item in plan['second_level']:
        print(f"  {item['order']:>4}  {item['han_count']:>2}字  {item['zh_title']}  ({item['path']})")


if __name__ == '__main__':
    main()
