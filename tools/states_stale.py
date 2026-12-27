# -*- coding: utf-8 -*-
"""MOD のステートのファイル全部について，「基準バニラより下げた・消した」項目を数える．何も書き換えない．

MOD のファイルが基準より古いバニラを元にしていると，その後バニラが足した・増やした項目が，
こう見える．2a・2b・2c・2e のすべてを，git の版 (例: v2.7.0) の中身で調べる．

使い方: python -I tools/states_stale.py <MOD> <BASE> <THEIRS> <TSV> <git の版> <出力 TSV>
"""
import collections
import csv
import os
import re
import sys

MOD, BASE, THEIRS, TSV, REV, OUT = sys.argv[1:7]
sys.path.insert(0, os.path.join(MOD, 'tools'))
import merge_overrides as mo  # noqa: E402
import merge_states as ms  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def group(pk):
    path, key = pk
    k = 'victory_points' if ms.VP_RE.match(key) else key.decode('utf-8', 'replace')
    if path[1:2] == (b'resources',):
        return 'resources/' + k
    if b'buildings' in path:
        return 'buildings/' + ('<州>/' if ms.NUM_RE.match(path[-1]) else '') + k
    if len(path) > 2:
        return '<日付や条件のブロック>/' + k
    return k


def main():
    slots = ms.load_category_slots(THEIRS, MOD)
    files = collections.Counter()
    stale_files = collections.Counter()
    by_key = collections.Counter()
    by_bucket_kind = collections.Counter()
    all_changes = collections.Counter()
    rows_out = []
    with open(TSV, encoding='utf-8', newline='') as f:
        rows = [r for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
                if r['rel'].startswith('history/states/') and r['kind'] == 'text' and r['bucket'][:2] in ('2a', '2b', '2c', '2e')]
    for r in rows:
        rel, bk = r['rel'], r['bucket'][:2]
        ours_raw = mo.git_show(MOD, REV, rel)
        bp = mo.source_path(BASE, r['base_src'], rel)
        if ours_raw is None or not bp or not os.path.isfile(bp):
            files[(bk, '実体なし')] += 1
            continue
        files[(bk, '対象')] += 1
        vb = ms.kv_view(mo.parse_tree(mo.split_bom(mo.read(bp))[1]))
        vo = ms.kv_view(mo.parse_tree(mo.split_bom(ours_raw)[1]))
        # 現行バニラを基準と同じと見なすと，MOD と基準の違いだけが残る
        _, todo, issues = ms.resolve(vb, vo, vb, slots, 'hold')
        all_changes[bk] += len(todo) + len(issues)
        n = 0
        for kind, desc, pk in issues:
            if kind != 'stale':
                by_bucket_kind[(bk, kind)] += 1
                continue
            n += 1
            what = '消した' if '消した' in desc else '下げた'
            by_key[(group(pk), what)] += 1
            by_bucket_kind[(bk, what)] += 1
            rows_out.append((rel, bk, ms.label(pk), what, ms.fmt(ms.cvals(vb, pk)), ms.fmt(ms.cvals(vo, pk))))
        if n:
            stale_files[bk] += 1
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('rel\tbucket\titem\tkind\tbase\tmod\n')
        for row in rows_out:
            f.write('\t'.join(row) + '\n')
    print('区分ごと (対象の本数 / 下げた・消した項目のある本数 / MOD が変えた項目の総数 / 下げた / 消した):')
    for bk in ('2a', '2b', '2c', '2e'):
        print(f'  {bk}: {files[(bk, "対象")]:4d} / {stale_files[bk]:4d} / {all_changes[bk]:5d} / {by_bucket_kind[(bk, "下げた")]:4d} / {by_bucket_kind[(bk, "消した")]:4d}'
              + (f'   実体なし {files[(bk, "実体なし")]}' if files[(bk, '実体なし')] else ''))
    other = {k: v for k, v in by_bucket_kind.items() if k[1] not in ('下げた', '消した')}
    if other:
        print('  そのほか:', other)
    print(f'合計: {sum(stale_files.values())} 本 / {len(rows_out)} 項目')
    keys = collections.Counter()
    for (k, what), v in by_key.items():
        keys[k] += v
    print('キーごと (合計: 下げた / 消した):')
    for k, v in keys.most_common(45):
        print(f'  {v:4d}  {k:48s} {by_key[(k, "下げた")]:4d} / {by_key[(k, "消した")]:4d}')


if __name__ == '__main__':
    main()
