# -*- coding: utf-8 -*-
"""MOD が上書きしているスクリプトと，同じファイルの基準バニラとで，has_dlc の出現数を DLC ごとに比べる．読み取り専用．

新しい DLC の参照が MOD 側だけ極端に少ない場合，その上書きは「基準より古い版の写し」か
「意図して中身を削ったもの」のどちらかである．どちらかは実物の差分を見て切り分ける
(v2.7.0 では後者だった．空のファイルで上書きして無効化している)．
使い方: python -I tools/dlc_refs.py <MOD> <BASE>
"""
import collections
import os
import re
import sys

mod, base = sys.argv[1:3]
pat = re.compile(rb'has_dlc\s*=\s*"([^"]+)"')
cm, cb = collections.Counter(), collections.Counter()
fm = collections.defaultdict(collections.Counter)
fb = collections.defaultdict(collections.Counter)
nfiles = 0
for top in ('common', 'events', 'history'):
    for dp, dn, fns in os.walk(os.path.join(mod, top)):
        for fn in fns:
            if not fn.lower().endswith('.txt'):
                continue
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, mod)
            bf = os.path.join(base, rel)
            if not os.path.exists(bf):
                continue
            nfiles += 1
            folder = '/'.join(rel.replace(os.sep, '/').split('/')[:2])
            with open(full, 'rb') as f:
                a = f.read()
            with open(bf, 'rb') as f:
                b = f.read()
            for m in pat.findall(a):
                k = m.decode('latin1')
                cm[k] += 1
                fm[folder][k] += 1
            for m in pat.findall(b):
                k = m.decode('latin1')
                cb[k] += 1
                fb[folder][k] += 1
print(f'上書きスクリプト {nfiles} 本 (本体直下に同名があるもの)')
print('   MOD   基準  DLC')
for k in sorted(set(cm) | set(cb), key=lambda k: -cb[k]):
    print(f'{cm[k]:6d} {cb[k]:6d}  {k}')
for dlc in ('Arms Against Tyranny', 'By Blood Alone', 'No Step Back'):
    print(f'\n-- {dlc}: フォルダ別 (MOD / 基準) --')
    for folder in sorted(set(fm) | set(fb), key=lambda f: -fb[f][dlc]):
        if fb[folder][dlc] or fm[folder][dlc]:
            print(f'{fm[folder][dlc]:6d} {fb[folder][dlc]:6d}  {folder}')

# state ファイルの ID
def ids(root):
    d = os.path.join(root, 'history', 'states')
    out = {}
    for fn in os.listdir(d):
        m = re.match(r'(\d+)\s*-', fn)
        if m:
            out[int(m.group(1))] = fn
    return out

mi, bi = ids(mod), ids(base)
print(f'\nstate: MOD {len(mi)} 本 (最大 {max(mi)}) / 基準 {len(bi)} 本 (最大 {max(bi)})')
missing = sorted(set(bi) - set(mi))
print(f'基準にあって MOD に無い ID: {len(missing)} 本  範囲の例: {missing[:10]} ... {missing[-10:]}')
print(f'MOD にあって基準に無い ID: {sorted(set(mi) - set(bi))[:20]}')
renamed = [(i, mi[i], bi[i]) for i in sorted(set(mi) & set(bi)) if mi[i].lower() != bi[i].lower()]
print(f'同じ ID でファイル名が違う: {len(renamed)} 本')
for i, a, b in renamed[:12]:
    print(f'  {i}: MOD "{a}" / 基準 "{b}"')
