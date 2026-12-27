# -*- coding: utf-8 -*-
"""history/states の衝突を，項目 (キー) 単位で調べる．何も書き換えない．

使い方: python -I states_survey.py <MOD> <BASE> <THEIRS> <TSV> <OUT_DIR>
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
NUM = re.compile(rb'^\d+$')
DATE = re.compile(rb'^\d+\.\d+\.\d+$')


def read(p):
    with open(p, 'rb') as f:
        return mo.split_bom(f.read())[1]


def kv_view(tree):
    """state の木を {(パス, キー): [値...]} に直す．

    victory_points = { 州 値 } は州をキーにする．provinces = { ... } は 1 つの多値キーにする．
    """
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
    """集計用の名前．州番号と日付をまとめる．"""
    segs = []
    for s in path:
        if NUM.match(s):
            segs.append(b'<prov>')
        elif DATE.match(s):
            segs.append(b'<date>')
        else:
            segs.append(s)
    k = re.sub(rb'^victory_points\[\d+\]$', b'victory_points[<prov>]', key)
    return (b'/'.join(segs[1:] + [k])).decode('utf-8', 'replace')   # 先頭の state/ は省く


def compare(base, ours, theirs):
    """キー単位の 3 者比較．(キーごとの判定のリスト)"""
    vb, vo, vt = (kv_view(mo.parse_tree(x)) for x in (base, ours, theirs))
    res = []
    for pk in set(vb) | set(vo) | set(vt):
        b, o, t = sorted(vb.get(pk, [])), sorted(vo.get(pk, [])), sorted(vt.get(pk, []))
        if b == o == t:
            continue
        multi = max(len(b), len(o), len(t)) > 1
        if o == b:
            kind = 'van'
        elif t == b:
            kind = 'mod'
        elif o == t:
            kind = 'both_same'
        elif multi:
            kind = 'both_multi'      # 集合として足し引きできる (州の一覧，中核州など)
        else:
            kind = 'conflict'        # 1 つしか値を持てないキーを，双方が別の値にした
        res.append((pk, kind, b, o, t))
    return res


def conflict_hunks(merger, base, ours, theirs):
    """diff3 形式の衝突を (ours の行, base の行, theirs の行) のリストで返す (改行コードは無視)．"""
    conf, out = merger.run(mo.prepare(ours, 'eol'), mo.prepare(base, 'eol'), mo.prepare(theirs, 'eol'))
    hunks = []
    cur = None
    side = None
    for ln in out.split(b'\n'):
        if ln.startswith(b'<<<<<<< '):
            cur = {'o': [], 'b': [], 't': []}
            side = 'o'
        elif ln.startswith(b'||||||| ') and cur is not None:
            side = 'b'
        elif ln == b'=======' and cur is not None:
            side = 't'
        elif ln.startswith(b'>>>>>>> ') and cur is not None:
            hunks.append((cur['o'], cur['b'], cur['t']))
            cur = None
            side = None
        elif cur is not None:
            cur[side].append(ln)
    return hunks


SIMPLE = re.compile(rb'^\s*(?:#.*)?$|^\s*[A-Za-z_][A-Za-z0-9_.:@]*\s*=\s*("[^"]*"|[^\s{}#]+)\s*(?:#.*)?$')
NUMS = re.compile(rb'^[\s\d]*(?:#.*)?$')


def hunk_type(o, b, t):
    lines = o + b + t
    if all(SIMPLE.match(mo.strip_comment(x)) or NUMS.match(mo.strip_comment(x)) for x in lines):
        if any(NUMS.match(x) and x.strip() for x in lines):
            return 'kv+nums' if any(b'=' in mo.strip_comment(x) for x in lines) else 'nums'
        return 'kv'
    return 'block'


def main():
    rows = []
    with open(TSV, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['rel'].startswith('history/states/') and r['bucket'].startswith('2c'):
                rows.append(r)
    merger = mo.Merger()
    kind_by_key = collections.defaultdict(collections.Counter)     # 判定 -> キー -> 件数
    files_by_kind_key = collections.defaultdict(lambda: collections.defaultdict(set))
    per_file = []
    hunk_types = collections.Counter()
    hunk_total = 0
    examples = collections.defaultdict(list)
    try:
        for r in rows:
            rel = r['rel']
            ours = read(os.path.join(MOD, rel))
            base = read(mo.source_path(BASE, r['base_src'], rel))
            theirs = read(mo.source_path(THEIRS, r['theirs_src'], rel))
            res = compare(base, ours, theirs)
            c = collections.Counter(k for _, k, *_ in res)
            for (path, key), kind, b, o, t in res:
                nk = norm_key(path, key)
                kind_by_key[kind][nk] += 1
                files_by_kind_key[kind][nk].add(rel)
                if kind in ('conflict', 'both_multi') and len(examples[(kind, nk)]) < 4:
                    examples[(kind, nk)].append((rel, b, o, t))
            hs = conflict_hunks(merger, base, ours, theirs)
            hunk_total += len(hs)
            ht = collections.Counter(hunk_type(*h) for h in hs)
            hunk_types.update(ht)
            per_file.append((rel, len(hs), c['conflict'], c['both_multi'], c['mod'], c['van'], c['both_same'], dict(ht)))
    finally:
        merger.close()

    with open(os.path.join(OUT, 'states_2c_files.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('rel\thunks\tkey_conflicts\tboth_multi\tmod_only\tvan_only\tboth_same\thunk_types\n')
        for row in per_file:
            f.write('\t'.join(str(x) for x in row) + '\n')

    n = len(per_file)
    print(f'対象 {n} 本 / テキストの衝突 {hunk_total} 箇所')
    zero = [p for p in per_file if p[2] == 0]
    print(f'キー単位で本当に食い違うものが 0 件のファイル: {len(zero)} 本 / 1 件以上: {n - len(zero)} 本')
    print(f'  うち，多値キー (州の一覧など) を双方が変えたファイル: {sum(1 for p in per_file if p[3])} 本')
    print('衝突箇所の形:', dict(hunk_types))
    for kind, title in (('conflict', '本当の食い違い (1 つしか値を持てないキーを双方が別の値に)'),
                        ('both_multi', '多値キーを双方が変更 (集合として足し引きできる)'),
                        ('van', 'バニラだけが変更'), ('mod', 'MOD だけが変更'), ('both_same', '双方が同じ変更')):
        tot = sum(kind_by_key[kind].values())
        print(f'\n== {title}: {tot} 件 ==')
        for k, c in kind_by_key[kind].most_common(18):
            print(f'  {c:5d} 件 / {len(files_by_kind_key[kind][k]):3d} 本  {k}')
    print('\n== 本当の食い違いの例 (基準 / MOD / 現行) ==')
    for (kind, nk), exs in sorted(examples.items(), key=lambda kv: -kind_by_key[kv[0][0]][kv[0][1]]):
        if kind != 'conflict':
            continue
        for rel, b, o, t in exs[:2]:
            fmt = lambda v: (b','.join(v).decode('utf-8', 'replace') or '(なし)')
            print(f'  {nk}: {fmt(b)} / {fmt(o)} / {fmt(t)}   [{rel.split("/")[-1]}]')


if __name__ == '__main__':
    main()
