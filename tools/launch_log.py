# -*- coding: utf-8 -*-
"""起動確認の error.log を，原因のまとまりごとに数える．読み取り専用で，MOD もログも書き換えない
(書くのは --out / --causes / --types で指定したファイルだけ)．

ゲームは起動のたびに error.log を上書きする．ゲームを終了してから，ログを別の場所に写して使う．

エントリを 1 つずつ，次のまとまりのどれか 1 つに割り振る (この順に見て，最初に当てはまったもの)．
  無関係 : --base で渡したログ (MOD を入れずに起動したときのもの) にも，同じ本文がある
  A 建物 : 建物の定義に関する文．MOD の common/buildings に古い形式 (建物の直下に max_level などを書く形)
           のファイルがあれば，それを原因のファイルとする
  B 隠れた定義 : 「無い」と言われた名前が，現行バニラには定義されていて，MOD のどこにも無く，
           定義のあるバニラのファイルと同じパスが MOD に在る (MOD の古い上書きが，バニラの新しい定義を隠している)
  C 廃止された書き方 : AI テンプレートの古い書き方と，無くなった補正名
  D 人物の重複
  F 画面・画像
  E その他 : どれにも当てはまらないもの．名前は取り出せたが，定義の場所が分からないものも含む

使い方 (リポジトリのルートで):
  python -I tools/launch_log.py <error.log> <MOD のフォルダ> <現行バニラ>
      [--base <MOD を入れずに起動したときの error.log>]
      [--classification docs/v1.20-override-classification.tsv]   原因のファイルに，仕分けの区分を付ける
      [--old-tsv docs/v1.20-overrides-old-2c.tsv]                   --causes に，古い版との突き合わせの結果を付ける
      [--out <エントリごとの割り振り>] [--causes <原因のファイルの一覧>] [--types <型ごとの件数>]
      [--prev-types <前回の --types の出力>]                       まとまりと型の件数を，前回の起動確認と比べる
      [--prev-causes <前回の --causes の出力>]                     原因のファイルごとの件数を，前回と比べる
      [--grep <正規表現>] [--show N]                                本文が合うエントリを，割り振りつきで N 件出す
      [--top N] [--rest N]                                          原因のファイルと，未分類の型を出す数

「型」は，本文の 1 行目のパス・引用・識別子 (_ - . でつないだ語)・数を置き換えたもの．同じ種類の文を 1 つに数えるために使う．
--types の出力はログそのものよりずっと小さい (1 回目の起動確認では 107 行) ので，次の回と比べるために文書と一緒に残す．

限界:
  - 割り振りは文の形で決めている．知らない形の文は「E その他」の「未分類」に入る．
  - B は，名前を，定義の種類ごとの置き場所 (KINDS) で探す．KINDS に無い種類の定義は見つけられない．
  - MOD のフォルダは，ログを取ったときの中身であること．後から MOD を直すと，B の判定が変わる．
  - 1 つのエントリが複数のファイルに行き着くことがある (同じ名前が複数のファイルで定義されている場合)．
    原因のファイルごとの件数は，足すとエントリの数より多くなることがある．
"""
import argparse
import collections
import csv
import glob
import os
import re
import sys

# ---- ログの読み取り ----

HEAD = re.compile(r'^\[(\d\d:\d\d:\d\d)\]\[([^\]]*)\]: ?(.*)$')
PATH = re.compile(r'(?:(?:common|events|history|interface|gfx|localisation|map|music|sound|portraits|country_metadata|tutorial|dlc|mod)'
                  r'/[^\s:()"\',;]+)')
QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'')
NUM = re.compile(r'-?\d+(?:\.\d+)?')
IDENT = re.compile(r'\b[A-Za-z][A-Za-z0-9]*(?:[_\-.][A-Za-z0-9]+)+\b')

INFILE = re.compile(r'^Error: "(.*)" in file: "(.*)" near line: (\d+)', re.S)
PATHLINE = re.compile(r'((?:common|events|history|interface|gfx|localisation|map|music|sound|portraits|country_metadata|tutorial)'
                      r'/[^:()"\',;]+?\.(?:txt|gui|gfx|yml|asset|csv|lua|map))\s*(?:[:(]\s*(?:line\s*:?\s*)?(\d+))?')


def entries(path):
    """[(時刻, ゲーム内の日付, 本文)]．「[時刻][日付]: 」で始まらない行は，前のエントリの続きとして足す．"""
    with open(path, 'rb') as f:
        data = f.read().decode('utf-8', 'replace')
    out = []
    for raw in data.split('\n'):
        line = raw.rstrip('\r')
        m = HEAD.match(line)
        if m:
            out.append([m.group(1), m.group(2), m.group(3)])
        elif line.strip() and out:
            out[-1][2] += '\n' + line
    return [tuple(e) for e in out]


def template(msg):
    """本文の型．1 行目のパス・引用・識別子・数を置き換える．"""
    s = PATH.sub('<path>', msg.split('\n')[0])
    s = QUOTED.sub('"…"', s)
    s = IDENT.sub('<id>', s)
    s = NUM.sub('N', s)
    return re.sub(r'\s+', ' ', s).strip()


def where(msg):
    """本文に書かれている (ファイル, 行)．無ければ (None, None)．"""
    m = INFILE.match(msg)
    if m:
        return m.group(2).replace('\\', '/'), m.group(3)
    m = PATHLINE.search(msg)
    if m:
        return m.group(1).strip(), m.group(2)
    return None, None


# ---- 定義の索引 ----

TOKEN = re.compile(r'"[^"]*"|[{}=]|[^\s{}="]+')


def strip_comments(text):
    """# から行末までを消す．引用符の中の # は残す．"""
    out = []
    for line in text.split('\n'):
        quoted = False
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == '"':
                quoted = not quoted
            elif ch == '#' and not quoted:
                cut = i
                break
        out.append(line[:cut])
    return '\n'.join(out)


def walk(text):
    """(親のキーの列, キー, 種別) を順に返す．種別は 'key' (キー = ...) か 'bare' (値だけのトークン)．"""
    toks = TOKEN.findall(strip_comments(text))
    stack = []
    i, n = 0, len(toks)
    while i < n:
        t = toks[i]
        if t == '}':
            if stack:
                stack.pop()
            i += 1
        elif t == '{':
            stack.append('')
            i += 1
        elif t == '=':
            i += 1
        elif i + 1 < n and toks[i + 1] == '=':
            yield tuple(stack), t.strip('"'), 'key'
            if i + 2 < n and toks[i + 2] == '{':
                stack.append(t.strip('"'))
            i += 3 if i + 2 < n else 2
        else:
            yield tuple(stack), t.strip('"'), 'bare'
            i += 1


# 定義の種類: (置き場所, 親のキーの列がその種類の定義の場所か, 種別)
KINDS = {
    '人物': ('common/characters/*.txt', lambda s: s == ('characters',), 'key'),
    'アイデア': ('common/ideas/*.txt', lambda s: len(s) == 2 and s[0] == 'ideas', 'key'),
    'スクリプトトリガー': ('common/scripted_triggers/*.txt', lambda s: s == (), 'key'),
    'スクリプト効果': ('common/scripted_effects/*.txt', lambda s: s == (), 'key'),
    'ゲームルール': ('common/game_rules/*.txt', lambda s: s == (), 'key'),
    '建物': ('common/buildings/*.txt', lambda s: s == ('buildings',), 'key'),
    'ユニット区分': ('common/unit_tags/*.txt', lambda s: s == ('sub_unit_categories',), 'bare'),
    '静的補正': ('common/modifiers/*.txt', lambda s: s == (), 'key'),
    '動的補正': ('common/dynamic_modifiers/*.txt', lambda s: s == (), 'key'),
    '決定カテゴリ': ('common/decisions/categories/*.txt', lambda s: s == (), 'key'),
    '決定': ('common/decisions/*.txt', lambda s: len(s) == 1, 'key'),
    '技術': ('common/technologies/*.txt', lambda s: s == ('technologies',), 'key'),
    'MIO': ('common/military_industrial_organization/organizations/*.txt', lambda s: s == (), 'key'),
    'モジュール': ('common/units/equipment/modules/*.txt', lambda s: s == ('equipment_modules',), 'key'),
    '下位イデオロギー': ('common/ideologies/*.txt', lambda s: len(s) == 3 and s[0] == 'ideologies' and s[2] == 'types', 'key'),
    'ユニット': ('common/units/*.txt', lambda s: s == ('sub_units',), 'key'),
    '技術カテゴリ': ('common/technology_tags/*.txt', lambda s: s == ('technology_categories',), 'bare'),
}


def read_text(path):
    with open(path, 'rb') as f:
        return f.read().decode('utf-8', 'replace')


def index(root):
    """{種類: {名前 (小文字): 定義のあるファイルの集合}}．ファイルは root からの相対パス．"""
    out = {}
    for kind, (pat, at_home, typ) in KINDS.items():
        names = collections.defaultdict(set)
        for p in glob.glob(os.path.join(root, pat)):
            rel = os.path.relpath(p, root).replace('\\', '/')
            for stack, key, t in walk(read_text(p)):
                if t == typ and at_home(stack):
                    names[key.lower()].add(rel)
        out[kind] = names
    return out


OLD_BUILDING_KEYS = ('max_level', 'provincial', 'shares_slots')


def old_format_buildings(root):
    """common/buildings のうち，古い形式 (建物の直下に max_level などを書く形) のファイル．

    現行の形式では，上限と種類は level_cap のブロックの中に書く．
    """
    out = []
    for p in sorted(glob.glob(os.path.join(root, 'common', 'buildings', '*.txt'))):
        for stack, key, t in walk(read_text(p)):
            if t == 'key' and len(stack) == 2 and stack[0] == 'buildings' and key in OLD_BUILDING_KEYS:
                out.append(os.path.relpath(p, root).replace('\\', '/'))
                break
    return out


# ---- 割り振り ----

G_BASE = 'MOD と無関係'
G_A = 'A. 建物'
G_B = 'B. 古い上書きがバニラの新しい定義を隠している'
G_C = 'C. MOD のファイルの廃止された書き方'
G_D = 'D. 人物の重複'
G_E = 'E. その他'
G_F = 'F. 画面 (GUI)・画像'

# 「無い」と言われた名前の取り出し方: (呼び名, 正規表現, 探す定義の種類)
PATTERNS = [
    ('Invalid idea', re.compile(r'Invalid idea: ([^\s.]+)'), ['アイデア']),
    ('game rule が無い', re.compile(r'game rule (\S+) does not exist'), ['ゲームルール']),
    ('game rule の選択肢が無い', re.compile(r'is not valid for the rule (\S+)'), ['ゲームルール']),
    ('Unknown trigger-type', re.compile(r'Unknown trigger-type: ([^,\s]+)'), ['スクリプトトリガー', '人物', '建物', '決定', '技術']),
    ('Unknown effect-type', re.compile(r'Unknown effect-type: ([^,\s]+)'), ['スクリプト効果', '人物', '建物']),
    ('Invalid trigger (二重に出る行)', re.compile(r'^Invalid trigger [\'"]([^\'"]+)[\'"]'), ['スクリプトトリガー', '人物', '建物', '決定', '技術']),
    ('Invalid effect (二重に出る行)', re.compile(r'^Invalid effect [\'"]([^\'"]+)[\'"]'), ['スクリプト効果', '人物', '建物']),
    ('Invalid subunit category', re.compile(r'Invalid subunit category: ([^,\s]+)'), ['ユニット区分']),
    ('Unexpected token category_*', re.compile(r'Unexpected token: (category_[^,\s]+)'), ['ユニット区分']),
    ('Unknown modifier category_*', re.compile(r'Unknown modifier: (category_[^,\s]+)'), ['ユニット区分']),
    ('missing static modifier', re.compile(r'missing static modifier definition: (\S+)'), ['静的補正', '動的補正']),
    ('Unknown category for (決定)', re.compile(r'Unknown category for : (\S+)'), ['決定カテゴリ']),
    ('Unknown category (決定)', re.compile(r'Unknown category: ([^:\s]+)'), ['決定カテゴリ']),
    ('Invalid Decision Category', re.compile(r'Invalid Decision Category (\S+)'), ['決定カテゴリ']),
    ('invalid database object (技術など)', re.compile(r'invalid database object for effect/trigger: ([^\s.]+)'), ['技術', '人物', 'アイデア']),
    ('mio が無い', re.compile(r'mio:(\S+) does not match any MIO'), ['MIO']),
    ('Invalid module', re.compile(r'Invalid module "([^"]+)" attached'), ['モジュール']),
    ('Not a valid value (イデオロギー)', re.compile(r'Not a valid value: ([a-z_]+), near'), ['下位イデオロギー']),
    ('Unknown character', re.compile(r'Unknown character (\S+)'), ['人物']),
    ('Unknown technology category', re.compile(r'Unknown technology category (\S+)'), ['技術カテゴリ']),
    ('division names の unknown token', re.compile(r'has unknown token: ([^:\s]+)'), ['ユニット']),
]

BUILDING = re.compile(
    r"Building type doesn't use shared slots|not a province building type|Not a valid province building|"
    r'Province id cannot be used for building type|is not a province building, only province buildings|'
    r'does not match any provincial building|Invalid building token|did not exist or is invalid in the province|'
    r'Building type not found|Invalid token used for can_construct_building|'
    r'Unexpected token: (?:max_level|shares_slots|provincial|show_on_map|always_shown|infrastructure_construction_effect)\b')
FACILITY = re.compile(r'\b(?:naval|air|land|nuclear)_facility\b|_facility_factor\b|\bsupply_node\b')
GUI = re.compile(r'GUI_TYPE|gui element|in window')
PICTURE = re.compile(r"missing texture|Couldn't find texture|texture file")

FOLDER_LABEL = [
    ('common/buildings/', '建物の定義'),
    ('common/ideas/', 'アイデア'),
    ('common/scripted_triggers/', 'スクリプトトリガー'),
    ('common/scripted_effects/', 'スクリプト効果'),
    ('common/game_rules/', 'ゲームルール'),
    ('common/characters/', '人物'),
    ('common/unit_tags/', 'ユニットの区分'),
    ('common/units/equipment/modules/', '装備のモジュール'),
    ('common/units/', 'ユニット'),
    ('common/technologies/', '技術'),
    ('common/technology_tags/', '技術'),
    ('common/modifiers/', '補正の定義'),
    ('common/dynamic_modifiers/', '補正の定義'),
    ('common/decisions/', '決定・決定カテゴリ'),
    ('common/ideologies/', 'イデオロギー'),
    ('common/military_industrial_organization/', '軍需企業 (MIO)'),
]


def folder_label(rel):
    for prefix, label in FOLDER_LABEL:
        if rel.startswith(prefix):
            return label
    return 'その他の定義'


Row = collections.namedtuple('Row', 'group sub files name')


def classify(es, mod_root, van, mod, base=frozenset(), old_buildings=()):
    """エントリごとの Row．es と同じ並び．

    van / mod は index() の結果．base は「MOD と無関係」とする本文の集合．
    old_buildings は MOD の古い形式の建物の定義ファイル (old_format_buildings の結果)．
    """
    in_mod_tree = lambda rel: os.path.exists(os.path.join(mod_root, rel))
    rows = []
    for _, _, msg in es:
        rows.append(classify_one(msg, van, mod, base, tuple(old_buildings), in_mod_tree))
    return rows


def classify_one(msg, van, mod, base, old_buildings, in_mod_tree):
    if msg in base:
        return Row(G_BASE, 'MOD を入れないログにも同じ行がある', (), None)
    if BUILDING.search(msg) or (FACILITY.search(msg) and not msg.startswith('Using deprecated')):
        return Row(G_A, '定義が古い形式' if old_buildings else '定義は現行の形式', old_buildings, None)
    for label, rx, kinds in PATTERNS:
        m = rx.search(msg)
        if not m:
            continue
        name = m.group(1).strip().lower()
        defined = next((van[k][name] for k in kinds if name in van[k]), None)   # 現行バニラで定義しているファイル
        hidden = tuple(sorted(f for f in defined if in_mod_tree(f))) if defined else ()
        in_mod = any(name in mod[k] for k in kinds)
        if label == 'game rule の選択肢が無い':
            # ルールそのものは MOD にもある．足りないのは選択肢なので，隠れている名前には数えない
            if hidden:
                return Row(G_B, 'ゲームルール', hidden, None)
            return Row(G_E, '定義の場所が分からない: ' + label, (), None)
        if label.startswith('Unknown category for'):
            return Row(G_B, '決定・決定カテゴリ', (), None)
        if defined and not in_mod:
            if hidden:
                return Row(G_B, folder_label(hidden[0]), hidden, name)
            return Row(G_E, 'バニラのファイルは上書きしていないのに定義が無い: ' + label, (), None)
        return Row(G_E, '定義の場所が分からない: ' + label, (), None)
    path, _ = where(msg)
    if 'AI template' in msg or (path and path.startswith('common/ai_templates/')):
        return Row(G_C, 'AI テンプレート (common/ai_templates)', (), None)
    if 'Unknown modifier: ' in msg:
        owner = 'MOD のファイル' if path and in_mod_tree(path) else 'バニラのファイル'
        return Row(G_C, '無くなった補正名 (' + owner + ')', (), None)
    if msg.startswith('Multiple character have the tag') or msg.startswith('Several characters have the name'):
        return Row(G_D, msg.split(' tag ')[0].split(' name ')[0], (), None)
    if GUI.search(msg):
        return Row(G_F, 'GUI', (), None)
    if PICTURE.search(msg):
        return Row(G_F, '画像が無い', (), None)
    return Row(G_E, '未分類', (), None)


# ---- 集計と出力 ----

def tally(es, rows):
    """集計の結果を dict で返す (表示とテストの両方で使う)．"""
    groups = collections.Counter(r.group for r in rows)
    subs = collections.defaultdict(collections.Counter)
    cause_files = collections.Counter()
    cause_names = collections.defaultdict(set)
    rest = collections.Counter()
    types = collections.Counter()
    for (_, _, msg), r in zip(es, rows):
        subs[r.group][r.sub] += 1
        for f in r.files:
            cause_files[f] += 1
            if r.name:
                cause_names[f].add(r.name)
        t = template(msg)
        types[(r.group, r.sub, t)] += 1
        if r.group == G_E and r.sub == '未分類':
            rest[t] += 1
    return {'groups': groups, 'subs': subs, 'cause_files': cause_files, 'cause_names': cause_names,
            'rest': rest, 'types': types, 'with_cause': sum(1 for r in rows if r.files)}


def reaching(rows, files):
    """files のどれかに行き着くエントリの数．"""
    want = set(files)
    return sum(1 for r in rows if want & set(r.files))


def read_tsv(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))


def write_tsv(path, cols, rows):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(cols) + '\n')
        for row in rows:
            f.write('\t'.join(str(x).replace('\t', ' ').replace('\r', '').replace('\n', ' | ') for x in row) + '\n')


TYPE_COLS = ['entries', 'group', 'sub', 'template']
CAUSE_COLS = ['rel', 'bucket', 'entries', 'names', 'kind', 'nearest', 'dist_near', 'conf_base', 'conf_after']
OUT_COLS = ['time', 'date', 'group', 'sub', 'cause_files', 'message']


def type_rows(types):
    """型ごとの件数を，件数の多い順 (同じなら まとまり・型 の順) に並べる．"""
    return [[n, g, s, t] for (g, s, t), n in sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))]


def compare_types(prev, now):
    """前回と今回の型ごとの件数 (TYPE_COLS の dict の列) を比べる．

    ({まとまり: (前回, 今回)}, 新しく出た型 {型: 件数}, 出なくなった型 {型: 件数})
    """
    def by(rows, key):
        c = collections.Counter()
        for r in rows:
            c[r[key]] += int(r['entries'])
        return c
    pg, ng = by(prev, 'group'), by(now, 'group')
    pt, nt = by(prev, 'template'), by(now, 'template')
    groups = {g: (pg[g], ng[g]) for g in sorted(set(pg) | set(ng))}
    return groups, {t: n for t, n in nt.items() if t not in pt}, {t: n for t, n in pt.items() if t not in nt}


def compare_causes(prev, cause_files):
    """前回の原因のファイルの一覧 (CAUSE_COLS の dict の列) と，今回のファイルごとの件数を比べる．

    [(ファイル, 前回, 今回)]．件数が変わったものだけを，減りの大きい順に並べる．
    """
    before = {r['rel']: int(r['entries']) for r in prev}
    out = [(f, before.get(f, 0), cause_files.get(f, 0)) for f in set(before) | set(cause_files)]
    return sorted((x for x in out if x[1] != x[2]), key=lambda x: (x[2] - x[1], x[0]))


def main(argv=None):
    ap = argparse.ArgumentParser(description='起動確認の error.log を，原因のまとまりごとに数える (読み取り専用)')
    ap.add_argument('log')
    ap.add_argument('mod')
    ap.add_argument('vanilla')
    ap.add_argument('--base', help='MOD を入れずに起動したときの error.log')
    ap.add_argument('--classification', help='仕分けの TSV (rel と bucket の列を使う)')
    ap.add_argument('--old-tsv', help='古い版との突き合わせの TSV (--causes に列を足す)')
    ap.add_argument('--out', help='エントリごとの割り振りを書き出すファイル')
    ap.add_argument('--causes', help='原因のファイルの一覧を書き出すファイル')
    ap.add_argument('--types', help='型ごとの件数を書き出すファイル')
    ap.add_argument('--prev-types', help='前回の --types の出力．まとまりと型の件数を比べる')
    ap.add_argument('--prev-causes', help='前回の --causes の出力．原因のファイルごとの件数を比べる')
    ap.add_argument('--grep', help='本文がこの正規表現に合うエントリを出す')
    ap.add_argument('--show', type=int, default=20, help='--grep で出す件数')
    ap.add_argument('--top', type=int, default=16, help='原因のファイルを出す数')
    ap.add_argument('--rest', type=int, default=12, help='未分類の型を出す数')
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    for label, p, need_dir in (('error.log', a.log, False), ('MOD のフォルダ', a.mod, True), ('現行バニラ', a.vanilla, True),
                               ('--base', a.base, False), ('--classification', a.classification, False),
                               ('--old-tsv', a.old_tsv, False), ('--prev-types', a.prev_types, False),
                               ('--prev-causes', a.prev_causes, False)):
        if p and not (os.path.isdir(p) if need_dir else os.path.isfile(p)):
            print(f'{label} が見つからない: {p}', file=sys.stderr)
            return 2

    bucket = {}
    if a.classification:
        bucket = {r['rel'].lower(): r['bucket'][:2].strip() for r in read_tsv(a.classification)}
    es = entries(a.log)
    base = frozenset(e[2] for e in entries(a.base)) if a.base else frozenset()
    old_buildings = old_format_buildings(a.mod)
    rows = classify(es, a.mod, index(a.vanilla), index(a.mod), base, old_buildings)
    res = tally(es, rows)
    total = len(es)
    pct = lambda n: 100.0 * n / total if total else 0.0

    print(f'エントリ: {total}')
    print('MOD の建物の定義: ' + ('古い形式 (' + ', '.join(old_buildings) + ')' if old_buildings else '現行の形式'))
    for g in sorted(res['groups']):
        n = res['groups'][g]
        print(f'{n:5d}  {pct(n):5.1f}%  {g}')
        for s, c in res['subs'][g].most_common(14):
            print(f'            {c:5d}  {s}')
    ranked = [f for f, _ in res['cause_files'].most_common()]
    print(f'=== 原因のファイル (上位 {a.top} / {len(ranked)} 本．同じエントリが複数のファイルに数えられることがある) ===')
    for f in ranked[:a.top]:
        print(f'{res["cause_files"][f]:5d}  区分 {bucket.get(f.lower(), "-"):2s}  {f}')
    print(f'原因のファイルが分かったエントリ: {res["with_cause"]} ({pct(res["with_cause"]):.1f}%)')
    for k in (1, 4, 10):
        if len(ranked) >= k:
            n = reaching(rows, ranked[:k])
            print(f'   上位 {k:2d} 本に行き着くエントリ: {n:5d} ({pct(n):.1f}%)')
    print(f'=== 未分類の型 (上位 {a.rest} / {len(res["rest"])} 型，{sum(res["rest"].values())} 件) ===')
    for t, n in res['rest'].most_common(a.rest):
        print(f'{n:5d}  {t[:150]}')

    if a.grep:
        rx = re.compile(a.grep)
        hits = [(e, r) for e, r in zip(es, rows) if rx.search(e[2])]
        print(f'=== --grep に合うエントリ: {len(hits)} 件 (先頭 {a.show} 件) ===')
        for e, r in hits[:a.show]:
            print(f'   [{r.group[:2].strip()}] {e[0]} ' + e[2].replace('\n', ' | ')[:170])

    now_types = type_rows(res['types'])
    if a.prev_types:
        prev = read_tsv(a.prev_types)
        now = [dict(zip(TYPE_COLS, r)) for r in now_types]
        groups, added, gone = compare_types(prev, now)
        print('=== 前回との比較 ===')
        print(f'{"前回":>7s} {"今回":>7s} {"差":>7s}  まとまり')
        for g, (p, n) in groups.items():
            print(f'{p:7d} {n:7d} {n - p:+7d}  {g}')
        p_all, n_all = sum(p for p, _ in groups.values()), sum(n for _, n in groups.values())
        print(f'{p_all:7d} {n_all:7d} {n_all - p_all:+7d}  合計')
        for title, d in (('新しく出た型', added), ('出なくなった型', gone)):
            print(f'--- {title}: {len(d)} 型，{sum(d.values())} 件 (上位 {a.rest}) ---')
            for t, n in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:a.rest]:
                print(f'{n:5d}  {t[:150]}')

    if a.prev_causes:
        changed = compare_causes(read_tsv(a.prev_causes), res['cause_files'])
        down = [x for x in changed if x[2] < x[1]]
        up = sorted((x for x in changed if x[2] > x[1]), key=lambda x: (x[1] - x[2], x[0]))
        print('=== 原因のファイルごとの，前回との比較 ===')
        print(f'件数が減ったファイル: {len(down)} 本 (うち 0 件になったもの {sum(1 for x in down if not x[2])} 本)，'
              f'計 {sum(x[2] - x[1] for x in down):+d} 件')
        print(f'件数が増えたファイル: {len(up)} 本 (うち前回は無かったもの {sum(1 for x in up if not x[1])} 本)，'
              f'計 {sum(x[2] - x[1] for x in up):+d} 件')
        for title, part in (('減ったもの', down), ('増えたもの', up)):
            if part:
                print(f'--- {title} (上位 {a.top}) ---')
                print(f'{"前回":>7s} {"今回":>7s} {"差":>7s}  ファイル')
            for f, p, n in part[:a.top]:
                print(f'{p:7d} {n:7d} {n - p:+7d}  {f}')

    if a.types:
        write_tsv(a.types, TYPE_COLS, now_types)
        print(f'型ごとの件数: {a.types} ({len(now_types)} 行)')
    if a.causes:
        old = {r['rel']: r for r in read_tsv(a.old_tsv)} if a.old_tsv else {}
        out = []
        for f in ranked:
            o = old.get(f, {})
            out.append([f, bucket.get(f.lower(), '-'), res['cause_files'][f], len(res['cause_names'].get(f, ()))]
                       + [o.get(c, '') for c in CAUSE_COLS[4:]])
        write_tsv(a.causes, CAUSE_COLS, out)
        print(f'原因のファイルの一覧: {a.causes} ({len(ranked)} 本)')
    if a.out:
        write_tsv(a.out, OUT_COLS, ([e[0], e[1], r.group, r.sub, ';'.join(r.files), e[2]] for e, r in zip(es, rows)))
        print(f'エントリごとの割り振り: {a.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
