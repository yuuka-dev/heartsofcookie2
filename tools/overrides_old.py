# -*- coding: utf-8 -*-
"""衝突する上書きを，古い版のバニラと突き合わせる．読み取り専用で，MOD のファイルは書き換えない．

MOD のファイルが基準バニラより古い版を元にしていると，バニラが「古い版 → 基準」で変えた所が，
3 者を比べたときに「MOD が元に戻した」ように見える．そこをバニラが「基準 → 現行」でも変えていると，衝突になる．
MOD が書いたのではなく古い版のバニラの写しである所を見分ければ，こうした見かけの衝突を除ける．

ファイルごとに，次を調べる (比べる前に，改行コード・行末の空白・末尾の空行・BOM の違いは消す)．
  1. 古い版のどれかと中身が同じか (コメントの違いも除く)．同じなら，MOD は直していない．
  2. 基準から MOD への差分を箇所 (hunk) に分け，箇所ごとに「古い版の写しか」を判定する．
     写しとするのは，次の 2 つがどちらも成り立つ箇所．
       a. MOD 側の行が，前後 1 行を含めて，ある古い版と 1 行も違わない (行の過不足も無い)．
          基準にあって MOD に無い行は，古い版にも無ければ写し (バニラが後から足した行)．古い版がその場所に
          別の行を持っていれば，MOD が消した行として残す．削除の場所は，同じ行 (空行や閉じ括弧) をはさんで
          前後にずれて見えることがあるので，ずらせる範囲どうしが重なれば同じ場所とみなす．
       b. その箇所の違いが，その版から基準までにバニラが変えた所の裏返しになっている．
          基準側の行は，バニラがその間に足したか変えた行で，MOD 側の行 (に当たるその版の行) は，バニラがその間に
          消したか変えた行である (空行と括弧だけの行は見ない)．古い版にもある行を MOD が消していると，
          a の差分では離れた箇所に出て見逃すことがあるが，b では「バニラが足した行ではない」と分かる．
     迷うときは「MOD が書いた」に倒す (MOD の変更を黙って落とさないため)．
  3. 写しの箇所を基準の内容に戻した MOD (= MOD が書いた変更だけを基準に当てたもの) を作り，
     基準・現行と 3 者マージして，残る衝突箇所を数える．衝突なしで通ったら，merge_overrides.py と同じ検査
     (括弧の数と構造) にかける．
  4. 3 で作った「戻した MOD」そのものが構造として崩れていないかを検査する (revert_problems)．
     箇所ごとに判定するので，組になっている変更の片方だけが写しになると崩れる．たとえば同じ行を MOD と
     バニラが別々の場所に置いていると，バニラの場所 (MOD には行が無い．古い版にも無ければ，写しとして
     基準に戻る) と MOD の場所 (MOD の変更として残る) の両方に同じ行が入る．
     崩れたファイルの衝突箇所の数は目安で，衝突なしで通っても，そのままは使えない．
  参考として，MOD のファイルに最も近い版 (行の集合の違いが最も小さい版) と，その版を丸ごと基準に
  替えたときの衝突箇所の数も出す．

区分 (kind):
  stale   : ファイル全体が古い版のどれかと同じ (MOD は直していない．取り込むと現行バニラそのものになる)
  vanilla : 基準と違う箇所が，すべて古い版の写し (複数の版が混ざっているだけで，MOD が書いた所は無い)
  clean   : 写しの箇所を除くと，衝突なしで取り込める
  fewer   : 写しの箇所を除くと，衝突が減る (残る)
  same    : 写しの箇所を除いても，衝突の数は変わらない
  more    : 写しの箇所を除くと，衝突の数が増える (1 つの衝突が 2 つに分かれた)
  none    : 古い版に同じパスのファイルが無い (判定できない)

使い方:
  python -I tools/overrides_old.py <MOD> <BASE> <THEIRS> <仕分け TSV> --old <古い版> ...
      [--bucket 2c] [--ours-rev <git の版>] [--exclude <パスの前方一致>] [--only <パスの前方一致>]
      [--report <TSV>] [--detail <テキスト>] [--out-dir <下見用の出力先>]

--out-dir を付けると，clean のうち検査をすべて通ったファイルの取り込み結果を，そのフォルダに書き出す
(MOD には書かない．改行コードは LF にそろえた下見用のもの)．
--detail は，検査で見つかった問題の中身を書き出す先．
--ours-rev を付けると，MOD のファイルを作業ツリーではなく git の版から読む．
"""
import argparse
import bisect
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import classify_overrides as co  # noqa: E402
import merge_overrides as mo  # noqa: E402

KINDS = (('stale', 'ファイル全体が古い版と同じ (MOD は直していない)'),
         ('vanilla', '基準と違う箇所が，すべて古い版の写し (MOD が書いた所は無い)'),
         ('clean', '写しの箇所を除くと，衝突なし'),
         ('fewer', '写しの箇所を除くと，衝突が減る'),
         ('same', '写しの箇所を除いても，衝突の数は同じ'),
         ('more', '写しの箇所を除くと，衝突の数が増える'),
         ('none', '古い版に同じパスのファイルが無い'))
# hunks は基準から MOD への差分の箇所の数，stale_hunks はそのうち古い版の写しの数，stale_by は写しの元の版ごとの数．
# conf_base は基準で取り込んだときの衝突箇所，conf_near は最も近い版を基準に替えたとき，conf_after は写しを除いたとき．
# merged は衝突なしで通ったときの結果 (LF にそろえたもの)．problems は括弧と構造の検査で見つかった問題，
# dup は双方が同じ行を足して二重になった行，dists は版ごとの違いの大きさ，
# broken は写しを基準に戻した MOD そのものの崩れ (revert_problems)
Rec = collections.namedtuple('Rec', 'kind nearest eq dist_base dist_near conf_base conf_near hunks stale_hunks conf_after '
                                    'merged problems dup dists stale_by broken')
DETAIL_MAX = 30                                            # --detail に書く，1 本あたりの行数の上限


def body_lines(raw):
    """比べるための行．BOM を外し，改行コードをそろえ，行の前後の空白を落とす．空行は入れない．"""
    body = mo.to_lf(mo.split_bom(raw)[1])
    return [s for s in (ln.strip() for ln in body.split(b'\n')) if s]


def distance(a, b):
    """行の多重集合の違いの大きさ (片方にしか無い行の数の合計)．行の並びは見ない．"""
    ca, cb = collections.Counter(a), collections.Counter(b)
    return sum((ca - cb).values()) + sum((cb - ca).values())


def nearest(ours, cands):
    """cands [(名前, 中身)] のうち，ours に最も近いもの．(名前, 違いの大きさ, {名前: 違いの大きさ})．

    違いの大きさが同じなら，先に並んでいるものを選ぶ．
    """
    lines = body_lines(ours)
    dists = {name: distance(lines, body_lines(raw)) for name, raw in cands}
    name = min(dists, key=lambda n: dists[n])            # min は同じ値なら先のものを返す．辞書は入れた順
    return name, dists[name], dists


def normal(raw):
    """マージと差分にかける形．BOM を外し，改行を LF にし，行末の空白と末尾の空行を消す．"""
    return mo.prepare(mo.split_bom(raw)[1], 'ws')


def lines_of(text):
    """normal() の形の中身を，行のリストにする (改行は含まない)．"""
    return text.split(b'\n')[:-1] if text.endswith(b'\n') else text.split(b'\n')


def text_of(lines):
    return b'\n'.join(lines) + b'\n'


def slide_span(lines, hunks, k):
    """行の削除だけの箇所 hunks[k] が，同じ差分のままずらせる行数．(前へ, 後ろへ)

    lines は消される側 (差分の左側) の行，hunks はその差分の全部の箇所．
    消す行のまとまりの直前の行が，まとまりの最後の行と同じなら，1 行前へずらしても同じ差分になる (後ろも同様)．
    空行や閉じ括弧のような同じ行が並ぶ所で起きる．隣の箇所は越えない．
    """
    a, b, _, _ = hunks[k]
    lo = 0                                                 # 前の箇所が使った最後の行
    if k:
        pa, pb, _, _ = hunks[k - 1]
        lo = pa + pb - 1 if pb else pa
    hi = len(lines) + 1                                    # 次の箇所が使う最初の行
    if k + 1 < len(hunks):
        na, nb, _, _ = hunks[k + 1]
        hi = na if nb else na + 1
    up = 0
    while a - 1 - up > lo and lines[a - 2 - up] == lines[a + b - 2 - up]:
        up += 1
    down = 0
    while a + b + down < hi and lines[a + b - 1 + down] == lines[a - 1 + down]:
        down += 1
    return up, down


def marks(merger, old, ours):
    """古い版 old から ours への差分を，ours の側の印にする．

    (変わった行の集合, 行が消えた継ぎ目の集合, 継ぎ目の範囲のリスト, ours の行番号を old の行番号に直す表)

    行は 1 始まり．継ぎ目 g は，ours の g 行目と g+1 行目の間 (0 は先頭の前)．
    置き換えで行が減った所は，消えた行もその箇所の中にあるので，変わった行として止まる．
    継ぎ目の範囲 (最小, 最大) は，行が消えた継ぎ目ごとに，同じ差分のままずらせる範囲 (slide_span)．
    表は shifts_of() のもので，old_line() に渡す．
    """
    changed, gaps, spans = set(), set(), []
    old_lines = lines_of(old)
    hunks = merger.diff_hunks(old, ours)
    for k, (_, _, c, d) in enumerate(hunks):
        if d:
            changed.update(range(c, c + d))
        else:
            gaps.add(c)
            up, down = slide_span(old_lines, hunks, k)
            spans.append((c - up, c + down))
    return changed, gaps, spans, shifts_of(hunks)


def shifts_of(hunks):
    """差分の箇所から，右側の行番号を左側の行番号に直すための表．[(その箇所が使う右側の最後の行, 行番号の差)]"""
    out = []
    for a, b, c, d in hunks:
        end = c + d - 1 if d else c
        out.append((end, end - (a + b - 1 if b else a)))
    return out


def old_line(shifts, i):
    """差分で変わっていない右側の i 行目が，左側の何行目か．shifts は shifts_of() の表．"""
    k = bisect.bisect_left(shifts, (i,))                  # i 行目より前で終わる箇所の数
    return i - (shifts[k - 1][1] if k else 0)


def vanilla_marks(merger, old, base):
    """古い版 old から基準 base への差分 (= その間にバニラが変えた所) の印．

    (old の側で，バニラが消したか変えた行の集合, base の側で，バニラが足したか変えた行の集合)
    """
    gone, came = set(), set()
    for a, b, c, d in merger.diff_hunks(old, base):
        gone.update(range(a, a + b))
        came.update(range(c, c + d))
    return gone, came


def weak(line):
    """場所の手がかりにならない行か (空行と，括弧だけの行)．同じ行がどこにでもあり，差分の対応づけが動きやすい．"""
    return line.strip() in (b'', b'{', b'}')


def all_marked(lines, first, count, marked, slide=(0, 0)):
    """lines の first 行目からの count 行のうち，意味のある行 (weak でない行) が，すべて marked に入っているか．

    slide (前へ, 後ろへ) の行数までまとまりをずらして，どこかで成り立てばよい (同じ差分が，ずれて出ることがあるため)．
    """
    for s in range(-slide[0], slide[1] + 1):
        lo = first + s
        if lo < 1 or lo + count - 1 > len(lines):
            continue
        if all(i in marked or weak(lines[i - 1]) for i in range(lo, lo + count)):
            return True
    return False


def mirrored(hunk, base_lines, old_lines, gone, came, shifts, slide=(0, 0)):
    """基準から MOD への差分の 1 箇所が，その版から基準までのバニラの変更の裏返しになっているか．

    写しなら，基準側の行はバニラが足したか変えた行 (came) で，MOD 側の行に当たるその版の行は，バニラが消したか
    変えた行 (gone) である．そうでなければ，その版にもある行を MOD が消したか，並べ替えている．
    MOD 側の行がその版との差分で変わっていないこと (verbatim) は，先に確かめておく (shifts で行番号を直すため)．
    slide は，行の削除だけ・追加だけの箇所を，同じ差分のままずらせる行数．
    """
    a, b, c, d = hunk
    if b and not all_marked(base_lines, a, b, came, (0, 0) if d else slide):
        return False
    if d and not all_marked(old_lines, old_line(shifts, c), d, gone, (0, 0) if b else slide):
        return False
    return True


def verbatim(hunk, n, changed, gaps, spans=(), own=(0, 0)):
    """基準から MOD への差分の 1 箇所について，MOD 側が，前後 1 行を含めて，その版の写しか．

    changed・gaps・spans は，その版から MOD への差分の印 (marks)．n は MOD の行数．
    own は，この箇所が行の削除だけのときに，同じ差分のままずらせる行数 (slide_span)．
    前後の行まで見るのは，隣の置き換えに行の削除が吸収されていると，見分けられないため．
    """
    _, _, c, d = hunk
    if d:
        first, last = c, c + d - 1                         # MOD 側の行の範囲
        if any(i in changed for i in range(max(1, first - 1), min(n, last + 1) + 1)):
            return False
        return not any(g in gaps for g in range(first - 1, last + 1))
    # MOD 側に行が無い箇所．その版も同じ継ぎ目で行を持っていれば，MOD が消したことになる．
    # 継ぎ目の位置は差分の出方で前後するので，ずらせる範囲どうしが重なるかで見る
    lo, hi = c - own[0], c + own[1]
    if any(i in changed for i in range(max(1, lo), min(n, hi + 1) + 1)):
        return False
    return not any(s_lo <= hi and lo <= s_hi for s_lo, s_hi in spans)


def stale_flags(merger, ours, hunks, olds, base):
    """基準から MOD への差分の箇所ごとに，写しの元の版の名前 (写しでなければ None)．

    ours・base・olds [(名前, 中身)] は normal() の形．olds は新しい版が先で，同じ内容の版が複数あれば新しいほうの名前になる．
    写しとするのは，MOD 側がその版と同じ (verbatim) で，かつバニラの変更の裏返し (mirrored) になっている箇所．
    """
    flags = [None] * len(hunks)
    ours_lines, base_lines = lines_of(ours), lines_of(base)
    n = len(ours_lines)
    swapped = [(c, d, a, b) for a, b, c, d in hunks]
    slide = []                                             # 行の削除だけ・追加だけの箇所を，同じ差分のままずらせる行数
    for k, (_, b, _, d) in enumerate(hunks):
        if not d:
            slide.append(slide_span(base_lines, hunks, k))
        elif not b:
            up, down = slide_span(ours_lines, swapped, k)
            slide.append((min(up, 1), min(down, 1)))       # その版と同じだと確かめるのは，前後 1 行まで
        else:
            slide.append((0, 0))
    for name, old in olds:
        if all(flags):
            break
        changed, gaps, spans, shifts = marks(merger, old, ours)
        old_lines, vanilla = lines_of(old), None
        for i, h in enumerate(hunks):
            if flags[i] is not None or not verbatim(h, n, changed, gaps, spans, slide[i]):
                continue
            if vanilla is None:
                vanilla = vanilla_marks(merger, old, base)
            if mirrored(h, base_lines, old_lines, *vanilla, shifts, slide[i]):
                flags[i] = name
    return flags


def revert(ours, base, hunks, flags):
    """印の付いた箇所だけを基準の内容に戻した MOD．ours と base は行のリスト，hunks は基準から MOD への差分．"""
    out, nxt = [], 1                                       # nxt は，次に写す MOD の行 (1 始まり)
    for (a, b, c, d), flag in zip(hunks, flags):
        start = c if d else c + 1
        out += ours[nxt - 1:start - 1]
        out += base[a - 1:a - 1 + b] if flag else ours[start - 1:start - 1 + d]
        nxt = start + d
    return out + ours[nxt - 1:]


def revert_problems(base, ours, reverted, ext):
    """写しを基準に戻した MOD (reverted) が，構造として崩れていないか．問題の説明のリスト．空なら問題なし．

    戻した結果は，箇所ごとに基準か MOD (ours) のどちらかの内容である．崩れていなければ，
      - 括弧の差し引きは，基準か MOD のどちらかと同じになる
      - 末端の値 (どの階層の key = value か) の数は，基準の数と MOD の数の間に収まる
    """
    if ext not in mo.SCRIPT_EXT:
        return []
    problems = []
    bb, bo, br = (mo.brace_balance(x) for x in (base, ours, reverted))
    if br not in (bb, bo):
        problems.append(f'括弧の数が変わる (基準 {bb} / MOD {bo} / 戻した後 {br})')
    trees = [mo.parse_tree(x) for x in (base, ours, reverted)]
    repeated = set()
    for tr in trees:
        mo.repeated_block_keys(tr, repeated)
    (lb, _), (lo, _), (lr, _) = (mo.flatten(tr, repeated) for tr in trees)
    for p in sorted(set(lb) | set(lo) | set(lr)):
        b, o, r = lb.get(p, 0), lo.get(p, 0), lr.get(p, 0)
        if not min(b, o) <= r <= max(b, o):
            where = b'/'.join(p).decode('utf-8', 'replace')
            problems.append(f'{"余分" if r > max(b, o) else "不足"}: {where} (基準 {b} / MOD {o} / 戻した後 {r})')
    return problems


def check(base, ours, theirs, merged, ext):
    """衝突なしで通った結果の検査 (merge_overrides.py と同じ)．(問題の説明のリスト, 二重になった行のリスト)"""
    problems = []
    if ext in mo.SCRIPT_EXT:
        bb, bo, bt, bm = (mo.brace_balance(x) for x in (base, ours, theirs, merged))
        if bm != bo + bt - bb:
            problems.append(f'括弧の数が合わない (基準 {bb} / MOD {bo} / 現行 {bt} / 結果 {bm})')
        problems += mo.semantic_check(base, ours, theirs, merged)
    return problems, mo.duplicated_by_merge(base, ours, theirs, merged)


def survey(merger, ours, base, theirs, olds, ext, base_name):
    """1 本を調べる．olds は古い版 [(名前, 中身)] で，新しい版が先．"""
    o, b, t = normal(ours), normal(base), normal(theirs)
    conf_base, _ = merger.run(o, b, t)
    name, d_near, dists = nearest(ours, [(base_name, base)] + list(olds))
    d_base = dists[base_name]
    hunks = merger.diff_hunks(b, o)
    for vname, vraw in olds:                               # 中身が同じ古い版があれば，MOD は直していない
        level = co.eq_level(ours, vraw, ext)
        if level != 'diff':
            return Rec('stale', vname, level, d_base, dists[vname], conf_base, 0, len(hunks), len(hunks), 0, t, [], [],
                       dists, collections.Counter({vname: len(hunks)}), [])
    olds_n = [(vname, normal(vraw)) for vname, vraw in olds]
    conf_near = conf_base if name == base_name else merger.run(o, dict(olds_n)[name], t)[0]
    flags = stale_flags(merger, o, hunks, olds_n, b)
    stale_by = collections.Counter(f for f in flags if f)
    n_stale = sum(stale_by.values())
    o2 = text_of(revert(lines_of(o), lines_of(b), hunks, flags))     # MOD が書いた変更だけを，基準に当てたもの
    conf_after, merged = merger.run(o2, b, t)
    # 全部戻した (= 基準そのもの) か，1 つも戻していない (= MOD そのもの) なら，崩れようがない
    broken = revert_problems(b, o, o2, ext) if 0 < n_stale < len(hunks) else []
    problems, dup = [], []
    if not olds:
        kind = 'none'
    elif hunks and n_stale == len(hunks):
        kind = 'vanilla'
    elif conf_after == 0:
        kind = 'clean'
        problems, dup = check(b, o2, t, merged, ext)
    else:
        kind = 'fewer' if conf_after < conf_base else 'same' if conf_after == conf_base else 'more'
    return Rec(kind, name, 'diff', d_base, d_near, conf_base, conf_near, len(hunks), n_stale, conf_after,
               merged if conf_after == 0 else None, problems, dup, dists, stale_by, broken)


def version_key(root):
    """フォルダ名の数字の並び (1.11.13 -> [1, 11, 13])．"""
    return [int(x) for x in re.findall(r'\d+', os.path.basename(os.path.normpath(root)))]


def find_file(root, src, rel):
    """版のフォルダの中の実体．仕分けの出どころ (root / dlc/...) を先に見て，無ければ直下を見る．無ければ None．"""
    for s in dict.fromkeys((src, 'root')):
        p = mo.source_path(root, s, rel) if s else None
        if p and os.path.isfile(p):
            return p
    return None


def top2(rel):
    parts = rel.split('/')
    return '/'.join(parts[:2]) if len(parts) > 2 else parts[0]


# ---------------------------------------------------------------- 実行

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mod')
    ap.add_argument('base')
    ap.add_argument('theirs')
    ap.add_argument('tsv')
    ap.add_argument('--bucket', default='2c')
    ap.add_argument('--old', action='append', default=[], metavar='ROOT')
    ap.add_argument('--ours-rev', metavar='REV')
    ap.add_argument('--exclude', action='append', default=[], metavar='PREFIX')
    ap.add_argument('--only')
    ap.add_argument('--report')
    ap.add_argument('--detail')
    ap.add_argument('--out-dir')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    base_name = os.path.basename(os.path.normpath(a.base))
    old_roots = sorted(a.old, key=version_key, reverse=True)          # 新しい版が先
    old_names = [os.path.basename(os.path.normpath(r)) for r in old_roots]
    rows = []
    with open(a.tsv, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['bucket'].startswith(a.bucket) or r['kind'] != 'text':
                continue
            if any(r['rel'].startswith(x) for x in a.exclude) or (a.only and not r['rel'].startswith(a.only)):
                continue
            rows.append(r)

    cols = ['rel', 'folder', 'versions', 'kind', 'nearest', 'eq', 'dist_base', 'dist_near', 'conf_base', 'conf_near',
            'hunks', 'stale_hunks', 'conf_after', 'stale_by', 'problems', 'dup', 'broken', 'result', 'note']
    out_rows, details = [], []
    stat = collections.Counter()
    by_folder = collections.defaultdict(collections.Counter)
    conf_folder = collections.defaultdict(collections.Counter)
    by_version = collections.Counter()
    stale_by = collections.Counter()
    broken_by = collections.Counter()
    total = collections.Counter()
    m = mo.Merger()
    try:
        for r in rows:
            rel = r['rel']
            ext = os.path.splitext(rel.lower())[1]
            rec = dict.fromkeys(cols, '')
            rec.update(rel=rel, folder=top2(rel))
            out_rows.append(rec)
            bp, tp = find_file(a.base, r['base_src'], rel), find_file(a.theirs, r['theirs_src'], rel)
            if a.ours_rev:
                ours = mo.git_show(a.mod, a.ours_rev, rel)
            else:
                mp = os.path.join(a.mod, rel.replace('/', os.sep))
                ours = mo.read(mp) if os.path.isfile(mp) else None
            if ours is None or bp is None or tp is None:
                rec['note'] = '実体が見つからない'
                stat['(見つからない)'] += 1
                continue
            olds = []
            for root, name in zip(old_roots, old_names):
                p = find_file(root, r['base_src'], rel)
                if p:
                    olds.append((name, mo.read(p)))
            theirs = mo.read(tp)
            res = survey(m, ours, mo.read(bp), theirs, olds, ext, base_name)
            rec.update(versions=len(olds), kind=res.kind, nearest=res.nearest, eq=res.eq, dist_base=res.dist_base,
                       dist_near=res.dist_near, conf_base=res.conf_base, conf_near=res.conf_near, hunks=res.hunks,
                       stale_hunks=res.stale_hunks, conf_after=res.conf_after, problems=len(res.problems), dup=len(res.dup),
                       broken=len(res.broken),
                       stale_by=' '.join(f'{n}:{res.stale_by[n]}' for n in old_names if res.stale_by[n]))
            if res.merged is not None and res.merged == normal(theirs):
                rec['result'] = 'theirs'                     # 取り込むと，現行バニラと同じ中身になる
            stat[res.kind] += 1
            by_folder[rec['folder']][res.kind] += 1
            by_version[res.nearest] += 1
            stale_by.update(res.stale_by)
            for k, v in (('base', res.conf_base), ('near', res.conf_near), ('after', res.conf_after),
                         ('hunks', res.hunks), ('stale', res.stale_hunks)):
                total[k] += max(v, 0)
                conf_folder[rec['folder']][k] += max(v, 0)
            if res.broken:
                broken_by[res.kind] += 1
            if res.problems or res.broken:
                details.append((rel, res.kind, res.problems, res.broken))
            if res.kind == 'clean':
                passed = not res.problems and not res.broken
                stat['clean のうち，検査で問題なし' if passed else 'clean のうち，検査で問題あり'] += 1
                if a.out_dir and passed:
                    op = os.path.join(a.out_dir, rel.replace('/', os.sep))
                    os.makedirs(os.path.dirname(op), exist_ok=True)
                    with open(op, 'wb') as f:
                        f.write(res.merged)
    finally:
        m.close()

    if a.report:
        with open(a.report, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\t'.join(cols) + '\n')
            for rec in out_rows:
                f.write('\t'.join(str(rec[c]) for c in cols) + '\n')
    if a.detail:
        with open(a.detail, 'w', encoding='utf-8', newline='\n') as f:
            for rel, kind, problems, broken in details:
                f.write(f'## {rel} [{kind}]\n')
                for title, items in (('取り込み結果の検査', problems), ('写しを基準に戻した結果の検査', broken)):
                    if items:
                        f.write(f'  {title}: {len(items)} 件\n')
                        for p in items[:DETAIL_MAX]:
                            f.write('    ' + p + '\n')
                        if len(items) > DETAIL_MAX:
                            f.write(f'    ... ほか {len(items) - DETAIL_MAX} 件\n')
                f.write('\n')

    src = f'，MOD の元は {a.ours_rev}' if a.ours_rev else ''
    print(f'対象 {len(rows)} 本 (読み取りのみ){src}')
    print(f'基準 {base_name} / 古い版: {", ".join(old_names) or "(なし)"}')
    print('区分:')
    for kind, text in KINDS:
        print(f'  {stat[kind]:5d}  {kind:7s}  {text}')
    for k in sorted(k for k in stat if k not in dict(KINDS)):
        print(f'  {stat[k]:5d}  {k}')
    print(f'基準から MOD への差分: {total["hunks"]} 箇所．うち古い版の写し {total["stale"]} 箇所')
    print('写しの元の版 (箇所．同じ内容の版が複数あれば新しいほう): '
          + (', '.join(f'{n} {stale_by[n]}' for n in old_names if stale_by[n]) or '(なし)'))
    print(f'衝突箇所の合計: 基準のとき {total["base"]} / 最も近い版を基準に替えたとき {total["near"]} / 写しを除いたとき {total["after"]}')
    print(f'写しを基準に戻すと構造が崩れるファイル: {sum(broken_by.values())} 本'
          + (' (' + ', '.join(f'{k} {broken_by[k]}' for k, _ in KINDS if broken_by[k]) + ')' if broken_by else ''))
    print('最も近い版 (本数): ' + ', '.join(f'{n} {by_version[n]}' for n in [base_name] + old_names if by_version[n]))
    print('フォルダ別: 本数 (' + ' / '.join(k for k, _ in KINDS) + ')，衝突箇所 基準 -> 写しを除いたとき')
    for folder, c in sorted(by_folder.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])):
        cf = conf_folder[folder]
        print(f'  {sum(c.values()):5d}  {folder}: ' + ' / '.join(str(c[k]) for k, _ in KINDS) + f'，{cf["base"]} -> {cf["after"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
