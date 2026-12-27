# -*- coding: utf-8 -*-
"""ステートの衝突の解き方を決めるための追加調査．何も書き換えない．

「現行バニラのファイルを土台に，MOD の改変 (基準 -> MOD のキー単位の差) を載せ直す」としたとき，
MOD の改変がどんな操作になるかを数える．

使い方: python -I states_detail.py <MOD> <BASE> <THEIRS> <TSV> <OUT_DIR>
"""
import collections
import csv
import os
import re
import sys

MOD, BASE, THEIRS, TSV, OUT = sys.argv[1:6]
sys.path.insert(0, os.path.join(MOD, 'tools'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merge_overrides as mo  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
NUM = re.compile(rb'^\d+$')
DATE = re.compile(rb'^\d+\.\d+\.\d+$')
OWN_KEYS = {b'owner', b'controller', b'add_core_of', b'remove_core_of', b'add_claim_by', b'remove_claim_by',
            b'transfer_state_to', b'set_state_owner_to', b'set_state_controller_to', b'transfer_state'}


def read(p):
    with open(p, 'rb') as f:
        return mo.split_bom(f.read())[1]


def kv_view(tree):
    d = collections.defaultdict(list)

    def walk(node, path):
        for k, op, v in node:
            if isinstance(v, list):
                items = [x for kk, _, x in v if kk is None and not isinstance(x, list)]
                if k == b'victory_points' and len(items) == 2 and len(v) == 2:
                    d[(path, b'victory_points[' + items[0] + b']')].append(items[1])
                elif k == b'provinces' and len(items) == len(v):
                    d[(path, b'provinces')].extend(items)
                else:
                    walk(v, path + (mo.fold_key(k),))
            elif k is None:
                d[(path, b'<item>')].append(v)
            else:
                d[(path, k)].append(op + v)

    walk(tree, ())
    return d


def norm_key(path, key):
    segs = [b'<prov>' if NUM.match(s) else (b'<date>' if DATE.match(s) else s) for s in path]
    k = re.sub(rb'^victory_points\[\d+\]$', b'victory_points[<prov>]', key)
    return (b'/'.join(segs[1:] + [k])).decode('utf-8', 'replace')


def prov_of(path, key):
    """州をキーにした項目なら，その州番号 (int)．"""
    m = re.match(rb'^victory_points\[(\d+)\]$', key)
    if m:
        return int(m.group(1))
    for i, s in enumerate(path):
        if s == b'buildings' and i + 1 < len(path) and NUM.match(path[i + 1]):
            return int(path[i + 1])
    return None


def state_id(view):
    v = view.get(((b'state',), b'id'))
    return int(v[0][1:]) if v else None


def main():
    theirs_dir = os.path.join(THEIRS, 'history', 'states')
    id_to_theirs = {}
    for name in os.listdir(theirs_dir):
        if name.lower().endswith('.txt'):
            sid = state_id(kv_view(mo.parse_tree(read(os.path.join(theirs_dir, name)))))
            id_to_theirs[sid] = name
    rows = []
    with open(TSV, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['rel'].startswith('history/states/') and r['bucket'][:2] in ('2c', '2e'):
                rows.append(r)

    ops = collections.Counter()
    ops_by_key = collections.defaultdict(collections.Counter)
    files_with = collections.defaultdict(set)
    moved = []            # 州が別のステートへ移った項目
    own_inter = []        # 所有国まわりを双方が触ったファイル
    multi_both = []
    per_file = {}
    for r in rows:
        rel = r['rel']
        name = rel.split('/')[-1]
        b2 = r['bucket'][:2]
        ours = read(os.path.join(MOD, rel))
        base = read(mo.source_path(BASE, r['base_src'], rel))
        vo, vb = kv_view(mo.parse_tree(ours)), kv_view(mo.parse_tree(base))
        if b2 == '2e':
            tname = id_to_theirs.get(state_id(vo))
            if tname is None:
                print('現行に同じ ID が無い:', name)
                continue
            theirs = read(os.path.join(theirs_dir, tname))
        else:
            theirs = read(mo.source_path(THEIRS, r['theirs_src'], rel))
        vt = kv_view(mo.parse_tree(theirs))
        t_paths = {p for p, _ in vt}
        # ブロックそのものが現行にあるか (末端が無くても親はあることがある) は，接頭辞で判定する
        t_prefixes = set()
        for p in t_paths:
            for i in range(len(p) + 1):
                t_prefixes.add(p[:i])
        t_provs = {int(x) for x in vt.get(((b'state',), b'provinces'), []) if x.isdigit()}
        c = collections.Counter()
        mod_own = van_own = False
        for pk in set(vb) | set(vo) | set(vt):
            path, key = pk
            b, o, t = sorted(vb.get(pk, [])), sorted(vo.get(pk, [])), sorted(vt.get(pk, []))
            nk = norm_key(path, key)
            if key in OWN_KEYS:
                if o != b:
                    mod_own = True
                if t != b:
                    van_own = True
            if o == b:
                continue                     # MOD は変えていない -> 現行のまま
            if key == b'provinces':
                op = 'MOD が州の一覧を変更'
            else:
                multi = max(len(b), len(o), len(t)) > 1
                pv = prov_of(path, key)
                if pv is not None and pv not in t_provs and o:
                    op = '州が別のステートへ移った'
                    moved.append((name, b2, nk, pv, b, o, t))
                elif multi:
                    op = '多値: 足し引き'
                    if t != b and o != t:
                        multi_both.append((name, nk, b, o, t))
                elif not o:
                    op = '削除' if t else '削除 (現行でも無い)'
                elif t == o:
                    op = '現行と同じ値 (何もしない)'
                elif t:
                    op = '値の置き換え'
                elif path in t_prefixes:
                    op = '行の追加 (親ブロックあり)'
                else:
                    op = '行の追加 (親ブロックが現行に無い)'
            ops[op] += 1
            ops_by_key[op][nk] += 1
            files_with[op].add(name)
            c[op] += 1
        if mod_own and van_own:
            own_inter.append((name, b2))
        per_file[name] = c

    print(f'対象 {len(per_file)} 本 (2c と 2e)')
    print('\n== 現行バニラを土台にしたとき，MOD の改変が何の操作になるか ==')
    for op, n in ops.most_common():
        top = ', '.join(f'{k} {v}' for k, v in ops_by_key[op].most_common(6))
        print(f'  {n:5d} 件 / {len(files_with[op]):3d} 本  {op}   [{top}]')

    print(f'\n== 州が別のステートへ移った項目: {len(moved)} 件 ==')
    for name, b2, nk, pv, b, o, t in moved[:40]:
        fmt = lambda v: (b','.join(v).decode('utf-8', 'replace') or '(なし)')
        print(f'  {b2} {name}: {nk} 州 {pv}  基準 {fmt(b)} / MOD {fmt(o)} / 現行 {fmt(t)}')

    print(f'\n== 多値キーを双方が変えたもの: {len(multi_both)} 件 ==')
    for name, nk, b, o, t in multi_both:
        fmt = lambda v: (b','.join(v).decode('utf-8', 'replace') or '(なし)')
        print(f'  {name}: {nk}  基準 {fmt(b)} / MOD {fmt(o)} / 現行 {fmt(t)}')

    print(f'\n== 所有国・中核州まわりを MOD とバニラの両方が触ったファイル: {len(own_inter)} 本 ==')
    for name, b2 in own_inter:
        rel = 'history/states/' + name
        ours = kv_view(mo.parse_tree(read(os.path.join(MOD, rel))))
        r = next(x for x in rows if x['rel'] == rel)
        base = kv_view(mo.parse_tree(read(mo.source_path(BASE, r['base_src'], rel))))
        if b2 == '2e':
            theirs = kv_view(mo.parse_tree(read(os.path.join(theirs_dir, id_to_theirs[state_id(ours)]))))
        else:
            theirs = kv_view(mo.parse_tree(read(mo.source_path(THEIRS, r['theirs_src'], rel))))
        parts = []
        for pk in sorted(set(base) | set(ours) | set(theirs)):
            if pk[1] not in OWN_KEYS:
                continue
            b, o, t = sorted(base.get(pk, [])), sorted(ours.get(pk, [])), sorted(theirs.get(pk, []))
            if b == o == t:
                continue
            fmt = lambda v: (b','.join(x.lstrip(b'=') for x in v).decode('utf-8', 'replace') or '-')
            parts.append(f'{norm_key(*pk).replace("history/", "")}: {fmt(b)} / {fmt(o)} / {fmt(t)}')
        print(f'  {b2} {name}: ' + ' ; '.join(parts)[:330])

    with open(os.path.join(OUT, 'states_ops.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        keys = [k for k, _ in ops.most_common()]
        f.write('file\t' + '\t'.join(keys) + '\n')
        for name, c in sorted(per_file.items()):
            f.write(name + '\t' + '\t'.join(str(c.get(k, 0)) for k in keys) + '\n')


if __name__ == '__main__':
    main()
