# -*- coding: utf-8 -*-
"""ステート全体の整合性を調べる (州の重複・抜け，ステート ID の重複，新ステートの出どころ)．何も書き換えない．

使い方: python -I states_global.py <MOD> <BASE> <THEIRS> <TSV> <OUT_DIR>
"""
import collections
import csv
import os
import re
import sys

MOD, BASE, THEIRS, TSV, OUT = sys.argv[1:6]
sys.path.insert(0, os.path.join(MOD, 'tools'))
import merge_overrides as mo  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
os.makedirs(OUT, exist_ok=True)
SD = os.path.join('history', 'states')


def read(p):
    with open(p, 'rb') as f:
        return mo.split_bom(f.read())[1]


def state_info(body):
    """(id, 州の集合, owner, 中核州の集合, 木)"""
    tree = mo.parse_tree(body)
    sid = None
    provs = set()
    owner = None
    cores = set()
    for k, _, v in tree:
        if k != b'state' or not isinstance(v, list):
            continue
        for k2, _, v2 in v:
            if k2 == b'id' and not isinstance(v2, list):
                sid = int(v2)
            elif k2 == b'provinces' and isinstance(v2, list):
                provs |= {int(x) for kk, _, x in v2 if kk is None and not isinstance(x, list) and x.isdigit()}
            elif k2 == b'history' and isinstance(v2, list):
                for k3, _, v3 in v2:
                    if k3 == b'owner' and not isinstance(v3, list) and owner is None:
                        owner = v3.decode()
                    elif k3 == b'add_core_of' and not isinstance(v3, list):
                        cores.add(v3.decode())
    return sid, provs, owner, cores


def load_dir(root):
    d = {}
    p = os.path.join(root, SD)
    for name in os.listdir(p):
        if name.lower().endswith('.txt'):
            d[name] = state_info(read(os.path.join(p, name)))
    return d


def land_provinces(root):
    land = set()
    with open(os.path.join(root, 'map', 'definition.csv'), encoding='latin-1') as f:
        for ln in f:
            c = ln.strip().split(';')
            if len(c) >= 5 and c[0].isdigit() and c[4] == 'land' and int(c[0]) != 0:
                land.add(int(c[0]))
    return land


def check(states, land, title):
    """states: {ファイル名: (id, 州, owner, 中核州)}"""
    by_id = collections.defaultdict(list)
    by_prov = collections.defaultdict(list)
    for name, (sid, provs, _, _) in states.items():
        by_id[sid].append(name)
        for p in provs:
            by_prov[p].append(name)
    dup_id = {k: v for k, v in by_id.items() if len(v) > 1}
    dup_prov = {k: v for k, v in by_prov.items() if len(v) > 1}
    missing = land - set(by_prov)
    unknown = set(by_prov) - land
    print(f'[{title}] ファイル {len(states)} / ID の重複 {len(dup_id)} 組 / 2 つ以上のステートに入っている州 {len(dup_prov)} '
          f'/ どのステートにも無い陸の州 {len(missing)} / 陸の州でないものを含む {len(unknown)}')
    return dup_id, dup_prov, missing


def main():
    base = load_dir(BASE)
    theirs = load_dir(THEIRS)
    mod = load_dir(MOD)
    land = land_provinces(THEIRS)
    bucket = {}
    with open(TSV, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['rel'].startswith('history/states/'):
                bucket[r['rel'].split('/')[-1]] = r['bucket'][:2]
    print(f'陸の州 (現行バニラの definition.csv): {len(land)}')
    print(f'ステートのファイル: 基準 {len(base)} / 現行 {len(theirs)} / MOD {len(mod)}')

    check(base, land_provinces(BASE), '基準バニラだけ')
    check(theirs, land, '現行バニラだけ')

    # いまの状態: MOD のファイルが同名のバニラを置き換え，名前の違うものは追加される
    now = dict(theirs)
    now.update(mod)
    dup_id, dup_prov, missing = check(now, land, 'いまの MOD + 現行バニラ')
    files_dup = collections.Counter()
    for p, names in dup_prov.items():
        for n in names:
            if n in mod:
                files_dup[n] += 1
    by_b = collections.Counter(bucket.get(n, '?') for n in files_dup)
    print('  州が重複している MOD のファイルの区分:', dict(by_b))
    print('  ID が重複している組の MOD 側の区分:', dict(collections.Counter(bucket.get(n, '?') for v in dup_id.values() for n in v if n in mod)))

    # 2c の州の一覧を 3 者マージ (集合の足し引き) にした場合
    merged = dict(now)
    prov_mod_changed = []
    prov_both = []
    for name, (sid, provs, owner, cores) in mod.items():
        if bucket.get(name) not in ('2c',) or name not in base or name not in theirs:
            continue
        b, t = base[name][1], theirs[name][1]
        if provs != b:
            prov_mod_changed.append(name)
            if t != b:
                prov_both.append(name)
        m = (provs - (b - t)) | (t - b)
        merged[name] = (sid, m, owner, cores)
    dup_id2, dup_prov2, missing2 = check(merged, land, '2c の州の一覧をバニラの変更に合わせた場合')
    print(f'  2c のうち MOD が州の一覧を変えていたもの: {len(prov_mod_changed)} 本 (うちバニラも変えた {len(prov_both)} 本) {prov_mod_changed[:8]}')
    left = collections.Counter()
    for p, names in dup_prov2.items():
        for n in names:
            if n in mod:
                left[n] += 1
    print('  まだ州が重複する MOD のファイルの区分:', dict(collections.Counter(bucket.get(n, '?') for n in left)))
    for n, c in left.most_common(25):
        others = sorted({o for p, names in dup_prov2.items() if n in names for o in names if o != n})
        print(f'    {bucket.get(n, "?")} {n}: {c} 州が重複 (相手: {", ".join(others[:4])})')

    # さらに 2e (バニラが改名・削除した 15 本) を外した場合
    without_2e = {k: v for k, v in merged.items() if not (k in mod and bucket.get(k) == '2e')}
    dup_id3, dup_prov3, missing3 = check(without_2e, land, 'さらに 2e の 15 本を外した場合')
    for n in sorted(set(n for names in dup_prov3.values() for n in names if n in mod)):
        print(f'    残り: {bucket.get(n, "?")} {n}')
    if missing3:
        print('    どのステートにも無い陸の州 (先頭 20):', sorted(missing3)[:20])

    # 2e の 15 本: 同じ ID が現行バニラのどのファイルにあるか
    id_to_theirs = collections.defaultdict(list)
    for name, (sid, *_r) in theirs.items():
        id_to_theirs[sid].append(name)
    print('\n== 2e: MOD の古い名前のファイルと，同じ ID を持つ現行バニラのファイル ==')
    for name in sorted(n for n in mod if bucket.get(n) == '2e'):
        sid, provs, owner, cores = mod[name]
        cur = id_to_theirs.get(sid, [])
        same = '同じ州' if cur and theirs[cur[0]][1] == provs else (f'州が違う (MOD {len(provs)} / 現行 {len(theirs[cur[0]][1])})' if cur else '')
        print(f'  {name} (ID {sid}, owner {owner}) -> {", ".join(cur) or "現行に同じ ID なし"} {same}')

    # 新しいステートの出どころ
    base_ids = {sid for sid, *_ in base.values()}
    prov_to_base = {}
    for name, (sid, provs, owner, cores) in base.items():
        for p in provs:
            prov_to_base[p] = name
    new_states = {n: v for n, v in theirs.items() if v[0] not in base_ids}
    print(f'\n== 現行バニラで増えたステート (基準に無い ID): {len(new_states)} ==')
    rows = []
    from_mod = collections.Counter()
    owner_diff = []
    for name, (sid, provs, owner, cores) in sorted(new_states.items(), key=lambda kv: kv[1][0]):
        src = collections.Counter(prov_to_base.get(p, '(基準でステート外)') for p in provs)
        srcs = [s for s, _ in src.most_common()]
        mod_src = [s for s in srcs if s in mod]
        for s in mod_src:
            from_mod[bucket.get(s, '?')] += 1
        info = []
        for s in srcs:
            if s in mod:
                mo_owner, b_owner = mod[s][2], base[s][2] if s in base else None
                tag = f'{s}[MOD {bucket.get(s, "?")}: owner {b_owner}->{mo_owner}]' if mo_owner != b_owner else f'{s}[MOD {bucket.get(s, "?")}]'
                if mo_owner != b_owner:
                    owner_diff.append((name, sid, owner, s, b_owner, mo_owner))
                info.append(tag)
            else:
                info.append(s)
        rows.append((sid, name, owner, len(provs), '; '.join(info)))
    with open(os.path.join(OUT, 'new_states.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('id\tfile\towner\tprovinces\tsource_states\n')
        for r in rows:
            f.write('\t'.join(str(x) for x in r) + '\n')
    n_from_mod = sum(1 for r in rows if '[MOD' in r[4])
    print(f'  うち，MOD が上書きしているステートから分かれたもの: {n_from_mod} (元のステートの区分: {dict(from_mod)})')
    print(f'  うち，元のステートの owner を MOD が変えていたもの: {len(owner_diff)}')
    for name, sid, owner, s, bo, mo_ in owner_diff[:40]:
        print(f'    新 {name} (owner {owner}) <- {s} (基準 {bo} / MOD {mo_})')


if __name__ == '__main__':
    main()
