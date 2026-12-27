# -*- coding: utf-8 -*-
"""history/states の上書きを，項目 (キー) 単位で現行バニラに載せ直す．

  base   = 基準バニラ (MOD の元になった版)
  ours   = MOD のファイル
  theirs = 現行バニラ

現行バニラのファイルを土台にして，「基準 -> MOD」で変わった項目だけを書き込む．
州の一覧，新しい資源，DLC を条件にしたブロックなど，バニラ側の変更は土台に最初から入っている．
土台の文字は，書き込んだ所のほかは 1 バイトも変えない (改行コードと BOM も土台のまま)．

使い方:
  python -I tools/merge_states.py <MOD> <BASE> <THEIRS> <TSV>
         [--bucket 2c] [--ours-rev <git の版>] [--stale hold|mod|vanilla]
         [--apply] [--overwrite] [--report <出力 TSV>] [--detail <理由などの出力先>]
         [--out-dir <下見用の出力先>] [--only <パスの前方一致>] [--verify-against <git の版>]

--apply を付けないと何も書き換えない (試算だけ)．
--ours-rev を付けると，MOD 側の元を作業ツリーではなく git の版から読む (例: v2.7.0)．
取り込んだ後でも同じ結果を作り直せるので，普段はこれを付ける．

次のどれかに当たるファイルは，規則が要るので書き換えない (保留)．
  conflict   : 値を 1 つしか持てない項目を，MOD とバニラが別の値にした
  multi      : 値を複数持てる項目 (中核州など) を，MOD とバニラの両方が変えた
  moved      : MOD が値を入れた州を，バニラが別のステートへ移した
  ownership  : MOD が所有国を変えたステートに，バニラが別の国への譲渡などを足した
  stale      : MOD が基準バニラより下げた・消した項目がある (--stale hold のとき)
  provinces  : MOD が州の一覧を変えた
  unsupported: この道具では安全に書き込めない形だった

stale について: MOD のファイルが基準より古いバニラを元にしていると，その後バニラが足した・増やした
項目が「MOD が消した・下げた」ように見える．MOD の意図かどうかは 3 者だけでは決められないので，
既定では保留にする．--stale mod は MOD の値を書き込み，--stale vanilla は現行バニラの値を残す．
数の書き方だけの違い (5 と 5.000) は，変更として扱わない．

書き込んだ結果は，読み直して「3 者から決まるあるべき値」と項目ごとに突き合わせる (verify)．
--verify-against を付けると，マージはせず，いまの MOD のファイルを同じ方法で検査する．
MOD 側の元は git の版から取る (例: --verify-against v2.7.0)．
"""
import argparse
import collections
import csv
import decimal
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merge_overrides as mo  # noqa: E402

Tok = collections.namedtuple('Tok', 'kind start end text')
Result = collections.namedtuple('Result', 'out issues problems ops')

_WS = frozenset(b' \t\r\n\x0b\x0c')
_OPCH = frozenset(b'=<>!')
_STOP = frozenset(b' \t\r\n\x0b\x0c{}=<>!"#')
VP_RE = re.compile(rb'^victory_points\[(\d+)\]$')
NUM_RE = re.compile(rb'^\d+$')
OWNER_KEY = ((b'state', b'history'), b'owner')
PROV_KEY = ((b'state',), b'provinces')
TRANSFER_KEYS = {b'owner', b'controller', b'transfer_state_to', b'set_state_owner_to', b'set_state_controller_to'}
NUMBER_RE = re.compile(rb'^([=<>!]*)(-?\d+(?:\.\d+)?)$')
STALE_MODES = ('hold', 'mod', 'vanilla')


def canon(v):
    """比べるための形．数は書き方の違い (5 と 5.000) を吸収する．演算子は残す．"""
    m = NUMBER_RE.match(v)
    if not m:
        return v
    d = decimal.Decimal(m.group(2).decode('ascii'))
    return m.group(1) + (format(d.normalize(), 'f') if d else '0').encode('ascii')


def num_of(v):
    """数なら Decimal，そうでなければ None．演算子は無視する．"""
    m = NUMBER_RE.match(v)
    return decimal.Decimal(m.group(2).decode('ascii')) if m else None


def cvals(view, pk):
    """項目の値を，比べる形にして並べたもの．"""
    return sorted(canon(v) for v in view.get(pk, []))


# ---------------------------------------------------------------- 字句と構文 (位置つき)

def scan(body, comments=None):
    """位置つきのトークン列．コメントと空白は捨てる．mo.TOK と同じ切り方をする．

    comments にリストを渡すと，コメントの文字列 (# から行末まで) をそこへ足す．
    """
    toks = []
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c in _WS:
            i += 1
        elif c == 0x23:                                   # '#': 行末までコメント
            j = i
            while j < n and body[j] not in (0x0a, 0x0d):
                j += 1
            if comments is not None:
                comments.append(body[i:j])
            i = j
        elif c == 0x7b:
            toks.append(Tok('lb', i, i + 1, b'{'))
            i += 1
        elif c == 0x7d:
            toks.append(Tok('rb', i, i + 1, b'}'))
            i += 1
        elif c == 0x22:
            j = i + 1
            while j < n and body[j] not in (0x22, 0x0a):
                j += 1
            if j < n and body[j] == 0x22:
                toks.append(Tok('str', i, j + 1, body[i:j + 1]))
                i = j + 1
            else:
                i += 1                                    # 閉じていない引用符は読み飛ばす
        elif c in _OPCH:
            j = i
            while j < n and body[j] in _OPCH:
                j += 1
            toks.append(Tok('op', i, j, body[i:j]))
            i = j
        else:
            j = i
            while j < n and body[j] not in _STOP:
                j += 1
            toks.append(Tok('bare', i, j, body[i:j]))
            i = j
    return toks


class Node:
    """文 1 つ．children が None なら値，リストならブロック．key が None ならキーの無い値・ブロック．"""
    __slots__ = ('key', 'op', 'value', 'children', 'start', 'end', 'open', 'close', 'vtok')

    def __init__(self, key=None, op=None, value=None, children=None, start=0, end=0, open=None, close=None, vtok=None):
        self.key, self.op, self.value, self.children = key, op, value, children
        self.start, self.end, self.open, self.close, self.vtok = start, end, open, close, vtok


def parse_cst(body):
    """位置つきの木を作る．分け方は mo.parse_tree と同じ．戻り値は全体を表すブロック．"""
    toks = scan(body)
    n = len(toks)
    root = Node(children=[], start=0, end=len(body), open=-1, close=len(body))
    stack = [root]
    i = 0

    def push(blk):
        stack[-1].children.append(blk)
        stack.append(blk)

    while i < n:
        t = toks[i]
        if t.kind == 'rb':
            if len(stack) > 1:
                blk = stack.pop()
                blk.close, blk.end = t.start, t.end
            i += 1
            continue
        if t.kind == 'lb':
            push(Node(children=[], start=t.start, open=t.start))
            i += 1
            continue
        nxt = toks[i + 1] if i + 1 < n else None
        if t.kind == 'op' or nxt is None or nxt.kind != 'op':
            stack[-1].children.append(Node(value=t.text, start=t.start, end=t.end, vtok=t))
            i += 1
            continue
        val = toks[i + 2] if i + 2 < n else None
        if val is not None and val.kind == 'lb':
            push(Node(key=t.text, op=nxt.text, children=[], start=t.start, open=val.start))
            i += 3
        elif val is not None and val.text.lower() in mo.TYPED_BLOCKS and i + 3 < n and toks[i + 3].kind == 'lb':
            push(Node(key=t.text + b'=' + val.text, op=nxt.text, children=[], start=t.start, open=toks[i + 3].start))
            i += 4
        elif val is None or val.kind in ('rb', 'op'):
            stack[-1].children.append(Node(key=t.text, op=nxt.text, value=b'', start=t.start, end=nxt.end))
            i += 2
        else:
            stack[-1].children.append(Node(key=t.text, op=nxt.text, value=val.text, start=t.start, end=val.end, vtok=val))
            i += 3
    for blk in stack[1:]:                                 # 閉じていないブロック
        blk.close = blk.end = len(body)
    return root


def cst_as_tree(node):
    """mo.parse_tree と同じ形に直す (2 つの解析が一致するかの確認用)．"""
    return [(c.key, c.op, cst_as_tree(c) if c.children is not None else c.value) for c in node.children]


# ---------------------------------------------------------------- 項目単位の見え方

def _items_only(children):
    return all(k is None and not isinstance(v, list) for k, _, v in children)


def _leaf_block(k, v):
    """項目 1 つとして扱うブロック: 勝利点 { 州 値 } と，州の一覧．"""
    return (k == b'victory_points' and len(v) == 2 and _items_only(v)) or (k == b'provinces' and _items_only(v))


def kv_view(tree):
    """木を {(パス, キー): [値...]} に直す．

    値は演算子つき (b'=5')．victory_points = { 州 値 } は州をキーにし (値は演算子なし)，
    provinces = { ... } は 1 つの多値キーにする．パスの各段は mo.fold_key を通す．
    """
    d = collections.defaultdict(list)

    def walk(node, path):
        for k, op, v in node:
            if isinstance(v, list):
                if _leaf_block(k, v):
                    if k == b'provinces':
                        d[(path, b'provinces')].extend(x for _, _, x in v)
                    else:
                        d[(path, b'victory_points[' + v[0][2] + b']')].append(v[1][2])
                else:
                    walk(v, path + (mo.fold_key(k),))
            elif k is None:
                d[(path, b'<item>')].append(v)
            else:
                d[(path, k)].append(op + v)

    walk(tree, ())
    return dict(d)


def label(pk):
    path, key = pk
    return b'/'.join(path[1:] + (key,)).decode('utf-8', 'replace')


def fmt(vals):
    return b','.join(vals).decode('utf-8', 'replace') or '(なし)'


def prov_of(path, key):
    """州をキーにした項目なら，その州番号．"""
    m = VP_RE.match(key)
    if m:
        return m.group(1)
    for i, s in enumerate(path[:-1]):
        if s == b'buildings' and NUM_RE.match(path[i + 1]):
            return path[i + 1]
    return None


def stale_reason(key, cb, co, slots):
    """MOD だけの変更が「基準バニラより下げた・消した」に当たるなら，その説明．当たらなければ None．

    引数の cb, co は比べる形の値の並び (基準, MOD)．slots はステートの区分ごとの建設枠 (無ければ None)．
    """
    if len(cb) == 1 and len(co) == 1:
        nb, no = num_of(cb[0]), num_of(co[0])
        if nb is not None and no is not None:
            return 'MOD が下げた' if no < nb else None
        if key == b'state_category' and slots:
            sb, so = slots.get(cb[0].lstrip(b'=')), slots.get(co[0].lstrip(b'='))
            if sb is not None and so is not None and so < sb:
                return f'MOD が下げた: 建設枠 {sb} -> {so}'
        return None
    removed = collections.Counter(cb) - collections.Counter(co)
    added = collections.Counter(co) - collections.Counter(cb)
    return 'MOD が消した' if removed and not added else None


def resolve(vb, vo, vt, slots=None, stale='hold'):
    """項目ごとに結果を決める．戻り値は (あるべき値, MOD から書き込む項目, 保留の理由)．

    あるべき値    : {(パス, キー): 比べる形の値の並び}．保留の項目は入らない．
    書き込む項目  : MOD だけが変えた項目の (パス, キー) のリスト．土台 (現行バニラ) へ書き込む．
    保留の理由    : (種類, 説明, (パス, キー)) のリスト．1 つでもあれば，そのファイルは書き換えない．
    stale         : 「MOD が下げた・消した」項目の扱い．hold = 保留，mod = MOD の値，vanilla = 現行バニラの値．
    """
    if stale not in STALE_MODES:
        raise ValueError(stale)
    exp, todo, issues = {}, [], []
    t_provs = set(vt.get(PROV_KEY, []))
    mod_owner = None
    if cvals(vo, OWNER_KEY) != cvals(vb, OWNER_KEY) and len(vo.get(OWNER_KEY, [])) == 1:
        mod_owner = vo[OWNER_KEY][0].lstrip(b'=')
    for pk in sorted(set(vb) | set(vo) | set(vt)):
        path, key = pk
        b, o, t = cvals(vb, pk), cvals(vo, pk), cvals(vt, pk)
        desc = f'{label(pk)}: 基準 {fmt(b)} / MOD {fmt(o)} / 現行 {fmt(t)}'
        if o == b:                                        # MOD は変えていない: 現行のまま
            exp[pk] = t
            if mod_owner is not None and t != b:
                added = list((collections.Counter(t) - collections.Counter(b)).elements())
                targets = []
                if key in TRANSFER_KEYS:
                    targets = [v.lstrip(b'=') for v in added]
                elif key == b'transfer_state' and added and path:
                    targets = [path[-1]]
                if any(x != mod_owner for x in targets):
                    issues.append(('ownership', desc + f' (MOD の所有国は {mod_owner.decode()})', pk))
            continue
        if key == b'provinces':
            issues.append(('provinces', desc, pk))
            continue
        if o == t:                                        # 現行が既に MOD と同じ
            exp[pk] = t
            continue
        pv = prov_of(path, key)
        if pv is not None and o and pv not in t_provs:
            issues.append(('moved', desc, pk))
            continue
        if t != b:
            issues.append(('multi' if max(len(b), len(o), len(t)) > 1 else 'conflict', desc, pk))
            continue
        why = stale_reason(key, b, o, slots)              # ここから先は MOD だけが変えた項目
        if why and stale == 'hold':
            issues.append(('stale', f'{desc} ({why})', pk))
            continue
        if why and stale == 'vanilla':
            exp[pk] = t
            continue
        exp[pk] = o
        todo.append(pk)
    return {pk: v for pk, v in exp.items() if v}, todo, issues


def classify(vb, vo, vt, slots=None, stale='hold'):
    """規則が要る項目を (種類, 説明) のリストで返す．空なら，そのまま載せ直せる．"""
    return [(kind, desc) for kind, desc, _ in resolve(vb, vo, vt, slots, stale)[2]]


def verify(base, ours, theirs, out, slots=None, stale='hold'):
    """書き込んだ結果 out を検査する．問題の説明のリストを返す (空なら問題なし)．引数は BOM を外した中身．"""
    vb, vo, vt, vm = (kv_view(mo.parse_tree(x)) for x in (base, ours, theirs, out))
    exp, _, issues = resolve(vb, vo, vt, slots, stale)
    problems = [f'規則が要る項目 ({kind}): {desc}' for kind, desc, _ in issues]
    skip = {pk for _, _, pk in issues}
    for pk in sorted((set(exp) | set(vm)) - skip):
        e, g = exp.get(pk, []), cvals(vm, pk)
        if e != g:
            problems.append(f'{label(pk)}: あるべき値 {fmt(e)} / 結果 {fmt(g)}')
    if mo.brace_balance(out) != mo.brace_balance(theirs):
        problems.append(f'括弧の数が土台と違う (土台 {mo.brace_balance(theirs)} / 結果 {mo.brace_balance(out)})')
    return problems


def comment_texts(body):
    """コメントの文字列 (行末の空白を除く) の多重集合．引用符の中の # は数えない．"""
    found = []
    scan(body, found)
    return collections.Counter(c.rstrip() for c in found)


def lost_comments(base, ours, out):
    """MOD が足したコメントのうち，結果に無いもの．土台を現行バニラにするので，MOD のコメントは引き継がれない．"""
    return sorted(((comment_texts(ours) - comment_texts(base)) - comment_texts(out)).elements())


def load_category_slots(*roots):
    """ステートの区分ごとの建設枠．後ろの root ほど優先する (同じ名前のファイルは丸ごと置き換わる)．"""
    files = {}
    for root in roots:
        d = os.path.join(root, 'common', 'state_category')
        if os.path.isdir(d):
            for name in os.listdir(d):
                if name.lower().endswith('.txt'):
                    files[name.lower()] = os.path.join(d, name)
    slots = {}
    for name in sorted(files):
        for k, _, v in mo.parse_tree(mo.split_bom(mo.read(files[name]))[1]):
            if k != b'state_categories' or not isinstance(v, list):
                continue
            for cat, _, body in v:
                if cat is None or not isinstance(body, list):
                    continue
                for kk, _, vv in body:
                    if kk == b'local_building_slots' and not isinstance(vv, list) and num_of(vv) is not None:
                        slots[cat] = num_of(vv)
    return slots


# ---------------------------------------------------------------- 土台への書き込み

class EditOverlap(Exception):
    pass


def _is_items_cst(children):
    return all(c.key is None and c.children is None for c in children)


def is_vp_node(n):
    return n.children is not None and n.key == b'victory_points' and len(n.children) == 2 and _is_items_cst(n.children)


def _leaf_node(n):
    return is_vp_node(n) or (n.key == b'provinces' and _is_items_cst(n.children))


def find_blocks(root, path):
    """パスに当たるブロックをすべて返す．"""
    cur = [root]
    for seg in path:
        cur = [n for blk in cur for n in blk.children
               if n.children is not None and not _leaf_node(n) and mo.fold_key(n.key) == seg]
    return cur


def subtrees(tree, path):
    """mo.parse_tree の木から，パスに当たるブロックを (key, op, 子) のまま返す．"""
    cur = [(None, None, tree)]
    for seg in path:
        cur = [(k, op, v) for _, _, ch in cur for k, op, v in ch
               if isinstance(v, list) and not _leaf_block(k, v) and mo.fold_key(k) == seg]
    return cur


def line_start(body, pos):
    return body.rfind(b'\n', 0, pos) + 1


def line_end(body, pos):
    """pos 以降で最初の改行の位置．無ければ末尾．"""
    j = body.find(b'\n', pos)
    return len(body) if j < 0 else j


def starts_line(body, node):
    return body[line_start(body, node.start):node.start].strip() == b''


def ends_line(body, node):
    rest = body[node.end:line_end(body, node.end)].strip()
    return rest == b'' or rest.startswith(b'#')


def indent_at(body, pos):
    return re.match(rb'[ \t]*', body[line_start(body, pos):]).group(0)


def split_op(opval):
    m = re.match(rb'[=<>!]+', opval)
    return (m.group(0), opval[m.end():]) if m else (b'', opval)


def _head(k, op):
    if k is None:
        return b''
    if b'=' in k:                                         # color=rgb のような型つきブロック
        name, typ = k.split(b'=', 1)
        return name + b' ' + op + b' ' + typ + b' '
    return k + b' ' + op + b' '


def serialize_inline(stmt):
    k, op, v = stmt
    if not isinstance(v, list):
        return v if k is None else k + b' ' + op + b' ' + v
    inner = b' '.join(serialize_inline(c) for c in v)
    return _head(k, op) + (b'{ ' + inner + b' }' if inner else b'{ }')


def serialize(stmt, indent, eol):
    """文を行にする．値だけが並ぶブロックは 1 行，それ以外は 1 項目 1 行．"""
    k, op, v = stmt
    if not isinstance(v, list) or _items_only(v):
        return indent + serialize_inline(stmt) + eol
    out = indent + _head(k, op) + b'{' + eol
    for c in v:
        out += serialize(c, indent + b'\t', eol)
    return out + indent + b'}' + eol


def block_lines(src, node):
    """MOD の文を，元の書き方のまま行のリストにする (先頭行の字下げを外す)．行の途中で始まる・終わるものは None．"""
    if not (starts_line(src, node) and ends_line(src, node)):
        return None
    text = src[line_start(src, node.start):line_end(src, node.end)]
    if text.endswith(b'\r'):                              # CRLF の最後の行: LF の手前で切っているので CR が残る
        text = text[:-1]
    lines = [ln.rstrip() for ln in text.replace(b'\r\n', b'\n').replace(b'\r', b'\n').split(b'\n')]
    ind = re.match(rb'[ \t]*', lines[0]).group(0)
    return [ln[len(ind):] if ln.startswith(ind) else ln.lstrip() for ln in lines]


def make_insert(body, block, anchor, stmt, eol, lines=None):
    """block の中，anchor の文の後ろ (None なら先頭) に stmt を入れる編集 (位置, 文字) を作る．

    lines を渡すと，行として入れられる場合に限り，stmt を組み立て直さずにその行を字下げして入れる．
    """
    def as_lines(indent):
        if lines is None:
            return serialize(stmt, indent, eol)
        return b''.join((indent + ln if ln else b'') + eol for ln in lines)

    if anchor is not None and starts_line(body, anchor) and ends_line(body, anchor):
        le = line_end(body, anchor.end)
        text = as_lines(indent_at(body, anchor.start))
        if le == len(body):                               # 土台の最終行に改行が無い
            return le, eol + text[:len(text) - len(eol)]
        return le + 1, text
    if anchor is not None:                                # 1 行に複数の文がある: 同じ行に続ける
        return anchor.end, b' ' + serialize_inline(stmt)
    le = line_end(body, block.open)
    rest = body[block.open + 1:le].strip()
    if block.close >= le and (rest == b'' or rest.startswith(b'#')) and le < len(body):
        return le + 1, as_lines(indent_at(body, block.open) + b'\t')
    text = b' ' + serialize_inline(stmt)
    if body[block.open + 1:block.open + 2] == b'}':
        text += b' '
    return block.open + 1, text


def delete_span(body, node):
    """文を消す範囲．その文だけの行なら行ごと (行末のコメントも) 消す．"""
    ls, le = line_start(body, node.start), line_end(body, node.end)
    after = body[node.end:le].strip()
    if body[ls:node.start].strip() == b'' and (after == b'' or after.startswith(b'#')):
        return ls, (le + 1 if le < len(body) else le)
    e = node.end
    while e < len(body) and body[e] in (0x20, 0x09):
        e += 1
    return node.start, e


def apply_edits(body, edits):
    """編集 (開始, 終了, 置き換える文字) を当てる．重なっていたら EditOverlap．"""
    out, cur = [], 0
    for _, (s, e, text) in sorted(enumerate(edits), key=lambda x: (x[1][0], x[1][1], x[0])):
        if s < cur:
            raise EditOverlap(f'編集が重なった ({s} < {cur})')
        out.append(body[cur:s])
        out.append(text)
        cur = e
    out.append(body[cur:])
    return b''.join(out)


def plan_edits(body, root, vb, vo, ours, tree_o, todo):
    """todo の項目 (MOD だけが変えたもの) を土台に書き込む編集を作る．(編集, 操作の数, 書き込めない理由)

    todo の項目は，土台の値が基準と同じ (比べる形で) であることが前提．値は MOD の書き方のまま書く．
    土台に無いブロックは，MOD のファイル ours から書き方ごと (コメントも) 写す．
    """
    eol = mo.dominant_eol(body)
    edits, ops, unsupported = [], collections.Counter(), []
    deleted, replaced, del_nodes = set(), set(), []
    scalar_inserts, vp_inserts, new_roots = [], [], {}
    base_paths = {p for p, _ in vb}

    def need_block(path):
        """書き込み先のブロック．土台に無ければ「MOD のブロックごと足す」対象にして None を返す．"""
        blocks = find_blocks(root, path)
        if len(blocks) == 1:
            return blocks[0]
        where = b'/'.join(path).decode('utf-8', 'replace')
        if len(blocks) > 1:
            unsupported.append(f'同じ名前のブロックが複数あり，書き込み先を決められない: {where}')
            return None
        for i in range(1, len(path) + 1):
            if find_blocks(root, path[:i]):
                continue
            parents = find_blocks(root, path[:i - 1])
            if len(parents) != 1:
                unsupported.append(f'足すブロックの親を決められない: {where}')
            elif any(p[:i] == path[:i] for p in base_paths):
                unsupported.append(f'バニラが消したブロックに MOD の追加がある: {where}')
            else:
                new_roots[path[:i]] = parents[0]
            return None
        return None

    for pk in todo:
        path, key = pk
        b, o = vb.get(pk, []), vo.get(pk, [])             # 元の書き方のまま
        name = label(pk)
        if key in (b'provinces', b'<item>'):
            unsupported.append(f'この形の変更は書き込めない: {name}')
            continue
        blocks = find_blocks(root, path)
        m = VP_RE.match(key)
        if m:
            prov = m.group(1)
            nodes = [n for blk in blocks for n in blk.children if is_vp_node(n) and n.children[0].value == prov]
            if len(b) > 1 or len(o) > 1 or (b and len(nodes) != 1):
                unsupported.append(f'同じ州の勝利点が複数ある: {name}')
            elif b and o:
                vtok = nodes[0].children[1].vtok
                edits.append((vtok.start, vtok.end, o[0]))
                ops['勝利点の変更'] += 1
            elif b:
                deleted.add(id(nodes[0]))
                del_nodes.append(nodes[0])
                ops['勝利点の削除'] += 1
            else:
                blk = need_block(path)
                if blk is not None:
                    vp_inserts.append((blk, prov, o[0]))
                    ops['勝利点の追加'] += 1
            continue
        cb, co = collections.Counter(canon(x) for x in b), collections.Counter(canon(x) for x in o)
        removed = sorted((cb - co).elements())            # 比べる形
        added = sorted((co - cb).elements())
        spell = collections.defaultdict(list)             # 比べる形 -> MOD での書き方
        for x in o:
            spell[canon(x)].append(x)
        cands = [n for blk in blocks for n in blk.children if n.key == key and n.children is None]

        def pick(old):
            return [n for n in cands if canon(n.op + n.value) == old and id(n) not in deleted and id(n) not in replaced]

        while removed and added:                          # 1 つ消して 1 つ足す = その場で値を置き換える
            old, new = removed.pop(0), spell[added.pop(0)].pop()
            nodes = pick(old)
            op_new, val_new = split_op(new)
            if not nodes or nodes[0].vtok is None or op_new != nodes[0].op or not val_new:
                unsupported.append(f'値を置き換えられない: {name} ({fmt([old])} -> {fmt([new])})')
                continue
            replaced.add(id(nodes[0]))
            edits.append((nodes[0].vtok.start, nodes[0].vtok.end, val_new))
            ops['値の置き換え'] += 1
        for old in removed:
            nodes = pick(old)
            if not nodes:
                unsupported.append(f'消す行が土台に見つからない: {name} ({fmt([old])})')
                continue
            deleted.add(id(nodes[-1]))
            del_nodes.append(nodes[-1])
            ops['行の削除'] += 1
        for c in added:
            new = spell[c].pop()
            if not split_op(new)[1]:
                unsupported.append(f'値の無い行は足せない: {name}')
                continue
            blk = need_block(path)
            if blk is not None:
                scalar_inserts.append((blk, key, new))
                ops['行の追加'] += 1

    for node in del_nodes:
        s, e = delete_span(body, node)
        edits.append((s, e, b''))

    def alive(nodes):
        return [n for n in nodes if id(n) not in deleted]

    def scalars(blk):
        return alive(n for n in blk.children if n.key is not None and n.children is None)

    for blk, key, opval in scalar_inserts:
        op, val = split_op(opval)
        same = alive(n for n in blk.children if n.key == key and n.children is None)
        rest = scalars(blk)
        anchor = same[-1] if same else (rest[-1] if rest else None)
        pos, text = make_insert(body, blk, anchor, (key, op, val), eol)
        edits.append((pos, pos, text))
    for blk, prov, val in vp_inserts:
        vps = alive(n for n in blk.children if is_vp_node(n))
        rest = scalars(blk)
        anchor = vps[-1] if vps else (rest[-1] if rest else None)
        stmt = (b'victory_points', b'=', [(None, None, prov), (None, None, val)])
        pos, text = make_insert(body, blk, anchor, stmt, eol)
        edits.append((pos, pos, text))
    for missing in sorted(new_roots):
        parent = new_roots[missing]
        subs = subtrees(tree_o, missing)
        if not subs:
            unsupported.append('足すブロックが MOD に見つからない: ' + b'/'.join(missing).decode('utf-8', 'replace'))
            continue
        kids = alive(parent.children)
        anchor = kids[-1] if kids else None
        srcs = find_blocks(parse_cst(ours), missing)
        if len(srcs) != len(subs):                        # 2 つの読み方で数が合わなければ，組み立て直す
            srcs = [None] * len(subs)
        for st, src in zip(subs, srcs):
            pos, text = make_insert(body, parent, anchor, st, eol, block_lines(ours, src) if src is not None else None)
            edits.append((pos, pos, text))
            ops['ブロックの追加'] += 1
    return edits, ops, unsupported


def merge_state(base_raw, ours_raw, theirs_raw, slots=None, stale='hold'):
    """1 本を載せ直す．out が None なら書き換えない (issues に理由)．"""
    base = mo.split_bom(base_raw)[1]
    ours = mo.split_bom(ours_raw)[1]
    bom, theirs = mo.split_bom(theirs_raw)
    tree_o, tree_t = mo.parse_tree(ours), mo.parse_tree(theirs)
    vb, vo, vt = kv_view(mo.parse_tree(base)), kv_view(tree_o), kv_view(tree_t)
    _, todo, issues = resolve(vb, vo, vt, slots, stale)
    if issues:
        return Result(None, [(k, d) for k, d, _ in issues], [], collections.Counter())
    root = parse_cst(theirs)
    if cst_as_tree(root) != tree_t:
        return Result(None, [('unsupported', '土台の解析結果が 2 つの方法で一致しない')], [], collections.Counter())
    edits, ops, unsupported = plan_edits(theirs, root, vb, vo, ours, tree_o, todo)
    if unsupported:
        return Result(None, [('unsupported', u) for u in unsupported], [], ops)
    try:
        out = apply_edits(theirs, edits)
    except EditOverlap as e:
        return Result(None, [('unsupported', str(e))], [], ops)
    return Result((mo.BOM if bom else b'') + out, [], verify(base, ours, theirs, out, slots, stale), ops)


# ---------------------------------------------------------------- 実行

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mod')
    ap.add_argument('base')
    ap.add_argument('theirs')
    ap.add_argument('tsv')
    ap.add_argument('--bucket', default='2c')
    ap.add_argument('--ours-rev', metavar='REV')
    ap.add_argument('--stale', choices=STALE_MODES, default='hold')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--overwrite', action='store_true')
    ap.add_argument('--report')
    ap.add_argument('--detail')
    ap.add_argument('--out-dir')
    ap.add_argument('--only')
    ap.add_argument('--verify-against', metavar='REV')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if a.verify_against and (a.apply or a.ours_rev):
        ap.error('--verify-against は --apply / --ours-rev と同時に使えない')

    rows = []
    with open(a.tsv, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['rel'].startswith('history/states/') or not r['bucket'].startswith(a.bucket) or r['kind'] != 'text':
                continue
            if a.only and not r['rel'].startswith(a.only):
                continue
            rows.append(r)

    slots = load_category_slots(a.theirs, a.mod)
    rev = a.verify_against or a.ours_rev
    stat = collections.Counter()
    kinds = collections.Counter()
    items = collections.Counter()
    ops_total = collections.Counter()
    out_rows, details = [], []
    for r in rows:
        rel = r['rel']
        mp = os.path.join(a.mod, rel.replace('/', os.sep))
        bp = mo.source_path(a.base, r['base_src'], rel)
        tp = mo.source_path(a.theirs, r['theirs_src'], rel)
        rec = dict(rel=rel, status='', issues='', ops='', lost_comments='', note='')
        out_rows.append(rec)
        if not (bp and tp and all(os.path.isfile(p) for p in (mp, bp, tp))):
            rec['status'] = 'missing'
            stat['実体が見つからない'] += 1
            continue
        work_raw, base_raw, theirs_raw = mo.read(mp), mo.read(bp), mo.read(tp)
        ours_raw = mo.git_show(a.mod, rev, rel) if rev else work_raw
        if ours_raw is None:
            rec['status'] = 'missing'
            stat[f'{rev} に無い'] += 1
            continue
        if a.verify_against:
            if ours_raw == work_raw:
                rec['status'] = 'untouched'
                stat['まだ取り込んでいない'] += 1
            else:
                probs = verify(*(mo.split_bom(x)[1] for x in (base_raw, ours_raw, theirs_raw, work_raw)), slots, a.stale)
                rec['status'] = 'ng' if probs else 'ok'
                rec['note'] = f'{len(probs)} 件' if probs else ''
                stat['検査に引っかかった' if probs else '検査を通った'] += 1
                if probs:
                    details.append((rel, probs))
            continue
        res = merge_state(base_raw, ours_raw, theirs_raw, slots, a.stale)
        rec['ops'] = ' '.join(f'{k}:{v}' for k, v in sorted(res.ops.items()))
        if res.out is None:
            ks = collections.Counter(k for k, _ in res.issues)
            rec['status'] = 'held'
            rec['issues'] = ' '.join(f'{k}:{v}' for k, v in sorted(ks.items()))
            if work_raw != ours_raw:
                rec['note'] = '作業ツリーのファイルは元と違う'
            stat['保留 (規則が要る)'] += 1
            for k, v in ks.items():
                kinds[k] += 1
                items[k] += v
            details.append((rel, [f'{k}: {d}' for k, d in res.issues]))
            continue
        if res.problems:
            rec['status'] = 'failed'
            rec['note'] = f'{len(res.problems)} 件'
            stat['書き込み後の検査に失敗 (書き換えない)'] += 1
            details.append((rel, res.problems))
            continue
        lost = lost_comments(*(mo.split_bom(x)[1] for x in (base_raw, ours_raw, res.out)))
        if lost:
            rec['lost_comments'] = str(len(lost))
            details.append((rel, ['引き継がれない MOD のコメント: ' + c.decode('utf-8', 'replace') for c in lost]))
        if a.out_dir:
            op = os.path.join(a.out_dir, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(op), exist_ok=True)
            with open(op, 'wb') as f:
                f.write(res.out)
        if res.out == work_raw:
            rec['status'] = 'unchanged'
            stat['いまのファイルと同じ (取り込み済み)'] += 1
        elif work_raw != ours_raw and not a.overwrite:
            rec['status'] = 'diverged'
            stat['作業ツリーのファイルが元とも結果とも違う (上書きしない)'] += 1
        elif a.apply:
            with open(mp, 'wb') as f:
                f.write(res.out)
            rec['status'] = 'applied'
            stat['書き換えた'] += 1
        else:
            rec['status'] = 'ready'
            stat['書き換えられる'] += 1
        if rec['status'] != 'diverged':
            ops_total.update(res.ops)

    if a.report:
        cols = ['rel', 'status', 'issues', 'ops', 'lost_comments', 'note']
        with open(a.report, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\t'.join(cols) + '\n')
            for rec in out_rows:
                f.write('\t'.join(str(rec[c]) for c in cols) + '\n')
    if a.detail:
        with open(a.detail, 'w', encoding='utf-8', newline='\n') as f:
            for rel, lines in details:
                f.write(f'## {rel} ({len(lines)} 件)\n')
                for ln in lines:
                    f.write('  ' + ln + '\n')
                f.write('\n')

    if a.verify_against:
        what = f' ({a.verify_against} を元にした検査のみ)'
    else:
        what = ' (書き換えあり)' if a.apply else ' (試算のみ)'
    src = f'，MOD の元は {rev}' if rev else ''
    print(f'対象 {len(rows)} 本{what}{src}，下げた・消した項目の扱い: {a.stale}')
    for k, v in sorted(stat.items()):
        print(f'  {v:5d}  {k}')
    if kinds:
        print('保留の理由 (本数 / 項目数．1 本に複数の理由があることがある):')
        for k, v in kinds.most_common():
            print(f'  {v:5d} / {items[k]:5d}  {k}')
    if ops_total:
        print('書き込む操作:')
        for k, v in ops_total.most_common():
            print(f'  {v:5d}  {k}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
