# -*- coding: utf-8 -*-
"""MOD の各ファイルを，基準バニラ (base) と現行バニラ (theirs) に突き合わせて仕分ける．読み取り専用．

使い方:
  python -I tools/classify_overrides.py <MOD> <BASE> <THEIRS> <OUT_DIR> [base で無視する DLC フォルダ名,...]

結果は <OUT_DIR>/classify.tsv に出る．続けて tools/analyze_classify.py にかけると，
空にして無効化している上書きを分けた区分 (bucket) が付く．

仕分け:
  own  : base にも theirs にも同じパスが無い (MOD 独自)
  B1u  : base と同じ / theirs にもある / バニラは base から変えていない
  B1c  : base と同じ / theirs にもある / バニラは base から変えた (古い写しが新しい内容を消している)
  B2   : base と同じ / theirs には無い (バニラが消したファイルの写し)
  C1   : base と違う / バニラは base から変えていない (そのまま使える)
  C2   : base と違う / バニラも base から変えた (3 者マージが要る)
  C3   : base と違う / theirs には無い (バニラが消したファイルを改変している)
  D    : base には無いが theirs にはある (後から同名のバニラファイルができた)
"""
import collections
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

TEXT_EXT = {'.txt', '.yml', '.gui', '.gfx', '.asset', '.lua', '.mod', '.info', '.csv',
            '.map', '.json', '.md', '.shader', '.fxh', '.settings'}
SCRIPT_EXT = {'.txt', '.gui', '.gfx', '.asset'}  # '#' コメントを外したトークン比較ができるもの
RANK = {'raw': 0, 'norm': 1, 'token': 2, 'diff': 3}
SKIP_TOP_DIRS = {'.git', '.claude', 'docs', 'tools'}
SKIP_TOP_FILES = {'.gitignore', '.gitattributes'}
GIT = shutil.which('git') or r'C:\Program Files\Git\cmd\git.exe'
TOK = re.compile(rb'"[^"\n]*"|[{}]|[<>=!]+|[^\s{}=<>!"]+')


def build_index(root, exclude_dlc=()):
    """仮想パス (小文字，/ 区切り) -> [(出どころ, 実体)]．DLC 配下は DLC フォルダからの相対パスで載せる．"""
    idx = collections.defaultdict(list)
    root = os.path.abspath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        parts = [] if rel == '.' else rel.split(os.sep)
        top = parts[0].lower() if parts else ''
        if top in ('dlc', 'integrated_dlc'):
            if len(parts) == 1:
                dirnames[:] = [d for d in dirnames if d.lower() not in exclude_dlc]
                continue
            label = top + '/' + parts[1]
            sub = parts[2:]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                if not sub:
                    if fn.lower().endswith('.zip'):
                        try:
                            with zipfile.ZipFile(full) as z:
                                for m in z.namelist():
                                    if not m.endswith('/'):
                                        idx[m.replace('\\', '/').lower()].append((label + '!zip', (full, m)))
                        except zipfile.BadZipFile:
                            pass
                    continue  # DLC 直下の .dlc や thumbnail.png は仮想パスに載らない
                idx['/'.join(sub + [fn]).lower()].append((label, full))
        else:
            for fn in filenames:
                idx['/'.join(parts + [fn]).lower()].append(('root', os.path.join(dirpath, fn)))
    return idx


def read_src(src):
    if isinstance(src, tuple):
        with zipfile.ZipFile(src[0]) as z:
            return z.read(src[1])
    with open(src, 'rb') as f:
        return f.read()


def norm(b):
    """BOM・改行コード・行末の空白・末尾の空行の違いを消す．"""
    if b.startswith(b'\xef\xbb\xbf'):
        b = b[3:]
    b = b.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
    lines = [ln.rstrip(b' \t') for ln in b.split(b'\n')]
    while lines and lines[-1] == b'':
        lines.pop()
    return b'\n'.join(lines) + b'\n'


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


def tokens(nb):
    out = []
    for ln in nb.split(b'\n'):
        out.extend(TOK.findall(strip_comment(ln)))
    return out


def eq_level(a, b, ext):
    if a == b:
        return 'raw'
    if ext not in TEXT_EXT:
        return 'diff'
    na, nb = norm(a), norm(b)
    if na == nb:
        return 'norm'
    if ext in SCRIPT_EXT and tokens(na) == tokens(nb):
        return 'token'
    return 'diff'


def pick(mod_bytes, cands, ext):
    """候補のうち MOD に最も近いものを選ぶ．全部違うときは DLC 側 (名前順で最後) を優先．"""
    best = None
    for label, src in sorted(cands, key=lambda c: (c[0] == 'root', c[0]), reverse=False):
        data = read_src(src)
        lv = eq_level(mod_bytes, data, ext)
        key = (RANK[lv], 0 if label != 'root' else 1)
        if best is None or key < best[0]:
            best = (key, lv, label, data)
    return best[1], best[2], best[3]


def numstat(a, b):
    r = subprocess.run([GIT, 'diff', '--no-index', '--numstat', '--', a, b], capture_output=True)
    out = r.stdout.decode('utf-8', 'replace').strip()
    if not out:
        return 0, 0
    p = out.split('\t')
    try:
        return int(p[0]), int(p[1])
    except ValueError:
        return -1, -1


def merge(ours, base, theirs):
    r = subprocess.run([GIT, 'merge-file', '-p', '--diff3', ours, base, theirs], capture_output=True)
    conf = sum(1 for ln in r.stdout.split(b'\n') if ln.startswith(b'<<<<<<< '))
    return r.returncode, conf, r.stdout


def main():
    mod, base, theirs, out = sys.argv[1:5]
    excl = tuple(x.strip().lower() for x in sys.argv[5].split(',')) if len(sys.argv) > 5 else ()
    os.makedirs(out, exist_ok=True)
    print('索引を作成中...', file=sys.stderr, flush=True)
    bidx = build_index(base, excl)
    tidx = build_index(theirs)
    tmp = tempfile.mkdtemp(prefix='hoc_cls_')
    fo, fb, ft = (os.path.join(tmp, n) for n in ('ours', 'base', 'theirs'))
    rows = []
    mod = os.path.abspath(mod)
    files = []
    for dirpath, dirnames, filenames in os.walk(mod):
        if os.path.abspath(dirpath) == mod:
            # MOD の中身ではないもの (git の管理情報，作業用の文書と道具) は数えない
            dirnames[:] = [d for d in dirnames if d not in SKIP_TOP_DIRS]
            filenames = [f for f in filenames if f not in SKIP_TOP_FILES]
        for fn in filenames:
            files.append(os.path.join(dirpath, fn))
    files.sort()
    for n, full in enumerate(files, 1):
        if n % 500 == 0:
            print(f'  {n}/{len(files)}', file=sys.stderr, flush=True)
        relp = os.path.relpath(full, mod).replace(os.sep, '/')
        key = relp.lower()
        ext = os.path.splitext(key)[1]
        kind = 'text' if ext in TEXT_EXT else 'bin'
        size = os.path.getsize(full)
        bc, tc = bidx.get(key), tidx.get(key)
        row = dict(rel=relp, kind=kind, size=size, cat='own', eq_base='', base_src='', n_base=len(bc or ()),
                   eq_theirs='', theirs_src='', n_theirs=len(tc or ()), base_eq_theirs='',
                   mod_add='', mod_del='', van_add='', van_del='', conflicts='', merge_rc='', merged_eq='')
        if not bc and not tc:
            rows.append(row)
            continue
        mb = read_src(full)
        bdata = tdata = None
        if bc:
            row['eq_base'], row['base_src'], bdata = pick(mb, bc, ext)
        if tc:
            row['eq_theirs'], row['theirs_src'], tdata = pick(mb, tc, ext)
        if bc and tc:
            row['base_eq_theirs'] = eq_level(bdata, tdata, ext)
        same_base = bool(bc) and row['eq_base'] != 'diff'
        van_same = bool(bc and tc) and row['base_eq_theirs'] != 'diff'
        if not bc:
            row['cat'] = 'D'
        elif same_base:
            row['cat'] = 'B2' if not tc else ('B1u' if van_same else 'B1c')
        else:
            row['cat'] = 'C3' if not tc else ('C1' if van_same else 'C2')
        if kind == 'text' and bc and not same_base:
            with open(fo, 'wb') as f:
                f.write(norm(mb))
            with open(fb, 'wb') as f:
                f.write(norm(bdata))
            row['mod_add'], row['mod_del'] = numstat(fb, fo)
            if tc and not van_same:
                with open(ft, 'wb') as f:
                    f.write(norm(tdata))
                row['van_add'], row['van_del'] = numstat(fb, ft)
                rc, conf, merged = merge(fo, fb, ft)
                row['merge_rc'], row['conflicts'] = rc, conf
                if conf == 0 and rc == 0:
                    row['merged_eq'] = 'theirs' if merged == norm(tdata) else ('ours' if merged == norm(mb) else '')
        elif kind == 'text' and not bc and tc and row['eq_theirs'] == 'diff':
            with open(fo, 'wb') as f:
                f.write(norm(mb))
            with open(ft, 'wb') as f:
                f.write(norm(tdata))
            row['mod_add'], row['mod_del'] = numstat(ft, fo)
        rows.append(row)
    shutil.rmtree(tmp, ignore_errors=True)

    cols = ['rel', 'kind', 'size', 'cat', 'eq_base', 'base_src', 'n_base', 'eq_theirs', 'theirs_src', 'n_theirs',
            'base_eq_theirs', 'mod_add', 'mod_del', 'van_add', 'van_del', 'conflicts', 'merge_rc', 'merged_eq']
    with open(os.path.join(out, 'classify.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(cols) + '\n')
        for r in rows:
            f.write('\t'.join(str(r[c]) for c in cols) + '\n')

    def show(title, counter, top=None):
        print(f'\n== {title} ==')
        items = sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
        for k, v in (items[:top] if top else items):
            print(f'  {v:6d}  {k}')

    print(f'MOD のファイル {len(rows)} 本')
    c = collections.Counter()
    sz = collections.Counter()
    for r in rows:
        c[(r['cat'], r['kind'])] += 1
        sz[r['cat']] += r['size']
    print('\n== 仕分け (本数) ==')
    for cat in ('own', 'B1u', 'B1c', 'B2', 'C1', 'C2', 'C3', 'D'):
        t, b = c[(cat, 'text')], c[(cat, 'bin')]
        print(f'  {cat:4s} text {t:5d}  bin {b:5d}  計 {t + b:5d}  {sz[cat] / 1048576:8.1f} MB')
    show('base との一致の程度 (上書きのみ)', collections.Counter(r['eq_base'] for r in rows if r['eq_base']))
    show('バニラが base から変えたか (base_eq_theirs)', collections.Counter(r['base_eq_theirs'] for r in rows if r['base_eq_theirs']))
    show('出どころ (base)', collections.Counter(r['base_src'] for r in rows if r['base_src']))
    show('出どころ (theirs)', collections.Counter(r['theirs_src'] for r in rows if r['theirs_src']))
    print(f"\n候補が複数あった: base {sum(1 for r in rows if r['n_base'] > 1)} 本 / theirs {sum(1 for r in rows if r['n_theirs'] > 1)} 本")

    def top2(rel):
        p = rel.split('/')
        return '/'.join(p[:2]) if len(p) > 2 else (p[0] if len(p) > 1 else '(直下)')

    for cat in ('B1u', 'B1c', 'B2', 'C1', 'C2', 'C3', 'D'):
        show(f'{cat} のフォルダ別', collections.Counter(top2(r['rel']) for r in rows if r['cat'] == cat), 25)

    c2 = [r for r in rows if r['cat'] == 'C2' and r['kind'] == 'text']
    clean = [r for r in c2 if r['conflicts'] == 0 and r['merge_rc'] == 0]
    confl = [r for r in c2 if r['conflicts'] != 0 or r['merge_rc'] != 0]
    print(f'\n== C2 (テキスト) の 3 者マージ試行 ==')
    print(f'  対象 {len(c2)} 本 / 衝突なし {len(clean)} 本 / 衝突あり {len(confl)} 本 / 衝突箇所の合計 {sum(r["conflicts"] for r in confl)}')
    print(f'  衝突なしのうち 結果がバニラ現行と同じ {sum(1 for r in clean if r["merged_eq"] == "theirs")} 本')
    show('衝突ありのフォルダ別 (本数)', collections.Counter(top2(r['rel']) for r in confl), 25)
    cc = collections.Counter()
    for r in confl:
        cc[top2(r['rel'])] += r['conflicts']
    show('衝突ありのフォルダ別 (衝突箇所)', cc, 25)
    print('\n== 衝突の多いファイル 上位 25 ==')
    for r in sorted(confl, key=lambda r: -r['conflicts'])[:25]:
        print(f"  {r['conflicts']:5d}  MOD +{r['mod_add']}/-{r['mod_del']}  バニラ +{r['van_add']}/-{r['van_del']}  {r['rel']}")
    ch = [r for r in rows if r['cat'] in ('C1', 'C2', 'C3') and r['kind'] == 'text' and r['mod_add'] != '']
    print(f"\n== MOD の改変量 (base 比，テキスト {len(ch)} 本) ==")
    print(f"  追加 {sum(max(r['mod_add'], 0) for r in ch)} 行 / 削除 {sum(max(r['mod_del'], 0) for r in ch)} 行")
    for cat in ('C1', 'C2', 'C3'):
        s = [r for r in ch if r['cat'] == cat]
        print(f"  {cat}: {len(s)} 本  追加 {sum(max(r['mod_add'], 0) for r in s)} / 削除 {sum(max(r['mod_del'], 0) for r in s)}")


if __name__ == '__main__':
    main()
