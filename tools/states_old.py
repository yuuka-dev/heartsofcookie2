# -*- coding: utf-8 -*-
"""MOD のステートの値を古い版のバニラと突き合わせ，「MOD が直した値」と「古いままの値」を数える．何も書き換えない．

MOD の値が基準バニラと違う項目について，
  old : どれかの古い版のバニラと同じ値 (MOD は直していない)
  mod : どの版とも違う値 (MOD が直した)
に分ける．2a・2b・2c・2e のすべてを，git の版 (例: v2.7.0) の中身で調べる．

使い方: python -I tools/states_old.py <MOD> <BASE> <THEIRS> <TSV> <git の版> <出力 TSV> <古い版のバニラ> [...]
"""
import collections
import csv
import os
import sys

MOD, BASE, THEIRS, TSV, REV, OUT = sys.argv[1:7]
OLD_ROOTS = sys.argv[7:]
sys.path.insert(0, os.path.join(MOD, 'tools'))
import merge_overrides as mo  # noqa: E402
import merge_states as ms  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
DIRS = ('下げた', '消した', '上げた', '足した', '変えた')


def group(pk):
    path, key = pk
    k = ms.key_name(key).decode('utf-8', 'replace')
    if path[1:2] == (b'resources',):
        return 'resources/' + k
    if b'buildings' in path:
        return 'buildings/' + ('<州>/' if ms.NUM_RE.match(path[-1]) else '') + k
    if len(path) > 2:
        return '<日付や条件のブロック>/' + k
    return k


def direction(b, o, key, slots):
    """基準から MOD への変わり方．"""
    if len(b) == 1 and len(o) == 1:
        nb, no = ms.num_of(b[0]), ms.num_of(o[0])
        if nb is not None and no is not None:
            return '下げた' if no < nb else '上げた'
        if key == b'state_category':
            sb, so = slots.get(b[0].lstrip(b'=')), slots.get(o[0].lstrip(b'='))
            if sb is not None and so is not None and sb != so:
                return '下げた' if so < sb else '上げた'
        return '変えた'
    cb, co = collections.Counter(b), collections.Counter(o)
    removed, added = cb - co, co - cb
    if removed and not added:
        return '消した'
    if added and not removed:
        return '足した'
    return '変えた'


def main():
    slots = ms.load_category_slots(THEIRS, MOD)
    versions = ms.load_old_versions(OLD_ROOTS)
    names = [n for n, _ in versions]
    with open(TSV, encoding='utf-8', newline='') as f:
        rows = [r for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
                if r['rel'].startswith('history/states/') and r['kind'] == 'text' and r['bucket'][:2] in ('2a', '2b', '2c', '2e')]
    tot = collections.Counter()                  # (出どころ, 向き)
    by_key = collections.Counter()               # (キー, 出どころ, 向き)
    by_ver = collections.Counter()               # 版 -> その版と同じ値だった項目の数
    only_ver = collections.Counter()             # 版 -> その版だけが同じ値だった項目の数
    vintage = collections.Counter()              # ファイルごとの「いちばん多く説明した版」
    no_state = collections.Counter()
    out = []
    files = 0
    for r in rows:
        rel = r['rel']
        ours_raw = mo.git_show(MOD, REV, rel)
        bp = mo.source_path(BASE, r['base_src'], rel)
        if ours_raw is None or not bp or not os.path.isfile(bp):
            continue
        files += 1
        vb = ms.kv_view(mo.parse_tree(mo.split_bom(mo.read(bp))[1]))
        vo = ms.kv_view(mo.parse_tree(mo.split_bom(ours_raw)[1]))
        olds = ms.olds_for(versions, vo)
        for n in names:
            if n not in [x for x, _ in olds]:
                no_state[n] += 1
        # 現行バニラを基準と同じと見なすと，MOD と基準の違いだけが残る
        origin = ms.resolve(vb, vo, vb, slots, olds, stale='mod', conflict='mod', multi='merge')[3]
        per_file = collections.Counter()
        for pk in sorted(origin):
            ver, kind = origin[pk]
            b, o = ms.cvals(vb, pk), ms.cvals(vo, pk)
            d = direction(b, o, pk[1], slots)
            same = [n for n, view in olds if ms.cvals(view, pk) == o]
            tot[(kind, d)] += 1
            by_key[(group(pk), kind, d)] += 1
            for n in same:
                by_ver[n] += 1
                per_file[n] += 1
            if len(same) == 1:
                only_ver[same[0]] += 1
            eff = ms.effective_base(pk, o, b, olds)[0] if ver is not None else b
            out.append((rel, r['bucket'][:2], ms.label(pk), d, kind, ver or '', ' '.join(same), ms.fmt(b), ms.fmt(o), ms.fmt(eff)))
        if per_file:
            best = max(per_file.values())
            # 同点なら古い版 (元になった版は，それ以降の版でも同じ値のことが多いので，いちばん古いものを採る)
            vintage[[n for n in reversed(names) if per_file[n] == best][0]] += 1
        elif origin:
            vintage['(どの版とも合わない)'] += 1
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('rel\tbucket\titem\tdir\torigin\tnearest\tsame_as\tbase\tmod\tnearest_value\n')
        for row in out:
            f.write('\t'.join(row) + '\n')

    n_old = sum(v for (k, _), v in tot.items() if k == 'old')
    n_mod = sum(v for (k, _), v in tot.items() if k == 'mod')
    print(f'古い版: {", ".join(names) or "(なし)"}')
    print(f'対象 {files} 本．MOD の値が基準と違う項目 {n_old + n_mod} 件 = 古い版と同じ {n_old} 件 + どの版とも違う {n_mod} 件')
    print('向きごと (古い版と同じ / どの版とも違う):')
    for d in DIRS:
        print(f'  {d}: {tot[("old", d)]:5d} / {tot[("mod", d)]:5d}')
    print('版ごと (その版と同じ値だった項目 / その版だけが同じ値だった項目 / その版に無いステートのファイル):')
    for n in names:
        print(f'  {n:10s} {by_ver[n]:5d} / {only_ver[n]:5d} / {no_state[n]:4d}')
    print('ファイルごとの，いちばん多く合った版 (同点なら古い版):')
    for n, v in sorted(vintage.items(), key=lambda x: ms.version_key(x[0]) or [999]):
        print(f'  {n:22s} {v:4d} 本')
    keys = collections.Counter()
    for (k, kind, d), v in by_key.items():
        keys[k] += v
    print('キーごと (合計 | 古い版と同じ: 下げた 消した 上げた 足した 変えた | どの版とも違う: 同じ並び):')
    for k, v in keys.most_common(40):
        a = ' '.join(f'{by_key[(k, "old", d)]:4d}' for d in DIRS)
        b = ' '.join(f'{by_key[(k, "mod", d)]:4d}' for d in DIRS)
        print(f'  {v:5d}  {k:44s} | {a} | {b}')


if __name__ == '__main__':
    main()
