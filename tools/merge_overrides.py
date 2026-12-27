# -*- coding: utf-8 -*-
"""仕分け済みの上書きファイルに，現行バニラの変更を 3 者マージで取り込む．

  ours   = MOD のファイル
  base   = 基準バニラ (MOD の元になった版)
  theirs = 現行バニラ

使い方:
  python -I tools/merge_overrides.py <MOD> <BASE> <THEIRS> <TSV> <bucket の先頭>
         [--apply] [--report <出力 TSV>] [--only <パスの前方一致>] [--skip-file <除外するパスの一覧>]
         [--out-dir <下見用の出力先>] [--detail <問題の全文の出力先>]
         [--accept-file <目で確認したパスの一覧>] [--verify-against <git の版>]

--apply を付けないと何も書き換えない (試算だけ)．--out-dir を付けると，結果を別フォルダに書き出して下見できる．

マージは次の順に試し，最初に衝突なしで通ったものを採る．
  eol : 改行コードの違いを無視してマージする
  ws  : さらに行末の空白と末尾の空行の違いを無視してマージする
どちらも，マージで変わらなかった MOD の行は 1 バイトも変えずに残す (改行コードと行末の空白を含む)．
バニラから入ってきた行には，MOD 側で多い方の改行コードを付ける．BOM の有無は MOD 側に合わせる．

マージ結果は，括弧の数と構造 (末端の値がどの階層にいくつあるか) を検査する．
検査に引っかかったファイルは書き換えない．中身を目で確かめて正しければ --accept-file に書く．
--verify-against を付けると，マージはせず，いまの MOD のファイルを「結果」として同じ検査にかける．
手で直したファイルの確認に使う (例: --verify-against v2.7.0)．
"""
import argparse
import collections
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile

GIT = shutil.which('git') or r'C:\Program Files\Git\cmd\git.exe'
BOM = b'\xef\xbb\xbf'
SCRIPT_EXT = {'.txt', '.gui', '.gfx', '.asset'}
TOK = re.compile(rb'"[^"\n]*"|[{}]|[<>=!]+|[^\s{}=<>!"]+')
MODES = ('eol', 'ws')


def split_bom(b):
    """(BOM があるか, BOM を外した中身)"""
    return (True, b[3:]) if b.startswith(BOM) else (False, b)


def eol_counts(b):
    """(CRLF の数, LF だけの数, CR だけの数)"""
    crlf = b.count(b'\r\n')
    return crlf, b.count(b'\n') - crlf, b.count(b'\r') - crlf


def dominant_eol(b):
    """多い方の改行コード．改行が無いか同数なら CRLF (バニラの既定)．"""
    crlf, lf, _ = eol_counts(b)
    return b'\n' if lf > crlf else b'\r\n'


def to_lf(b):
    return b.replace(b'\r\n', b'\n').replace(b'\r', b'\n')


def from_lf(b, eol):
    return b if eol == b'\n' else b.replace(b'\n', eol)


def strip_ws(b_lf):
    """行末の空白を消し，末尾の空行を 1 つの改行にそろえる (LF 前提)．"""
    lines = [ln.rstrip(b' \t') for ln in b_lf.split(b'\n')]
    while lines and lines[-1] == b'':
        lines.pop()
    return b'\n'.join(lines) + b'\n'


def prepare(body, mode):
    """マージにかける形へ変換する．body は BOM を外した中身．"""
    if mode == 'eol':
        return to_lf(body)
    return strip_ws(to_lf(body))


LINE_RE = re.compile(rb'[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+')
HUNK_RE = re.compile(rb'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def split_keep(body):
    """行に分ける．各行は自分の改行コードを含む (最後の行だけ，無いことがある)．"""
    return LINE_RE.findall(body)


def parse_hunks(diff_out):
    """git diff -U0 の出力から (旧の開始行, 旧の行数, 新の開始行, 新の行数) を取り出す．行番号は 1 始まり．"""
    hunks = []
    for ln in diff_out.split(b'\n'):
        m = HUNK_RE.match(ln)
        if m:
            a, b, c, d = m.groups()
            hunks.append((int(a), 1 if b is None else int(b), int(c), 1 if d is None else int(d)))
    return hunks


def rebuild(orig_lines, merged_lines, hunks, eol, ends_nl):
    """マージ結果を，変わらなかった行は元の行 (orig_lines) のまま，変わった行は merged_lines + eol で組み立てる．

    hunks は「正規化した MOD」から「マージ結果」への差分．orig_lines は正規化前の MOD の行で，
    正規化した MOD の行と 1 対 1 に対応していること．
    """
    out = []
    oi = 0
    for a, b, c, d in hunks:
        start = a - 1 if b > 0 else a      # 行数 0 の hunk は「a 行目の後ろ」を指す
        out.extend(orig_lines[oi:start])
        out.extend(ln + eol for ln in merged_lines[c - 1:c - 1 + d])
        oi = start + b
    out.extend(orig_lines[oi:])
    # 途中に来た「改行なしの行」(元は最終行だった) には改行を付ける
    for i in range(len(out) - 1):
        if not out[i].endswith((b'\n', b'\r')):
            out[i] += eol
    if out:
        last = out[-1]
        has_nl = last.endswith((b'\n', b'\r'))
        if ends_nl and not has_nl:
            out[-1] = last + eol
        elif not ends_nl and has_nl:
            out[-1] = last.rstrip(b'\r\n')
    return b''.join(out)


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


def brace_balance(body):
    """コメントと文字列を除いた '{' の数 - '}' の数．"""
    n = 0
    for ln in to_lf(body).split(b'\n'):
        for t in TOK.findall(strip_comment(ln)):
            if t == b'{':
                n += 1
            elif t == b'}':
                n -= 1
    return n


def significant(line):
    """重複の検査に使う行か．括弧だけ，短い行，コメントは見ない．"""
    s = line.strip()
    if len(s) < 10 or s.startswith(b'#'):
        return None
    if not re.search(rb'[A-Za-z0-9_]{3,}', s):
        return None
    return s


def line_counts(body):
    c = collections.Counter()
    for ln in to_lf(body).split(b'\n'):
        s = significant(ln)
        if s:
            c[s] += 1
    return c


def added_lines(base, other):
    """base に対して other で増えた行 (検査対象になる行だけ) の集合．"""
    cb, co = line_counts(base), line_counts(other)
    return {ln for ln, n in co.items() if n > cb.get(ln, 0)}


def duplicated_by_merge(base, ours, theirs, merged):
    """MOD とバニラの両方が同じ行を足していて，マージ後にその行が増えているもの．

    同じ定義を双方が別の場所に足すと，衝突にならずに二重になる．その検出用．
    """
    both = added_lines(base, ours) & added_lines(base, theirs)
    if not both:
        return []
    co, ct, cm = line_counts(ours), line_counts(theirs), line_counts(merged)
    return sorted(ln for ln in both if cm.get(ln, 0) > max(co.get(ln, 0), ct.get(ln, 0)))


TYPED_BLOCKS = {b'rgb', b'hsv', b'hsv360'}
LABEL_KEYS = (b'id', b'name', b'idea_token', b'ideology', b'type')
# ゲームが大文字小文字を区別しないキーワード．バニラは if を IF に書き換えることがある
FOLD_KEYS = {b'if', b'else', b'else_if', b'limit', b'and', b'or', b'not'}


def is_op(tok):
    return tok is not None and tok[:1] in (b'=', b'<', b'>', b'!')


def code_tokens(body):
    out = []
    for ln in to_lf(body).split(b'\n'):
        out.extend(TOK.findall(strip_comment(ln)))
    return out


def parse_tree(body):
    """スクリプトを入れ子のリストに直す．

    要素は (key, op, value)．value はバイト列 (末端の値) かリスト (ブロック)．
    キーの無い値 (リストの要素) は (None, None, value)．括弧が合わない入力でも止まらない．
    """
    toks = code_tokens(body)
    n = len(toks)
    root = []
    stack = [root]
    i = 0
    while i < n:
        t = toks[i]
        if t == b'}':
            if len(stack) > 1:
                stack.pop()
            i += 1
            continue
        if t == b'{':
            child = []
            stack[-1].append((None, None, child))
            stack.append(child)
            i += 1
            continue
        nxt = toks[i + 1] if i + 1 < n else None
        if is_op(t) or not is_op(nxt):
            stack[-1].append((None, None, t))
            i += 1
            continue
        val = toks[i + 2] if i + 2 < n else None
        if val == b'{':
            child = []
            stack[-1].append((t, nxt, child))
            stack.append(child)
            i += 3
        elif val is not None and val.lower() in TYPED_BLOCKS and i + 3 < n and toks[i + 3] == b'{':
            # color = rgb { ... } のような型つきブロック
            child = []
            stack[-1].append((t + b'=' + val, nxt, child))
            stack.append(child)
            i += 4
        elif val is None or val == b'}' or is_op(val):
            stack[-1].append((t, nxt, b''))
            i += 2
        else:
            stack[-1].append((t, nxt, val))
            i += 3
    return root


def fold_key(k):
    """パスに使うブロックのキー．キーの無いブロックは '{}'．"""
    if k is None:
        return b'{}'
    low = k.lower()
    return low if low in FOLD_KEYS else k


def block_label(block):
    """ブロック直下の id / name などの値．同じキーのブロックが並ぶときの区別に使う．"""
    for want in LABEL_KEYS:
        for k, _, v in block:
            if k == want and not isinstance(v, list) and v not in (b'', b'-1'):
                return v
    return None


def repeated_block_keys(tree, out, path=()):
    """兄弟の中に同じキーのブロックが 2 つ以上あるものを，(ラベル抜きのパス..., key) で out に集める．"""
    count = collections.Counter(fold_key(k) for k, _, v in tree if isinstance(v, list))
    for k, c in count.items():
        if c >= 2:
            out.add(path + (k,))
    for k, _, v in tree:
        if isinstance(v, list):
            repeated_block_keys(v, out, path + (fold_key(k),))


def flatten(tree, repeated):
    """木を「階層のパス + 末端の値」の出現数に直す．

    戻り値は (leaves, keys)．
      leaves: (パス..., 'key=value') の出現数．リストの値は (パス..., 'value')．
      keys  : (パス..., 'key') の出現数 (値がブロックでない代入だけ)．同じキーの二重定義の検出用．
    repeated に入っているブロックだけ 'key[ラベル]' で区別する (focus = { id = X } など)．
    兄弟の中で 1 つしかないブロックにラベルを付けないのは，片方が name を変えただけで
    中身が全部ずれたように見えるのを避けるため．
    """
    leaves = collections.Counter()
    keys = collections.Counter()

    def walk(node, plain, labelled):
        for k, op, v in node:
            if isinstance(v, list):
                kk = fold_key(k)
                p2 = plain + (kk,)
                name = kk
                if p2 in repeated:
                    lab = block_label(v)
                    if lab:
                        name = kk + b'[' + lab + b']'
                walk(v, p2, labelled + (name,))
            elif k is None:
                leaves[labelled + (v,)] += 1
            else:
                leaves[labelled + (k + op + v,)] += 1
                keys[labelled + (k,)] += 1

    walk(tree, (), ())
    return leaves, keys


def structure(body):
    """1 本だけを (leaves, keys) に直す (検査・確認用)．"""
    tree = parse_tree(body)
    repeated = set()
    repeated_block_keys(tree, repeated)
    return flatten(tree, repeated)


def expected_count(b, o, t):
    """基準・MOD・現行での出現数から，マージ後にあるべき出現数を決める．

    双方が同じ変更をしたときは 1 回分だけ．それ以外は，双方の増減を足し合わせる．
    """
    if o == t:
        return o
    return o + t - b


LABEL_RE = re.compile(rb'\[[^\]]*\]$')


def strip_labels(path):
    return tuple(LABEL_RE.sub(b'', seg) for seg in path)


def semantic_check(base, ours, theirs, merged):
    """マージ結果を構造で検査する．問題の説明 (文字列) のリストを返す．空なら問題なし．

    - 末端の値ごとに，あるべき出現数 (基準・MOD・現行の 3 者から決まる) とマージ結果を比べる．
      行単位では衝突なしでも，ブロックが別の場所にずれて入ると，ここで食い違う．
    - 基準・MOD・現行のどれでも 1 回以下だったキーが，マージ結果の同じ場所で 2 回以上あれば報告する．
    """
    trees = [parse_tree(x) for x in (base, ours, theirs, merged)]
    repeated = set()
    for tr in trees:
        repeated_block_keys(tr, repeated)
    (lb, kb), (lo, ko), (lt, kt), (lm, km) = (flatten(tr, repeated) for tr in trees)
    diffs = []
    for p in set(lb) | set(lo) | set(lt) | set(lm):
        b, o, t, m = lb.get(p, 0), lo.get(p, 0), lt.get(p, 0), lm.get(p, 0)
        exp = expected_count(b, o, t)
        if m != exp:
            diffs.append((p, b, o, t, exp, m))
    # ラベルを外すと過不足が打ち消し合うもの = 片方がブロックの id / name を変えた可能性
    net = collections.Counter()
    for p, b, o, t, exp, m in diffs:
        net[strip_labels(p)] += m - exp
    problems = []
    for p, b, o, t, exp, m in diffs:
        where = b'/'.join(p).decode('utf-8', 'replace')
        kind = '余分' if m > exp else '不足'
        hint = ' [ラベルを外すと同数]' if net[strip_labels(p)] == 0 and strip_labels(p) != p else ''
        problems.append(f'{kind}: {where} (基準 {b} / MOD {o} / 現行 {t} / あるべき数 {exp} / 結果 {m}){hint}')
    for p, c in km.items():
        if c >= 2 and max(kb.get(p, 0), ko.get(p, 0), kt.get(p, 0)) <= 1:
            where = b'/'.join(p).decode('utf-8', 'replace')
            problems.append(f'同じキーが二重: {where} ({c} 回)')
    return sorted(problems)


class Merger:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='hoc_merge_')
        self.paths = [os.path.join(self.tmp, n) for n in ('ours', 'base', 'theirs')]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run(self, ours, base, theirs):
        """(衝突箇所の数, マージ結果)．衝突箇所が 0 なら衝突なし．"""
        for p, data in zip(self.paths, (ours, base, theirs)):
            with open(p, 'wb') as f:
                f.write(data)
        r = subprocess.run([GIT, 'merge-file', '-p', '--diff3'] + self.paths, capture_output=True)
        conf = sum(1 for ln in r.stdout.split(b'\n') if ln.startswith(b'<<<<<<< '))
        if r.returncode != 0 and conf == 0:
            conf = -1  # git 自体の失敗
        return conf, r.stdout

    def diff_hunks(self, old, new):
        """old から new への行単位の差分 (parse_hunks の形)．"""
        for p, data in zip(self.paths[:2], (old, new)):
            with open(p, 'wb') as f:
                f.write(data)
        r = subprocess.run([GIT, 'diff', '--no-index', '--no-color', '--no-ext-diff', '--text', '-U0', '--']
                           + self.paths[:2], capture_output=True, cwd=self.tmp)
        if r.returncode not in (0, 1):
            raise RuntimeError('git diff に失敗: ' + r.stderr.decode('utf-8', 'replace')[:200])
        return parse_hunks(r.stdout)

    def restore(self, ours, mode, merged_lf, eol):
        """LF にそろえたマージ結果を，MOD の元の行を生かした形に戻す．戻せなければ None．"""
        orig = split_keep(ours)
        norm = prepare(ours, mode)
        norm_lines = norm.split(b'\n')
        if norm_lines and norm_lines[-1] == b'':
            norm_lines.pop()
        tail = orig[len(norm_lines):]            # ws で落とした末尾の空行
        if len(orig) < len(norm_lines) or any(ln.strip() for ln in tail):
            return None
        ends_nl = merged_lf.endswith(b'\n')
        merged_lines = merged_lf.split(b'\n')
        if ends_nl:
            merged_lines.pop()
        hunks = self.diff_hunks(norm, merged_lf)
        out = rebuild(orig[:len(norm_lines)], merged_lines, hunks, eol, ends_nl)
        # 末尾が変わっていなければ，MOD の末尾の空行も元のまま残す
        untouched_end = not hunks or (hunks[-1][0] - 1 if hunks[-1][1] else hunks[-1][0]) + hunks[-1][1] < len(norm_lines)
        if tail and untouched_end:
            if not out.endswith((b'\n', b'\r')):
                out += eol
            out += b''.join(tail)
        if prepare(out, mode) != prepare(merged_lf, mode):
            return None
        return out

    def merge(self, ours_raw, base_raw, theirs_raw):
        """最初に衝突なしで通ったモードの結果を返す．(モード, 結果のバイト列, モードごとの衝突数)

        モードの末尾に '*' が付くのは，MOD の元の行を生かす戻し方ができず，全行を MOD の改行コードにそろえた場合．
        """
        bom, ours = split_bom(ours_raw)
        base = split_bom(base_raw)[1]
        theirs = split_bom(theirs_raw)[1]
        eol = dominant_eol(ours)
        tried = {}
        for mode in MODES:
            conf, merged_lf = self.run(prepare(ours, mode), prepare(base, mode), prepare(theirs, mode))
            tried[mode] = conf
            if conf == 0:
                out = self.restore(ours, mode, merged_lf, eol)
                if out is None:
                    mode += '*'
                    out = from_lf(merged_lf, eol)
                return mode, (BOM if bom else b'') + out, tried
        return None, None, tried


def source_path(root, src, rel):
    """仕分け結果の出どころ (root / dlc/...) から，バニラ側の実体のパスを作る．"""
    if src == 'root':
        return os.path.join(root, rel.replace('/', os.sep))
    if '!zip' in src:
        return None
    return os.path.join(root, src.replace('/', os.sep), rel.replace('/', os.sep))


def read_list(path):
    """1 行 1 パスの一覧を読む．# で始まる行と空行は無視する．"""
    if not path:
        return set()
    with open(path, encoding='utf-8') as f:
        return {ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith('#')}


def git_show(repo, rev, rel):
    """git に登録された版の中身．無ければ None．"""
    r = subprocess.run([GIT, '-C', repo, 'show', f'{rev}:{rel}'], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mod')
    ap.add_argument('base')
    ap.add_argument('theirs')
    ap.add_argument('tsv')
    ap.add_argument('bucket')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--report')
    ap.add_argument('--only')
    ap.add_argument('--skip-file')
    ap.add_argument('--out-dir', help='マージ結果を MOD ではなくこのフォルダに書き出す (下見用)')
    ap.add_argument('--detail', help='検査で見つかった問題の全文を書き出すファイル')
    ap.add_argument('--accept-file', help='構造の検査で止まっても書き換えるパスの一覧 (目で確認したもの)')
    ap.add_argument('--verify-against', metavar='REV',
                    help='マージせず，いまの MOD のファイルを結果として検査する．MOD 側の元は git の REV から取る')
    a = ap.parse_args()
    # -I で起動すると PYTHONUTF8 が効かないので，出力の文字コードをここで固定する
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

    skip = read_list(a.skip_file)
    accept = read_list(a.accept_file)
    if a.verify_against and a.apply:
        ap.error('--verify-against と --apply は同時に使えない')
    rows = []
    with open(a.tsv, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['bucket'].startswith(a.bucket) or r['kind'] != 'text':
                continue
            if a.only and not r['rel'].startswith(a.only):
                continue
            if r['rel'] in skip:
                continue
            rows.append(r)

    m = Merger()
    out_rows = []
    details = []
    stat = collections.Counter()
    try:
        for r in rows:
            rel = r['rel']
            mp = os.path.join(a.mod, rel.replace('/', os.sep))
            bp = source_path(a.base, r['base_src'], rel)
            tp = source_path(a.theirs, r['theirs_src'], rel)
            rec = dict(rel=rel, mode='', written='', bom='', eol='', brace_ours='', brace_theirs='',
                       brace_merged='', sem='', dup='', dup_note='', note='')
            if not (bp and tp and os.path.isfile(mp) and os.path.isfile(bp) and os.path.isfile(tp)):
                rec['note'] = '実体が見つからない'
                stat['見つからない'] += 1
                out_rows.append(rec)
                continue
            ours, base, theirs = read(mp), read(bp), read(tp)
            if a.verify_against:
                mode, merged, tried = 'verify', ours, {}
                ours = git_show(a.mod, a.verify_against, rel)
                if ours is None:
                    rec['note'] = f'{a.verify_against} に無い'
                    stat['見つからない'] += 1
                    out_rows.append(rec)
                    continue
            else:
                mode, merged, tried = m.merge(ours, base, theirs)
            rec['bom'] = '1' if ours.startswith(BOM) else '0'
            rec['eol'] = 'LF' if dominant_eol(split_bom(ours)[1]) == b'\n' else 'CRLF'
            if mode is None:
                rec['note'] = '衝突あり ' + ' '.join(f'{k}={v}' for k, v in tried.items())
                stat['衝突'] += 1
                out_rows.append(rec)
                continue
            rec['mode'] = mode
            stat['モード ' + mode] += 1
            notes = []
            bodies = [split_bom(x)[1] for x in (base, ours, theirs, merged)]
            if os.path.splitext(rel.lower())[1] in SCRIPT_EXT:
                bb, bo, bt, bm = (brace_balance(x) for x in bodies)
                rec['brace_ours'], rec['brace_theirs'], rec['brace_merged'] = bo, bt, bm
                # バニラ側がもともと括弧を欠いている場合は，そのずれを引き継ぐのが正しい
                if bm != bo + bt - bb:
                    notes.append(f'括弧の数が合わない (基準 {bb} / MOD {bo} / 現行 {bt} / 結果 {bm})')
                    stat['括弧不一致'] += 1
                sem = semantic_check(*bodies)
                rec['sem'] = len(sem)
                if sem:
                    notes.append(f'構造の検査で {len(sem)} 件')
                    details.append((rel, sem))
                    stat['構造の食い違い'] += 1
            dup = duplicated_by_merge(*bodies)
            rec['dup'] = len(dup)
            if dup:
                rec['dup_note'] = ' | '.join(d.decode('utf-8', 'replace')[:60] for d in dup[:3])
            if b'\x00' in merged:
                notes.append('NUL を含む')
            if merged == ours:
                notes.append('MOD と同じ (変更なし)')
                stat['変更なし'] += 1
            blocked = any(not x.startswith('MOD と同じ') for x in notes)
            if blocked and rel in accept and not any(x.startswith(('括弧', 'NUL')) for x in notes):
                notes.append('目で確認済みとして受け入れ')
                stat['目で確認済みとして受け入れ'] += 1
                blocked = False
            rec['note'] = ' / '.join(notes)
            if a.out_dir:
                op = os.path.join(a.out_dir, rel.replace('/', os.sep))
                os.makedirs(os.path.dirname(op), exist_ok=True)
                with open(op, 'wb') as f:
                    f.write(merged)
            if blocked:
                stat['検査で引っかかった' if a.verify_against else '検査で止めた (書き換えない)'] += 1
            elif a.apply and merged != ours:
                with open(mp, 'wb') as f:
                    f.write(merged)
                rec['written'] = '1'
                stat['書き換えた'] += 1
            out_rows.append(rec)
    finally:
        m.close()

    if a.report:
        cols = ['rel', 'mode', 'written', 'bom', 'eol', 'brace_ours', 'brace_theirs', 'brace_merged', 'sem', 'dup',
                'dup_note', 'note']
        with open(a.report, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\t'.join(cols) + '\n')
            for r in out_rows:
                f.write('\t'.join(str(r[c]) for c in cols) + '\n')
    if a.detail:
        with open(a.detail, 'w', encoding='utf-8', newline='\n') as f:
            for rel, sem in details:
                f.write(f'## {rel} ({len(sem)} 件)\n')
                for line in sem:
                    f.write('  ' + line + '\n')
                f.write('\n')

    what = f' ({a.verify_against} を元にした検査のみ)' if a.verify_against else (' (書き換えあり)' if a.apply else ' (試算のみ)')
    print(f'対象 {len(rows)} 本' + what)
    for k, v in sorted(stat.items()):
        print(f'  {v:5d}  {k}')
    flagged = [r for r in out_rows if r['note'] and r['note'] != 'MOD と同じ (変更なし)']
    if flagged:
        print(f'\n要確認 {len(flagged)} 本:')
        for r in flagged:
            print(f"  {r['rel']}: {r['note']}")
    return 0

if __name__ == '__main__':
    sys.exit(main())
