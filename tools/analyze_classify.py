# -*- coding: utf-8 -*-
"""classify.tsv を読み，「空にして無効化している上書き」を分けて集計し直す．読み取り専用．

使い方: python -I tools/analyze_classify.py <MOD> <BASE> <THEIRS> <classify.tsv> <OUT_DIR>

結果は <OUT_DIR>/classify2.tsv に出る (classify.tsv に blank と bucket の 2 列を足したもの)．
"""
import collections
import csv
import os
import re
import sys

mod, base, theirs, tsv, out = sys.argv[1:6]
SCRIPT_EXT = {'.txt', '.gui', '.gfx', '.asset'}
TOK = re.compile(rb'"[^"\n]*"|[{}]|[<>=!]+|[^\s{}=<>!"]+')


def strip_comment(line):
    if b'#' not in line:
        return line
    inq = False
    for i, ch in enumerate(line):
        if ch == 0x22:
            inq = not inq
        elif ch == 0x23 and not inq:
            return line[:i]
    return line


def ntokens(b):
    if b.startswith(b'\xef\xbb\xbf'):
        b = b[3:]
    n = 0
    for ln in b.replace(b'\r', b'\n').split(b'\n'):
        n += len(TOK.findall(strip_comment(ln)))
    return n


def top2(rel):
    p = rel.split('/')
    return '/'.join(p[:2]) if len(p) > 2 else (p[0] if len(p) > 1 else '(直下)')


def num(v):
    try:
        return int(v)
    except ValueError:
        return 0


rows = []
with open(tsv, encoding='utf-8', newline='') as f:
    for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
        rows.append(r)

for r in rows:
    r['blank'] = ''
    if r['kind'] == 'text' and r['cat'] != 'own':
        ext = os.path.splitext(r['rel'].lower())[1]
        with open(os.path.join(mod, r['rel'].replace('/', os.sep)), 'rb') as f:
            b = f.read()
        if ext in SCRIPT_EXT:
            r['blank'] = '1' if ntokens(b) == 0 else '0'
        else:
            r['blank'] = '1' if not b.replace(b'\xef\xbb\xbf', b'').strip() else '0'

# 区分を付け直す
def bucket(r):
    c = r['cat']
    if c == 'own':
        return '0 独自'
    if r['blank'] == '1':
        return {'C1': '3a 空で無効化 (バニラは変更なし)', 'C2': '3b 空で無効化 (バニラは変更あり)',
                'C3': '3c 空で無効化 (バニラは削除済み)', 'D': '3d 空 (基準に無く現行にある)'}.get(c, '3x 空 (その他)')
    if c == 'B1u':
        return '1a 改変なし (バニラも変更なし)'
    if c == 'B1c':
        return '1b 改変なし (バニラは変更あり)'
    if c == 'B2':
        return '1c 改変なし (バニラは削除済み)'
    if c == 'C1':
        return '2a 改変あり (バニラは変更なし)'
    if c == 'C2':
        if r['kind'] != 'text':
            return '2d 改変あり・バイナリ (バニラも変更)'
        return '2b 改変あり (マージ衝突なし)' if (num(r['conflicts']) == 0 and r['merge_rc'] == '0') else '2c 改変あり (マージ衝突あり)'
    if c == 'C3':
        return '2e 改変あり (バニラは削除済み)'
    if c == 'D':
        return '4 基準に無く現行にある'
    return '? ' + c


for r in rows:
    r['bucket'] = bucket(r)

cnt = collections.Counter()
for r in rows:
    cnt[(r['bucket'], r['kind'])] += 1
print(f'MOD のファイル {len(rows)} 本')
print('\n== 区分 (text / bin / 計) ==')
for b in sorted({k[0] for k in cnt}):
    t, bn = cnt[(b, 'text')], cnt[(b, 'bin')]
    print(f'  {t:5d} {bn:5d} {t + bn:5d}  {b}')


def show(title, sel, top=30):
    c = collections.Counter(top2(r['rel']) for r in rows if sel(r))
    print(f'\n== {title}: {sum(c.values())} 本 ==')
    for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:top]:
        print(f'  {v:5d}  {k}')


for b in sorted({k[0] for k in cnt}):
    if not b.startswith('0'):
        show(b, lambda r, b=b: r['bucket'] == b)

confl = [r for r in rows if r['bucket'].startswith('2c')]
print(f"\n== 2c の衝突箇所 合計 {sum(num(r['conflicts']) for r in confl)} ==")
cc = collections.Counter()
for r in confl:
    cc[top2(r['rel'])] += num(r['conflicts'])
for k, v in sorted(cc.items(), key=lambda kv: -kv[1])[:25]:
    print(f'  {v:5d}  {k}')
print('\n== 2c 衝突の多いファイル 上位 30 ==')
for r in sorted(confl, key=lambda r: -num(r['conflicts']))[:30]:
    print(f"  {num(r['conflicts']):5d}  MOD +{r['mod_add']}/-{r['mod_del']}  バニラ +{r['van_add']}/-{r['van_del']}  {r['rel']}")

for label in ('2a', '2b', '2c', '2e'):
    s = [r for r in rows if r['bucket'].startswith(label) and r['kind'] == 'text']
    print(f"\n{label}: {len(s)} 本  MOD の追加 {sum(num(r['mod_add']) for r in s)} 行 / 削除 {sum(num(r['mod_del']) for r in s)} 行")

# 空にした上書きがあるフォルダで，1.13.7 より後に増えたバニラのファイル
def listing(root, folder):
    d = os.path.join(root, folder.replace('/', os.sep))
    if not os.path.isdir(d):
        return set()
    return {fn.lower() for fn in os.listdir(d) if os.path.isfile(os.path.join(d, fn))}


blank_folders = collections.Counter(os.path.dirname(r['rel']) for r in rows if r['blank'] == '1')
print('\n== 空の上書きがあるフォルダ: バニラの本数と，1.13.7 より後に増えた本数 ==')
print('  空  MOD上書き  基準  現行  新規  消滅  フォルダ')
modfiles = collections.defaultdict(set)
for r in rows:
    modfiles[os.path.dirname(r['rel']).lower()].add(os.path.basename(r['rel']).lower())
for folder, nb in sorted(blank_folders.items(), key=lambda kv: -kv[1]):
    bl, tl = listing(base, folder), listing(theirs, folder)
    ov = len(modfiles[folder.lower()] & bl)
    print(f'  {nb:4d} {ov:6d} {len(bl):6d} {len(tl):6d} {len(tl - bl):5d} {len(bl - tl):5d}  {folder}')

os.makedirs(out, exist_ok=True)
cols = list(rows[0].keys())
with open(os.path.join(out, 'classify2.tsv'), 'w', encoding='utf-8', newline='\n') as f:
    f.write('\t'.join(cols) + '\n')
    for r in rows:
        f.write('\t'.join(str(r[c]) for c in cols) + '\n')
