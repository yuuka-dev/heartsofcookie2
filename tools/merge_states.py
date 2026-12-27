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
         [--bucket 2c] [--ours-rev <git の版>] [--old <古い版のバニラ> ...] [--keep-old <キー,...>]
         [--take-vanilla <キー,...>]
         [--stale hold|mod|vanilla] [--conflict hold|mod] [--multi hold|merge|mod] [--moved hold|carry]
         [--canvas theirs|work]
         [--apply] [--overwrite] [--report <出力 TSV>] [--detail <理由などの出力先>]
         [--out-dir <下見用の出力先>] [--only <パスの前方一致>] [--verify-against <git の版>]

--apply を付けないと何も書き換えない (試算だけ)．
--ours-rev を付けると，MOD 側の元を作業ツリーではなく git の版から読む (例: v2.7.0)．
取り込んだ後でも同じ結果を作り直せるので，普段はこれを付ける．

古い版のバニラ (--old):
  MOD のファイルは基準より古いバニラを元にしていることがある．その場合，バニラが後から変えた項目が，
  3 者を比べるだけでは「MOD が変えた」ように見える．--old で古い版のバニラのフォルダを渡すと，
  項目ごとに，MOD の値の元になった版を探す (ステートは ID で対応させる)．
    - MOD の値が，どれかの版のバニラと同じ -> MOD は直していない -> 現行バニラの値にする
    - どの版とも違う                        -> MOD が直した       -> MOD の変更として扱う
      (下げた・消したなら stale，バニラも変えていれば conflict の規則に従う)
    - 中核州のように行を並べて足し合わせる項目は，MOD の値に最も近い版との差 (足した値・消した値) を
      MOD の変更と見なす
  --keep-old で名前を挙げたキーは，古い版と同じ値でも MOD の値として扱う
  (例: infrastructure．MOD が最大レベルを古い版と同じ 10 のままにしている)．

--take-vanilla で名前を挙げたキーは，MOD が変えていても現行バニラの値にする
(例: local_supplies．MOD が全部のファイルに 0 を入れている)．

バニラが名前を変えたステート (仕分けの 2e):
  同じ名前のファイルが現行バニラに無い行は，同じ ID の現行バニラのファイルを探し，その名前で書き出す．
  古い名前のファイルは消す (残すと，同じ ID のステートが 2 つ読み込まれる)．

次のどれかに当たるファイルは，規則が要るので書き換えない (保留)．
  conflict   : 値を 1 つしか持てない項目を，MOD とバニラが別の値にした (--conflict mod で MOD の値にする)
  multi      : 値を複数持てる項目 (中核州など) を，MOD とバニラの両方が変えた
               (--multi mod で MOD の値，--multi merge で値ごとの足し引きにする)
  moved      : MOD が値を入れた州を，バニラが別のステートへ移した
               (--moved carry で，移った先のステートに MOD の値を持っていく)
  ownership  : MOD が所有国を変えたステートに，バニラが別の国への譲渡などを足した
               (--ownership mod で，その譲渡だけを入れない)
  stale      : MOD が基準より下げた・消した項目がある (--stale mod で MOD の値，vanilla で現行バニラの値にする)
  provinces  : MOD が州の一覧を変えた
  unsupported: この道具では安全に書き込めない形だった

数の書き方だけの違い (5 と 5.000) は，変更として扱わない．

州が移った項目を持っていく (--moved carry):
  州ごとの建物 (history/buildings/<州>) と勝利点で，MOD が直した値のある州が現行バニラでは別のステートにあるとき，
  元のステートからはその項目を外し，移った先のステートの上書きファイルを作って，そこに MOD の値を入れる．
  移った先のファイルは，現行バニラのファイルに，持ってきた項目だけを書き込んだもの (ほかは 1 バイトも変えない)．
  先に移った先を作り，作れたときだけ元のステートを書き換える．次のときは持っていかず，保留にする．
    - 移った先のステートを，MOD が元から上書きしている (仕分けの一覧にある)
    - その州が，現行バニラのどのステートにも無い
    - 移った先の値をバニラも変えている (--conflict mod なら MOD の値にする)
    - 日付つきのブロックなど，history/buildings と勝利点のほかにある項目
  移った先が既に MOD と同じ値なら，上書きファイルは作らない．

別の国への譲渡を入れない (--ownership mod):
  MOD が所有国を変えたステートで，領有に関わる項目 (owner, controller, transfer_state_to, <国> = { transfer_state } など) に
  バニラが別の国への譲渡を足しているとき，その項目はバニラの変更を入れず，MOD の元の値のままにする
  (MOD の所有国への譲渡だけは足す)．同じブロックにあるほかの項目 (中核州の足し引きなど) は，ほかと同じ決まりで入る．
  譲渡を外すと条件 (limit) だけが残るブロックになるときは，書き換えない (unsupported)．

土台 (--canvas):
  theirs (既定): 現行バニラのファイルに，MOD の変更を書き込む．バニラが形を変えたファイル向け．
  work         : 作業ツリーのファイルを土台にして，あるべき値と違う項目だけを直す．書式とコメントはそのまま残る．
                 バニラが変えていないファイル (2a) や，行単位で取り込み済みのファイル (2b) 向け．
                 あるべき値と同じなら，何も書き換えない．

書き込んだ結果は，読み直して「あるべき値」と項目ごとに突き合わせる (verify)．
--verify-against を付けると，マージはせず，いまの MOD のファイルを同じ方法で検査する．
MOD 側の元は git の版から取る (例: --verify-against v2.7.0)．規則と古い版の指定は，取り込んだときと同じにする．
元のままで決まりどおりのファイルは「元のままで足りている」，元のままで決まりと違うファイルは「まだ取り込んでいない」と出る．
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
# skipped は，入れなかった別の国への譲渡 ((項目, 値の並び) の並び)
Result = collections.namedtuple('Result', 'out issues problems ops carry skipped')
Result.__new__.__defaults__ = ((), ())
# 移った先のステートへ持っていく項目．prov は州，pk は (パス, キー)，value は MOD の値，base は MOD の元になった版の値
Carry = collections.namedtuple('Carry', 'prov pk value base desc')
# 値の書き方やブロックを借りる元 (MOD や現行バニラ)．body は BOM を外した中身，tree は mo.parse_tree，view は kv_view
Donor = collections.namedtuple('Donor', 'body tree view')

_WS = frozenset(b' \t\r\n\x0b\x0c')
_OPCH = frozenset(b'=<>!')
_STOP = frozenset(b' \t\r\n\x0b\x0c{}=<>!"#')
VP_RE = re.compile(rb'^victory_points\[(\d+)\]$')
NUM_RE = re.compile(rb'^\d+$')
OWNER_KEY = ((b'state', b'history'), b'owner')
PROV_KEY = ((b'state',), b'provinces')
TRANSFER_KEYS = {b'owner', b'controller', b'transfer_state_to', b'set_state_owner_to', b'set_state_controller_to'}
# 行を並べると足し合わさるキー (値が 1 つずつでも，置き換えではなく足し引きとして扱う)
ADDITIVE_KEYS = {b'add_core_of', b'add_claim_by', b'remove_core_of', b'remove_claim_by', b'provinces', b'<item>'}
NUMBER_RE = re.compile(rb'^([=<>!]*)(-?\d+(?:\.\d+)?)$')
STALE_MODES = ('hold', 'mod', 'vanilla')
CONFLICT_MODES = ('hold', 'mod')
MULTI_MODES = ('hold', 'merge', 'mod')
MOVED_MODES = ('hold', 'carry')
OWNERSHIP_MODES = ('hold', 'mod')
CANVAS_MODES = ('theirs', 'work')
ID_KEY = ((b'state',), b'id')
# 規則．stale: 下げた・消した項目，conflict: 双方が別の値にした項目，multi: 値を複数持てる項目を双方が変えた，
# keep_old: 古い版と同じ値でも MOD の値として扱うキーの名前，take_vanilla: MOD が変えていても現行バニラの値にするキーの名前，
# moved: 州が別のステートへ移った項目，ownership: MOD が所有国を変えたステートにバニラが足した，別の国への譲渡
Rules = collections.namedtuple('Rules', 'stale conflict multi keep_old take_vanilla moved ownership')
Rules.__new__.__defaults__ = ('hold', 'hold', 'hold', (), (), 'hold', 'hold')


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
    """項目の値を，比べる形にして並べたもの．

    足し合わせるキー (中核州，州の一覧など) は並びを問わないので，整列する．
    それ以外は，ファイルに書いてある順のまま．同じキーが 2 行あるとき，ゲームがどちらの行を使うかは
    並びで決まるので，並びが違えば別の値として扱う．
    """
    vals = [canon(v) for v in view.get(pk, [])]
    return sorted(vals) if pk[1] in ADDITIVE_KEYS else vals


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


def distance(a, b):
    """値の並び 2 つの違いの大きさ (片方にしか無い値の個数)．"""
    ca, cb = collections.Counter(a), collections.Counter(b)
    return sum(((ca - cb) + (cb - ca)).values())


def is_multi(key, *values):
    """値を複数持てる項目か．足し合わせるキーか，実際に値が 2 つ以上あれば，そう扱う．"""
    return key in ADDITIVE_KEYS or any(len(v) > 1 for v in values)


def effective_base(pk, o, b, olds):
    """MOD の値 o の元になったバニラの値を，基準 b と古い版の中から選ぶ．戻り値は (値の並び, 版の名前)．

    基準を選んだときの名前は None．olds は (版の名前, その版での項目の見え方) の並び．
    - MOD と同じ値の版があれば，それを選ぶ (MOD は直していない)．
    - 無ければ，値を 1 つしか持てない項目は基準のまま (MOD が直した)．古い版にその項目が無いだけで，
      「MOD が足した」とは見なさない．
    - 値を複数持てる項目は，MOD の値に最も近い版を選ぶ (MOD が足した値・消した値を，その版との差で見る)．
    同点なら基準を，次に olds で先に渡した版を優先する．
    """
    best, name, bd = b, None, distance(o, b)
    for ver, view in olds:
        c = cvals(view, pk)
        d = distance(o, c)
        if d < bd and (d == 0 or is_multi(pk[1], o, b, c)):
            best, name, bd = c, ver, d
    return best, name


def merge_counts(b, o, t):
    """値を複数持てる項目の 3 者マージ．値ごとに個数で決める (MOD が変えていなければ現行，変えていれば MOD)．"""
    cb, co, ct = collections.Counter(b), collections.Counter(o), collections.Counter(t)
    res = collections.Counter()
    for x in set(cb) | set(co) | set(ct):
        n = ct[x] if co[x] == cb[x] else co[x]
        if n > 0:
            res[x] = n
    return sorted(res.elements())


def key_name(key):
    """--keep-old などで使うキーの名前．勝利点は州によらず victory_points．"""
    return b'victory_points' if VP_RE.match(key) else key


def make_rules(rules):
    r = Rules(**rules)
    if (r.stale not in STALE_MODES or r.conflict not in CONFLICT_MODES or r.multi not in MULTI_MODES
            or r.moved not in MOVED_MODES or r.ownership not in OWNERSHIP_MODES):
        raise ValueError(f'規則の指定が正しくない: {r}')
    def keys(names):
        return frozenset(k.encode('utf-8') if isinstance(k, str) else k for k in names)

    return r._replace(keep_old=keys(r.keep_old), take_vanilla=keys(r.take_vanilla))


def carriable(path, key, prov):
    """移った先のステートへ，そのまま持っていける項目か．日付つきのブロックや条件の中の項目は持っていかない．"""
    if VP_RE.match(key):
        return path == (b'state', b'history')
    return path == (b'state', b'history', b'buildings', prov)


def foreign_transfers(path, key, o, t, owner):
    """バニラが足した値のうち，ステートを owner 以外の国へ移すもの (個数つき)．

    o は MOD の元になった値，t は現行バニラの値 (どちらも比べる形)．領有に関わらない項目なら空．
    <国> = { transfer_state = PREV } は，ブロックの名前が移す先の国．
    """
    added = collections.Counter(t) - collections.Counter(o)
    if key in TRANSFER_KEYS:
        return collections.Counter({v: n for v, n in added.items() if v.lstrip(b'=') != owner})
    if key == b'transfer_state' and path and path[-1] != owner:
        return added
    return collections.Counter()


def without_foreign(o, t, foreign):
    """別の国への譲渡を入れないときの値．MOD の元の値 o に，バニラが足した値のうち foreign でないものだけを足す．

    バニラが元の値を別の国への譲渡に書き換えていても，元の値が残る．並びは，元の値，足した値 (現行の順) の順．
    """
    safe = (collections.Counter(t) - collections.Counter(o)) - foreign
    out = list(o)
    for v in t:
        if safe[v] > 0:
            safe[v] -= 1
            out.append(v)
    return out


def resolve(vb, vo, vt, slots=None, olds=(), carry=None, skipped=None, **rules):
    """項目ごとに結果を決める．戻り値は (あるべき値, 土台に書き込む項目, 保留の理由, MOD が変えた項目の出どころ)．

    あるべき値      : {(パス, キー): 比べる形の値の並び}．保留の項目は入らない．
    書き込む項目    : 土台 (現行バニラ) の値を，あるべき値に直す必要がある項目の (パス, キー) のリスト．
    保留の理由      : (種類, 説明, (パス, キー)) のリスト．1 つでもあれば，そのファイルは書き換えない．
    出どころ        : {(パス, キー): (版の名前か None, 'old' か 'mod')}．MOD の値が基準と違う項目について，
                      'old' はその版のバニラと同じ値 (MOD は直していない)，'mod' は MOD が直した値．
    olds            : (版の名前, その版での同じステートの見え方) の並び．新しい版から順に渡す．
    carry           : 移った先のステートへ持っていく項目 (Carry) を足していくリスト．moved='carry' のときに使う．
                      渡さなければ，持っていく先が無いので，その項目は保留にする．
    skipped         : 入れなかった別の国への譲渡を (項目, 値の並び) で足していくリスト．ownership='mod' のときに使う．
    rules           : Rules の項目 (stale / conflict / multi / keep_old / take_vanilla / moved / ownership)．
    """
    r = make_rules(rules)
    exp, todo, issues, origin = {}, [], [], {}
    t_provs = set(vt.get(PROV_KEY, []))

    def base_of(pk):
        """(項目の基準の値, 版の名前)．MOD の値に最も近い版のバニラを基準にする．"""
        b0, o = cvals(vb, pk), cvals(vo, pk)
        if o == b0 or not olds or key_name(pk[1]) in r.keep_old:
            return b0, None
        return effective_base(pk, o, b0, olds)

    mod_owner = None
    if cvals(vo, OWNER_KEY) != base_of(OWNER_KEY)[0] and len(vo.get(OWNER_KEY, [])) == 1:
        mod_owner = vo[OWNER_KEY][0].lstrip(b'=')
    for pk in sorted(set(vb) | set(vo) | set(vt)):
        path, key = pk
        b0, o, t = cvals(vb, pk), cvals(vo, pk), cvals(vt, pk)
        b, ver = base_of(pk)
        desc = f'{label(pk)}: 基準 {fmt(b0)} / MOD {fmt(o)} / 現行 {fmt(t)}'
        if ver is not None:
            desc += f' / {ver} では {fmt(b)}'
        if o != b0:
            origin[pk] = (ver, 'old' if o == b else 'mod')
        if key_name(key) in r.take_vanilla:               # MOD が変えていても，現行バニラの値にするキー
            exp[pk] = t
            continue
        if o == b:                                        # MOD は直していない: 現行のまま
            exp[pk] = t
            if mod_owner is not None and t != o:          # MOD の元の版より後に，バニラが足したもの
                foreign = foreign_transfers(path, key, o, t, mod_owner)
                if foreign and r.ownership == 'hold':
                    issues.append(('ownership', desc + f' (MOD の所有国は {mod_owner.decode()})', pk))
                elif foreign:                             # 別の国への譲渡は入れない．この項目は MOD の元の値のまま
                    exp[pk] = without_foreign(o, t, foreign)
                    todo.append(pk)
                    if skipped is not None:
                        skipped.append((pk, sorted(foreign.elements())))
            continue
        if key == b'provinces':
            issues.append(('provinces', desc, pk))
            continue
        if o == t:                                        # 現行が既に MOD と同じ
            exp[pk] = t
            continue
        pv = prov_of(path, key)
        if pv is not None and o and pv not in t_provs:
            if r.moved == 'carry' and carry is not None and not t and carriable(path, key, pv):
                carry.append(Carry(pv, pk, o, b, desc))   # このステートからは外す (あるべき値に入れない)
                continue
            issues.append(('moved', desc, pk))
            continue
        if t != b:                                        # MOD もバニラも変えた
            if is_multi(key, b, o, t):
                if r.multi == 'hold':
                    issues.append(('multi', desc, pk))
                    continue
                # 足し引きできるのは，足し合わせるキーだけ．同じキーが 2 行あるだけの項目は，MOD の並びのまま
                exp[pk] = merge_counts(b, o, t) if r.multi == 'merge' and key in ADDITIVE_KEYS else o
            else:
                if r.conflict == 'hold':
                    issues.append(('conflict', desc, pk))
                    continue
                exp[pk] = o
            if exp[pk] != t:
                todo.append(pk)
            continue
        why = stale_reason(key, b, o, slots)              # ここから先は MOD だけが変えた項目
        if why and r.stale == 'hold':
            issues.append(('stale', f'{desc} ({why})', pk))
            continue
        if why and r.stale == 'vanilla':
            exp[pk] = t
            continue
        exp[pk] = o
        todo.append(pk)
    return {pk: v for pk, v in exp.items() if v}, todo, issues, origin


def classify(vb, vo, vt, slots=None, olds=(), **rules):
    """規則が要る項目を (種類, 説明) のリストで返す．空なら，そのまま載せ直せる．"""
    return [(kind, desc) for kind, desc, _ in resolve(vb, vo, vt, slots, olds, **rules)[2]]


def verify(base, ours, theirs, out, slots=None, olds=(), carry=None, **rules):
    """書き込んだ結果 out を検査する．問題の説明のリストを返す (空なら問題なし)．引数は BOM を外した中身．

    carry は resolve と同じ (移った先へ持っていく項目の受け取り先)．
    """
    vb, vo, vt, vm = (kv_view(mo.parse_tree(x)) for x in (base, ours, theirs, out))
    exp, _, issues, _ = resolve(vb, vo, vt, slots, olds, carry, **rules)
    problems = [f'規則が要る項目 ({kind}): {desc}' for kind, desc, _ in issues]
    skip = {pk for _, _, pk in issues}
    for pk in sorted((set(exp) | set(vm)) - skip):
        e, g = exp.get(pk, []), cvals(vm, pk)
        if e != g:
            problems.append(f'{label(pk)}: あるべき値 {fmt(e)} / 結果 {fmt(g)}')
    if mo.brace_balance(out) != mo.brace_balance(theirs):
        problems.append(f'括弧の数が土台と違う (土台 {mo.brace_balance(theirs)} / 結果 {mo.brace_balance(out)})')
    return problems


def state_id(view):
    """見え方からステートの ID を取る．無ければ None．"""
    vals = view.get(ID_KEY, [])
    m = NUM_RE.match(vals[0].lstrip(b'=')) if len(vals) == 1 else None
    return int(m.group(0)) if m else None


def load_state_views(root):
    """バニラのフォルダの history/states を全部読み，{ステートの ID: 見え方} にする．"""
    d = os.path.join(root, 'history', 'states')
    views = {}
    for name in sorted(os.listdir(d)):
        if name.lower().endswith('.txt'):
            view = kv_view(mo.parse_tree(mo.split_bom(mo.read(os.path.join(d, name)))[1]))
            sid = state_id(view)
            if sid is not None and sid not in views:
                views[sid] = view
    return views


def state_files(root, views=None):
    """バニラのフォルダの history/states を全部読み，{ステートの ID: ファイルのパス} にする．

    同じ ID のファイルが複数あれば，名前の順で最初のものを使う (load_state_views と同じ)．
    views に辞書を渡すと，{ファイルのパス: 見え方} を入れる．
    """
    d = os.path.join(root, 'history', 'states')
    files = {}
    for name in sorted(os.listdir(d)):
        if name.lower().endswith('.txt'):
            path = os.path.join(d, name)
            v = kv_view(mo.parse_tree(mo.split_bom(mo.read(path))[1]))
            sid = state_id(v)
            if sid is not None and sid not in files:
                files[sid] = path
                if views is not None:
                    views[path] = v
    return files


def version_key(name):
    """フォルダ名 (1.10.8 など) を，版の順に並べるためのキーにする．"""
    return [int(x) for x in re.findall(r'\d+', name)]


def load_old_versions(roots):
    """古い版のバニラを読む．戻り値は (版の名前, {ステートの ID: 見え方}) の並び (新しい版から)．"""
    vers = [(os.path.basename(os.path.normpath(r)), load_state_views(r)) for r in roots]
    return sorted(vers, key=lambda x: version_key(x[0]), reverse=True)


def olds_for(versions, view):
    """あるステートについて，古い版での見え方を集める．その版に無いステートは飛ばす．"""
    sid = state_id(view)
    return [(name, views[sid]) for name, views in versions if sid in views]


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


def prune(children, path, keep):
    """mo.parse_tree の木のうち，keep にある項目だけを残す．戻り値は (残した木, 何かを落としたか)．"""
    out, dropped = [], False
    for k, op, v in children:
        if isinstance(v, list) and not _leaf_block(k, v):
            sub, d = prune(v, path + (mo.fold_key(k),), keep)
            dropped = dropped or d or not sub
            if sub:
                out.append((k, op, sub))
            continue
        if isinstance(v, list):
            pk = (path, b'provinces') if k == b'provinces' else (path, b'victory_points[' + v[0][2] + b']')
        else:
            pk = (path, b'<item>' if k is None else k)
        if pk in keep:
            out.append((k, op, v))
        else:
            dropped = True
    return out, dropped


def has_limit(children):
    """条件 (limit) を含むブロックか．中の一部だけを書くと，条件が変わってしまう．"""
    return any(isinstance(v, list) and (mo.fold_key(k) == b'limit' or has_limit(v)) for k, _, v in children)


def plan_list_edits(body, node, remove, add):
    """値の並び (州の一覧) から remove を消し，add を足す編集を作る．(編集, 見つからなかった値の数)

    remove は比べる形，add は書く文字のまま．変えた行は，値の間を空白 1 つにそろえる．
    """
    lines = {}                                            # 行の先頭の位置 -> その行にある値
    for c in node.children:
        lines.setdefault(line_start(body, c.start), []).append(c)
    remove = collections.Counter(remove)
    last = max(lines) if lines else None
    edits = []
    for ls in sorted(lines):
        items, kept = lines[ls], []
        for c in items:
            if remove[canon(c.value)] > 0:
                remove[canon(c.value)] -= 1
            else:
                kept.append(c.value)
        vals = kept + (list(add) if ls == last else [])
        if len(vals) == len(items) and len(kept) == len(items):
            continue
        s, e = items[0].start, items[-1].end
        le = line_end(body, e)
        if not vals and body[ls:s].strip() == b'' and body[e:le].strip() == b'':
            edits.append((ls, le + 1 if le < len(body) else le, b''))      # その行には何も残らない
        else:
            edits.append((s, e, b' '.join(vals)))
    if not lines and add:
        edits.append((node.open + 1, node.open + 1, b' ' + b' '.join(add) + b' '))
    return edits, sum(remove.values())


def plan_edits(body, root, vc, donors, exp, todo):
    """todo の項目について，土台の値を「あるべき値」exp に直す編集を作る．(編集, 操作の数, 書き込めない理由)

    body, root: 土台と，その位置つきの木．vc: 土台での項目の見え方．
    donors    : 値の書き方やブロックを借りる元 (Donor) の並び．先のものを優先する．
    足す値は，donors にある書き方のまま書く．土台に無いブロックは，中身があるべき値と合う donor から写す．
    中身が全部 todo なら書き方ごと (コメントも) 写し，一部だけなら，その項目だけで組み立て直す．
    """
    eol = mo.dominant_eol(body)
    edits, ops, unsupported = [], collections.Counter(), []
    deleted, replaced, del_nodes = set(), set(), []
    scalar_inserts, vp_inserts, new_roots = [], [], {}

    def need_block(path):
        """書き込み先のブロック．土台に無ければ「ブロックごと足す」対象にして None を返す．"""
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
            else:
                new_roots[path[:i]] = parents[0]
            return None
        return None

    for pk in todo:
        path, key = pk
        b = vc.get(pk, [])                                # 土台の値．元の書き方のまま
        want = exp.get(pk, [])                            # あるべき値．比べる形
        spell = collections.defaultdict(list)             # 比べる形 -> 借りる元での書き方
        for d in donors:
            for x in d.view.get(pk, []):
                spell[canon(x)].append(x)

        def spelled(c):
            return spell[c].pop(0) if spell[c] else c

        name = label(pk)
        if key == b'<item>':
            unsupported.append(f'この形の変更は書き込めない: {name}')
            continue
        blocks = find_blocks(root, path)
        cb, co = collections.Counter(canon(x) for x in b), collections.Counter(want)
        removed = sorted((cb - co).elements())            # 比べる形
        added = sorted((co - cb).elements())
        if key == b'provinces':
            lists = [n for blk in blocks for n in blk.children
                     if n.key == b'provinces' and n.children is not None and _is_items_cst(n.children)]
            if len(lists) != 1:
                unsupported.append(f'州の一覧を書き込めない: {name}')
                continue
            list_edits, left = plan_list_edits(body, lists[0], removed, [spelled(c) for c in added])
            if left:
                unsupported.append(f'消す州が土台に見つからない: {name}')
                continue
            edits.extend(list_edits)
            if removed:
                ops['州の削除'] += len(removed)
            if added:
                ops['州の追加'] += len(added)
            continue
        m = VP_RE.match(key)
        if m:
            prov = m.group(1)
            nodes = [n for blk in blocks for n in blk.children if is_vp_node(n) and n.children[0].value == prov]
            if len(b) > 1 or len(want) > 1 or (b and len(nodes) != 1):
                unsupported.append(f'同じ州の勝利点が複数ある: {name}')
            elif b and want:
                vtok = nodes[0].children[1].vtok
                edits.append((vtok.start, vtok.end, spelled(want[0])))
                ops['勝利点の変更'] += 1
            elif b:
                deleted.add(id(nodes[0]))
                del_nodes.append(nodes[0])
                ops['勝利点の削除'] += 1
            else:
                blk = need_block(path)
                if blk is not None:
                    vp_inserts.append((blk, prov, spelled(want[0])))
                    ops['勝利点の追加'] += 1
            continue
        cands = [n for blk in blocks for n in blk.children if n.key == key and n.children is None]

        if key not in ADDITIVE_KEYS and (len(b) > 1 or len(want) > 1):
            # 同じキーが複数行ある: 並びもあるべき値のとおりにする．前から順に値を置き換え，余りは消し，足りなければ後ろに足す
            if len(cands) != len(b):
                unsupported.append(f'同じキーの行を数えられない: {name}')
                continue
            for i, w in enumerate(want):
                new = spelled(w)
                if i >= len(cands):
                    if not split_op(new)[1]:
                        unsupported.append(f'値の無い行は足せない: {name}')
                        continue
                    blk = need_block(path)
                    if blk is not None:
                        scalar_inserts.append((blk, key, new))
                        ops['行の追加'] += 1
                    continue
                n = cands[i]
                if canon(n.op + n.value) == w:
                    continue
                op_new, val_new = split_op(new)
                if n.vtok is None or op_new != n.op or not val_new:
                    unsupported.append(f'値を置き換えられない: {name} ({fmt([canon(n.op + n.value)])} -> {fmt([new])})')
                    continue
                replaced.add(id(n))
                edits.append((n.vtok.start, n.vtok.end, val_new))
                ops['値の置き換え'] += 1
            for n in cands[len(want):]:
                deleted.add(id(n))
                del_nodes.append(n)
                ops['行の削除'] += 1
            continue

        def pick(old):
            return [n for n in cands if canon(n.op + n.value) == old and id(n) not in deleted and id(n) not in replaced]

        while removed and added:                          # 1 つ消して 1 つ足す = その場で値を置き換える
            old, new = removed.pop(0), spelled(added.pop(0))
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
            new = spelled(c)
            if not split_op(new)[1]:
                unsupported.append(f'値の無い行は足せない: {name}')
                continue
            blk = need_block(path)
            if blk is not None:
                scalar_inserts.append((blk, key, new))
                ops['行の追加'] += 1

    # 中身をすべて消すことになったブロックは，ブロックごと消す (空の枠や，条件だけの if を残さない)．
    # 何かを足す先のブロックは残す．
    targets = {id(blk) for blk, _, _ in scalar_inserts} | {id(blk) for blk, _, _ in vp_inserts}
    targets |= {id(blk) for blk in new_roots.values()}

    def is_block(n):
        return n.children is not None and not _leaf_node(n)

    def sweep(blk):
        for c in blk.children:
            if is_block(c):
                sweep(c)
        if blk is not root and blk.children and id(blk) not in targets and all(id(c) in deleted for c in blk.children):
            deleted.add(id(blk))
            ops['ブロックの削除'] += 1

    def tops(blk):
        """消す文のうち，いちばん外側のもの (中の文は，外側と一緒に消える)．"""
        out = []
        for c in blk.children:
            if id(c) in deleted:
                out.append(c)
            elif is_block(c):
                out += tops(c)
        return out

    def hollow(blk, path):
        """文を消した結果，条件 (limit) だけが残るブロックのパス．何もしないブロックになるので，書かない．"""
        out = []
        for c in blk.children:
            if is_block(c) and id(c) not in deleted:
                out += hollow(c, path + (mo.fold_key(c.key),))
        kids = [c for c in blk.children if id(c) not in deleted]
        if (blk is not root and id(blk) not in targets and kids and len(kids) != len(blk.children)
                and all(is_block(c) and mo.fold_key(c.key) == b'limit' for c in kids)):
            out.append(path)
        return out

    if del_nodes:
        sweep(root)
        for path in hollow(root, ()):
            unsupported.append('文を消すと，条件だけが残るブロックになる: ' + b'/'.join(path).decode('utf-8', 'replace'))
    for node in tops(root):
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
    keep = set(todo)
    csts = {}
    for missing in sorted(new_roots):
        parent = new_roots[missing]
        where = b'/'.join(missing).decode('utf-8', 'replace')
        under = [pk for pk in keep if pk[0][:len(missing)] == missing]
        hit = [i for i, d in enumerate(donors) if subtrees(d.tree, missing)
               and all(cvals(d.view, pk) == exp.get(pk, []) for pk in under)]
        if not hit:
            unsupported.append(f'足すブロックの中身を，MOD と現行バニラのどちらか一方から写せない: {where}')
            continue
        donor = donors[hit[0]]
        subs = subtrees(donor.tree, missing)
        kids = alive(parent.children)
        anchor = kids[-1] if kids else None
        if hit[0] not in csts:
            csts[hit[0]] = parse_cst(donor.body)
        srcs = find_blocks(csts[hit[0]], missing)
        if len(srcs) != len(subs):                        # 2 つの読み方で数が合わなければ，組み立て直す
            srcs = [None] * len(subs)
        for (k, op, v), src in zip(subs, srcs):
            kept, dropped = prune(v, missing, keep)
            if not kept:
                continue                                  # このブロックには書き込む項目が無い
            if dropped and (b'limit' in missing or has_limit(v)):
                unsupported.append(f'条件つきのブロックは，一部だけを書き込めない: {where}')
                continue
            lines = block_lines(donor.body, src) if src is not None and not dropped else None
            pos, text = make_insert(body, parent, anchor, (k, op, kept), eol, lines)
            edits.append((pos, pos, text))
            ops['ブロックの追加'] += 1
    return edits, ops, unsupported


def merge_state(base_raw, ours_raw, theirs_raw, slots=None, olds=(), canvas_raw=None, **rules):
    """1 本を載せ直す．out が None なら書き換えない (issues に理由)．olds と rules は resolve と同じ．

    canvas_raw: 書き込む土台．None なら現行バニラ (theirs_raw)．作業ツリーのファイルを渡すと，
                その書式とコメントを保ったまま，あるべき値と違う項目だけを直す．
    """
    base = mo.split_bom(base_raw)[1]
    ours = mo.split_bom(ours_raw)[1]
    theirs = mo.split_bom(theirs_raw)[1]
    bom, canvas = mo.split_bom(theirs_raw if canvas_raw is None else canvas_raw)
    tree_o, tree_t = mo.parse_tree(ours), mo.parse_tree(theirs)
    tree_c = tree_t if canvas_raw is None else mo.parse_tree(canvas)
    vb, vo, vt, vc = kv_view(mo.parse_tree(base)), kv_view(tree_o), kv_view(tree_t), kv_view(tree_c)
    carry, skipped = [], []
    exp, _, issues, _ = resolve(vb, vo, vt, slots, olds, carry, skipped, **rules)
    if issues:
        return Result(None, [(k, d) for k, d, _ in issues], [], collections.Counter())
    todo = sorted(pk for pk in set(exp) | set(vc) if cvals(vc, pk) != exp.get(pk, []))
    root = parse_cst(canvas)
    if cst_as_tree(root) != tree_c:
        return Result(None, [('unsupported', '土台の解析結果が 2 つの方法で一致しない')], [], collections.Counter())
    donors = (Donor(ours, tree_o, vo), Donor(theirs, tree_t, vt))
    edits, ops, unsupported = plan_edits(canvas, root, vc, donors, exp, todo)
    if unsupported:
        return Result(None, [('unsupported', u) for u in unsupported], [], ops)
    try:
        out = apply_edits(canvas, edits)
    except EditOverlap as e:
        return Result(None, [('unsupported', str(e))], [], ops)
    return Result((mo.BOM if bom else b'') + out, [], verify(base, ours, theirs, out, slots, olds, [], **rules), ops,
                  tuple(carry), tuple(skipped))


def carry_expected(vt, items):
    """移った先のステートのあるべき値．現行バニラの値に，持ってきた項目を重ねる．(あるべき値, 問題の説明)"""
    exp = {pk: cvals(vt, pk) for pk in vt if vt[pk]}
    seen, clash = {}, []
    for pk, value, _ in items:
        if pk in seen and seen[pk] != list(value):
            clash.append(f'{label(pk)}: 持っていく値が 2 つある ({fmt(seen[pk])} と {fmt(value)})')
        seen[pk] = list(value)
        exp[pk] = list(value)
    return exp, clash


def verify_carry(theirs_raw, items, out_raw):
    """移った先のファイル out を検査する．現行バニラと違ってよいのは，持ってきた項目だけ．問題の説明のリストを返す．"""
    theirs, out = mo.split_bom(theirs_raw)[1], mo.split_bom(out_raw)[1]
    vt, vm = kv_view(mo.parse_tree(theirs)), kv_view(mo.parse_tree(out))
    exp, problems = carry_expected(vt, items)
    for pk in sorted(set(exp) | set(vm)):
        e, g = exp.get(pk, []), cvals(vm, pk)
        if e != g:
            problems.append(f'{label(pk)}: あるべき値 {fmt(e)} / 結果 {fmt(g)}')
    if mo.brace_balance(out) != mo.brace_balance(theirs):
        problems.append(f'括弧の数が土台と違う (土台 {mo.brace_balance(theirs)} / 結果 {mo.brace_balance(out)})')
    return problems


def carry_to(theirs_raw, items):
    """移った先のステート (現行バニラのファイル) に，持ってきた項目を書き込む．out が None なら書けない (issues に理由)．

    items: (項目, MOD の値, 値の書き方を借りる MOD のファイルの中身) の並び．
    """
    bom, canvas = mo.split_bom(theirs_raw)
    tree = mo.parse_tree(canvas)
    vt = kv_view(tree)
    exp, clash = carry_expected(vt, items)
    if clash:
        return Result(None, [('unsupported', c) for c in clash], [], collections.Counter())
    todo = sorted(pk for pk in set(exp) | set(vt) if cvals(vt, pk) != exp.get(pk, []))
    root = parse_cst(canvas)
    if cst_as_tree(root) != tree:
        return Result(None, [('unsupported', '土台の解析結果が 2 つの方法で一致しない')], [], collections.Counter())
    donors = []
    for raw in dict.fromkeys(raw for _, _, raw in items):
        body = mo.split_bom(raw)[1]
        t = mo.parse_tree(body)
        donors.append(Donor(body, t, kv_view(t)))
    donors.append(Donor(canvas, tree, vt))
    edits, ops, unsupported = plan_edits(canvas, root, vt, tuple(donors), exp, todo)
    if unsupported:
        return Result(None, [('unsupported', u) for u in unsupported], [], ops)
    try:
        out = apply_edits(canvas, edits)
    except EditOverlap as e:
        return Result(None, [('unsupported', str(e))], [], ops)
    out = (mo.BOM if bom else b'') + out
    return Result(out, [], verify_carry(theirs_raw, items, out), ops)


# ---------------------------------------------------------------- 実行

def add_rule_options(ap):
    """規則と古い版の指定を足す．同じ指定を使うほかの道具 (states_children.py) と共通．"""
    ap.add_argument('--old', action='append', default=[], metavar='ROOT')
    ap.add_argument('--keep-old', default='', metavar='KEYS')
    ap.add_argument('--take-vanilla', default='', metavar='KEYS')
    ap.add_argument('--stale', choices=STALE_MODES, default='hold')
    ap.add_argument('--conflict', choices=CONFLICT_MODES, default='hold')
    ap.add_argument('--multi', choices=MULTI_MODES, default='hold')
    ap.add_argument('--moved', choices=MOVED_MODES, default='hold')
    ap.add_argument('--ownership', choices=OWNERSHIP_MODES, default='hold')


def rules_of(a):
    """コマンドラインの指定を，resolve に渡す規則にする．"""
    return dict(stale=a.stale, conflict=a.conflict, multi=a.multi, keep_old=tuple(k for k in a.keep_old.split(',') if k),
                take_vanilla=tuple(k for k in a.take_vanilla.split(',') if k), moved=a.moved, ownership=a.ownership)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mod')
    ap.add_argument('base')
    ap.add_argument('theirs')
    ap.add_argument('tsv')
    ap.add_argument('--bucket', default='2c')
    ap.add_argument('--ours-rev', metavar='REV')
    add_rule_options(ap)
    ap.add_argument('--canvas', choices=CANVAS_MODES, default='theirs')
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

    rows, state_rows = [], []                             # state_rows: MOD が元から上書きしているステート全部
    with open(a.tsv, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if not r['rel'].startswith('history/states/') or r['kind'] != 'text':
                continue
            state_rows.append(r)
            if not r['bucket'].startswith(a.bucket):
                continue
            if a.only and not r['rel'].startswith(a.only):
                continue
            rows.append(r)

    slots = load_category_slots(a.theirs, a.mod)
    versions = load_old_versions(a.old)
    rules = rules_of(a)
    rev = a.verify_against or a.ours_rev
    stat = collections.Counter()
    kinds = collections.Counter()
    items = collections.Counter()
    ops_total = collections.Counter()
    skipped_total = collections.Counter()                 # 入れなかった別の国への譲渡 (本数 / 項目数)
    out_rows, details = [], []
    index = {}                                            # 現行バニラのステートの表．要るときに 1 回だけ作る
    moves = collections.defaultdict(list)                 # {移った先のファイル: [(Carry, 元の rel, MOD の中身)]}
    deferred = []                                         # 移った先を作ってから書き換える元のステート

    def theirs_index():
        """files: {ID: パス}，views: {パス: 見え方}，sid: {パス: ID}，prov: {州: パス}．"""
        if not index:
            views = {}
            files = state_files(a.theirs, views)
            index.update(files=files, views=views, sid={p_: s_ for s_, p_ in files.items()},
                         prov={x: p_ for p_, v_ in views.items() for x in v_.get(PROV_KEY, [])})
        return index

    def mod_state_ids():
        """MOD が元から上書きしているステートの ID．基準バニラの同じ名前のファイルから読む．"""
        if 'mod_ids' not in index:
            ids = set()
            for r0 in state_rows:
                bp0 = mo.source_path(a.base, r0['base_src'], r0['rel']) if r0['base_src'] else None
                if bp0 and os.path.isfile(bp0):
                    ids.add(state_id(kv_view(mo.parse_tree(mo.split_bom(mo.read(bp0))[1]))))
            index['mod_ids'] = ids
        return index['mod_ids']

    def carry_target(c, ours_raw):
        """州が移った先を探す．(移った先のファイル, 持っていけない理由, 既に同じ値か)"""
        ix = theirs_index()
        tp2 = ix['prov'].get(c.prov)
        if tp2 is None:
            return None, f'州 {c.prov.decode()} は，現行バニラのどのステートにも無い', False
        name = os.path.basename(tp2)
        if ix['sid'][tp2] in mod_state_ids():
            return tp2, f'移った先 {name} を MOD が上書きしている', False
        td = cvals(ix['views'][tp2], c.pk)
        if td == c.value:
            return tp2, None, True
        if td != c.base and a.conflict != 'mod':
            return tp2, f'移った先 {name} の値をバニラも変えている (現行 {fmt(td)})', False
        trial = carry_to(mo.read(tp2), [(c.pk, c.value, ours_raw)])
        if trial.out is None or trial.problems:
            why = '; '.join([d for _, d in trial.issues] + list(trial.problems))
            return tp2, f'移った先 {name} に書き込めない: {why}', False
        return tp2, None, False

    def add_note(rec, text):
        rec['note'] = (rec['note'] + '; ' if rec['note'] else '') + text

    def hold(rec, rel, issues, differs):
        ks = collections.Counter(k for k, _ in issues)
        rec['status'] = 'held'
        rec['issues'] = ' '.join(f'{k}:{v}' for k, v in sorted(ks.items()))
        if differs:
            add_note(rec, '作業ツリーのファイルは元と違う')
        stat['保留 (規則が要る)'] += 1
        for k, v in ks.items():
            kinds[k] += 1
            items[k] += v
        details.append((rel, [f'{k}: {d}' for k, d in issues]))

    def commit(rec, res, plan, out_rel, np, old_path):
        """結果を書き出して，状態を決める．old_path は，書けたら消す古い名前のファイル．"""
        if a.out_dir:
            op = os.path.join(a.out_dir, out_rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(op), exist_ok=True)
            with open(op, 'wb') as f:
                f.write(res.out)
        rec['status'] = plan
        if plan == 'unchanged':
            stat['いまのファイルと同じ (取り込み済み)'] += 1
        elif plan == 'diverged':
            stat['作業ツリーのファイルが元とも結果とも違う (上書きしない)'] += 1
        elif plan == 'applied':
            with open(np, 'wb') as f:
                f.write(res.out)
            if old_path:                                  # 新しい名前で書けたので，古い名前のファイルを消す
                os.remove(old_path)
            stat['書き換えた'] += 1
        else:
            stat['書き換えられる'] += 1
        if plan != 'diverged':
            ops_total.update(res.ops)

    for r in rows:
        rel = r['rel']
        out_rel = rel                                     # 書き出す先．バニラが名前を変えていれば，新しい名前
        mp = os.path.join(a.mod, rel.replace('/', os.sep))
        bp = mo.source_path(a.base, r['base_src'], rel)
        tp = mo.source_path(a.theirs, r['theirs_src'], rel) if r['theirs_src'] else None
        rec = dict(rel=rel, status='', issues='', ops='', lost_comments='', note='')
        out_rows.append(rec)

        def note(text, rec=rec):
            add_note(rec, text)

        sid = None
        if tp is None and bp and os.path.isfile(bp):      # 同じ名前のファイルが現行バニラに無い: ID で探す
            sid = state_id(kv_view(mo.parse_tree(mo.split_bom(mo.read(bp))[1])))
            tp = theirs_index()['files'].get(sid)
            if tp:
                out_rel = 'history/states/' + os.path.basename(tp)
                note('改名: ' + os.path.basename(tp))
        np = os.path.join(a.mod, out_rel.replace('/', os.sep))
        wp = np if os.path.isfile(np) else mp             # いまの中身がある所 (改名が済んでいれば新しい名前)
        stale_name = out_rel != rel and os.path.isfile(mp)    # 古い名前のファイルがまだある
        if not (bp and tp and all(os.path.isfile(p) for p in (wp, bp, tp))):
            rec['status'] = 'missing'
            stat['実体が見つからない'] += 1
            continue
        work_raw, base_raw, theirs_raw = mo.read(wp), mo.read(bp), mo.read(tp)
        ours_raw = mo.git_show(a.mod, rev, rel) if rev else work_raw
        if ours_raw is None:
            rec['status'] = 'missing'
            stat[f'{rev} に無い'] += 1
            continue
        ours_view = kv_view(mo.parse_tree(mo.split_bom(ours_raw)[1]))
        if sid is not None and state_id(ours_view) != sid:
            rec['status'] = 'missing'
            note(f'MOD のファイルの ID が基準 ({sid}) と違う')
            stat['実体が見つからない'] += 1
            continue
        olds = olds_for(versions, ours_view) if versions else ()
        if a.verify_against:
            carried, targets = [], []
            probs = verify(*(mo.split_bom(x)[1] for x in (base_raw, ours_raw, theirs_raw, work_raw)), slots, olds, carried,
                           **rules)
            for c in carried:                             # 州が移った先を探す
                tp2, why, same = carry_target(c, ours_raw)
                if why:
                    probs.append(f'規則が要る項目 (moved): {c.desc} ({why})')
                elif not same:
                    targets.append((tp2, c))
            if stale_name and wp != mp:
                probs.append('古い名前のファイルが残っている: ' + rel)
            if out_rel != rel and wp == mp:               # まだ新しい名前になっていない
                rec['status'] = 'untouched'
                stat['まだ取り込んでいない'] += 1
            elif not probs and ours_raw == work_raw:
                rec['status'] = 'ok-asis'
                stat['検査を通った (元のままで足りている)'] += 1
            elif not probs:
                rec['status'] = 'ok'
                stat['検査を通った'] += 1
            elif ours_raw == work_raw:
                rec['status'] = 'untouched'
                stat['まだ取り込んでいない'] += 1
            else:
                rec['status'] = 'ng'
                note(f'{len(probs)} 件')
                stat['検査に引っかかった'] += 1
                details.append((rel, probs))
            if rec['status'] in ('ok', 'ok-asis'):        # 元のステートが決まりどおりなら，移った先も見る
                for tp2, c in targets:
                    moves[tp2].append((c, rel, ours_raw))
            continue
        res = merge_state(base_raw, ours_raw, theirs_raw, slots, olds, work_raw if a.canvas == 'work' else None, **rules)
        rec['ops'] = ' '.join(f'{k}:{v}' for k, v in sorted(res.ops.items()))
        targets, blocked = [], []
        for c in res.carry:                               # 州が移った先を探す
            tp2, why, same = carry_target(c, ours_raw)
            if why:
                blocked.append(('moved', f'{c.desc} ({why})'))
            elif same:
                note(f'移った先 {os.path.basename(tp2)} は既に同じ値: {label(c.pk)} {fmt(c.value)}')
            else:
                targets.append((tp2, c))
        if res.out is None or blocked:
            hold(rec, rel, list(res.issues) + blocked, work_raw != ours_raw)
            continue
        if res.problems:
            rec['status'] = 'failed'
            note(f'{len(res.problems)} 件')
            stat['書き込み後の検査に失敗 (書き換えない)'] += 1
            details.append((rel, res.problems))
            continue
        if res.skipped:
            note('入れなかった譲渡: ' + ', '.join(f'{label(pk)} {fmt(vals)}' for pk, vals in res.skipped))
            skipped_total['files'] += 1
            skipped_total['items'] += len(res.skipped)
        lost = lost_comments(*(mo.split_bom(x)[1] for x in (base_raw, ours_raw, res.out)))
        if lost:
            rec['lost_comments'] = str(len(lost))
            details.append((rel, ['引き継がれない MOD のコメント: ' + c.decode('utf-8', 'replace') for c in lost]))
        if res.out == work_raw and not stale_name:
            plan = 'unchanged'
        elif work_raw != ours_raw and not a.overwrite and a.canvas != 'work':
            plan = 'diverged'
        else:
            plan = 'applied' if a.apply else 'ready'
        job = (rec, res, plan, out_rel, np, mp if stale_name else None)
        if targets and plan != 'diverged':                # 移った先を作ってから，このファイルを書き換える
            for tp2, c in targets:
                note(f'移った先 {os.path.basename(tp2)}: {label(c.pk)} {fmt(c.value)}')
                moves[tp2].append((c, rel, ours_raw))
            deferred.append((job, rel, [tp2 for tp2, _ in targets]))
        else:
            commit(*job)

    # 州が移った先のステート．先にこちらを作り，作れたものだけ，元のステートを書き換える
    dest_ok = {}
    for tp2 in sorted(moves):
        group = moves[tp2]
        dest_rel = 'history/states/' + os.path.basename(tp2)
        dp = os.path.join(a.mod, dest_rel.replace('/', os.sep))
        rec = dict(rel=dest_rel, status='', issues='', ops='', lost_comments='',
                   note='持ってきた: ' + ', '.join(f'{os.path.basename(src)} の {label(c.pk)} {fmt(c.value)}' for c, src, _ in group))
        out_rows.append(rec)
        its = [(c.pk, c.value, ours) for c, _, ours in group]
        theirs_raw = mo.read(tp2)
        work_raw = mo.read(dp) if os.path.isfile(dp) else None
        if a.verify_against:
            if work_raw is None:
                probs = ['移った先のファイルが無い (MOD の値がどこにも入っていない)']
            else:
                probs = verify_carry(theirs_raw, its, work_raw)
            if probs:
                rec['status'] = 'ng'
                add_note(rec, f'{len(probs)} 件')
                stat['検査に引っかかった'] += 1
                details.append((dest_rel, probs))
            else:
                rec['status'] = 'ok'
                stat['検査を通った'] += 1
            continue
        res = carry_to(theirs_raw, its)
        rec['ops'] = ' '.join(f'{k}:{v}' for k, v in sorted(res.ops.items()))
        if res.out is None or res.problems:
            rec['status'] = 'failed'
            stat['書き込み後の検査に失敗 (書き換えない)'] += 1
            details.append((dest_rel, [f'{k}: {d}' for k, d in res.issues] + list(res.problems)))
            dest_ok[tp2] = False
            continue
        if res.out != work_raw and work_raw is not None and not a.overwrite:
            rec['status'] = 'diverged'                    # 手で直されているかもしれないので，断りなしには上書きしない
            stat['移った先のファイルが結果と違う (上書きしない)'] += 1
            dest_ok[tp2] = False
            continue
        dest_ok[tp2] = True
        commit(rec, res, 'unchanged' if res.out == work_raw else 'applied' if a.apply else 'ready', dest_rel, dp, None)
    for job, rel, tps in deferred:
        bad = [tp2 for tp2 in tps if not dest_ok.get(tp2)]
        if bad:
            hold(job[0], rel, [('moved', f'移った先 {os.path.basename(tp2)} を書き換えられない') for tp2 in bad], False)
        else:
            commit(*job)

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
    print(f'対象 {len(rows)} 本{what}{src}')
    print(f'規則: stale={a.stale} conflict={a.conflict} multi={a.multi} moved={a.moved} ownership={a.ownership}'
          f' keep-old={a.keep_old or "(なし)"}'
          f' take-vanilla={a.take_vanilla or "(なし)"} 土台={a.canvas}'
          f' / 古い版: {", ".join(n for n, _ in versions) or "(なし)"}')
    for k, v in sorted(stat.items()):
        print(f'  {v:5d}  {k}')
    if moves:
        print(f'州が移った先のステート {len(moves)} 本を含む: ' + ', '.join(os.path.basename(p_) for p_ in sorted(moves)))
    if skipped_total:
        print(f'入れなかった譲渡 {skipped_total["items"]} 件 ({skipped_total["files"]} 本)')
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
