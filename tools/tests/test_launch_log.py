# -*- coding: utf-8 -*-
"""launch_log.py の検査．実行: python -I tools/tests/test_launch_log.py"""
import collections
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import launch_log as ll  # noqa: E402

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'launch_log.py')


def write(root, rel, text):
    p = os.path.join(root, *rel.split('/'))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return p


def log_text(*msgs):
    return ''.join(f'[09:50:{i % 60:02d}][no_game_date]: {m}\n' for i, m in enumerate(msgs))


def snapshot(root):
    """{相対パス: 中身}．読み取り専用であることを確かめるのに使う．"""
    out = {}
    for d, _, names in os.walk(root):
        for n in names:
            p = os.path.join(d, n)
            with open(p, 'rb') as f:
                out[os.path.relpath(p, root)] = f.read()
    return out


BUILDINGS = 'common/buildings/00_buildings.txt'
IDEAS_A = 'common/ideas/a.txt'
RULES = 'common/game_rules/00_game_rules.txt'
TAGS = 'common/unit_tags/00_categories.txt'
T1 = 'common/scripted_triggers/t1.txt'
T2 = 'common/scripted_triggers/t2.txt'

# 現行バニラ: 建物は level_cap の形式．new_ で始まる名前は，MOD の同じパスの上書きには無い．
VANILLA = {
    BUILDINGS: 'buildings = {\n\tinfrastructure = {\n\t\tbase_cost = 6000\n'
               '\t\tlevel_cap = {\n\t\t\tstate_max = 5\n\t\t\tshares_slots = no\n\t\t}\n\t}\n}\n',
    IDEAS_A: 'ideas = {\n\tcountry = {\n\t\tNew_Idea = { }\n\t\tshared_idea = { }\n\t\t# gone_idea = { }\n\t}\n}\n',
    'common/ideas/b.txt': 'ideas = {\n\tcountry = {\n\t\tfree_idea = { }\n\t}\n}\n',
    RULES: 'my_rule = {\n\toption = { name = A }\n\toption = { name = B }\n}\nnew_rule = {\n\toption = { name = A }\n}\n',
    TAGS: 'sub_unit_categories = {\n\tcategory_army\n\tcategory_new\n}\n',
    T1: 'twice_trigger = { always = yes }\n',
    T2: 'twice_trigger = { always = yes }\n',
}
# MOD: 建物は古い形式 (建物の直下に max_level)．
MOD = {
    BUILDINGS: 'buildings = {\n\tinfrastructure = {\n\t\tbase_cost = 3000\n\t\tmax_level = 10\n\t}\n}\n',
    IDEAS_A: 'ideas = {\n\tcountry = {\n\t\tshared_idea = { }\n\t\tmod_idea = { }\n\t}\n}\n',
    RULES: 'my_rule = {\n\toption = { name = A }\n}\n',
    TAGS: 'sub_unit_categories = {\n\tcategory_army\n}\n',
    T1: '# MOD が空にした\n',
    T2: '# MOD が空にした\n',
}

M_BUILD = f'Error: "Unexpected token: max_level, near line: 4" in file: "{BUILDINGS}" near line: 4'
M_IDEA_NEW = 'common/national_focus/x.txt:10: add_ideas: Invalid idea: new_idea'
M_TWICE = 'Error: "Unknown trigger-type: twice_trigger, near line: 5" in file: "common/decisions/x.txt" near line: 5'
M_AI = 'common/ai_templates/x.txt:3: Using deprecated property available_for'
M_DUP = 'Multiple character have the tag GER_someone'
M_GUI = 'Undefined GUI_TYPE: country_filter - This will most likely crash the game'
M_OTHER = 'Something else entirely happened'
M_BASE = 'Invalid supported_version in  file: mod/other.mod line: 7'
ALL = [M_BUILD, M_IDEA_NEW, M_IDEA_NEW, M_TWICE, M_AI, M_DUP, M_GUI, M_OTHER, M_BASE]


class Trees(unittest.TestCase):
    """現行バニラと MOD の小さな木を作る．"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.van = os.path.join(cls.tmp.name, 'vanilla')
        cls.mod = os.path.join(cls.tmp.name, 'mod')
        for root, files in ((cls.van, VANILLA), (cls.mod, MOD)):
            for rel, text in files.items():
                write(root, rel, text)
        cls.van_index = ll.index(cls.van)
        cls.mod_index = ll.index(cls.mod)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class EntriesTest(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'error.log')
            with open(p, 'wb') as f:
                f.write(data)
            return ll.entries(p)

    def test_続きの行は前のエントリに足す(self):
        es = self.read('[09:50:40][no_game_date]: first\n  continued\n\n[09:50:41][1936.01.01.12]: second\n'.encode())
        self.assertEqual(es, [('09:50:40', 'no_game_date', 'first\n  continued'), ('09:50:41', '1936.01.01.12', 'second')])

    def test_CRLF_でも同じ(self):
        es = self.read(b'[09:50:40][no_game_date]: first\r\n  continued\r\n[09:50:41][no_game_date]: second\r\n')
        self.assertEqual([e[2] for e in es], ['first\n  continued', 'second'])

    def test_最初の見出しより前の行は捨てる(self):
        es = self.read(b'garbage\n[09:50:40][no_game_date]: first\n')
        self.assertEqual([e[2] for e in es], ['first'])

    def test_空のログと_UTF8_でないバイト(self):
        self.assertEqual(self.read(b''), [])
        es = self.read(b'[09:50:40][no_game_date]: bad \xff byte\n')
        self.assertEqual(len(es), 1)


class TextTest(unittest.TestCase):
    def test_型は_パス_引用_識別子_数を置き換える(self):
        self.assertEqual(ll.template(M_IDEA_NEW), '<path>:N: <id>: Invalid idea: <id>')
        self.assertEqual(ll.template(M_TWICE), 'Error: "…" in file: "…" near line: N')

    def test_型は_1_行目だけを見る(self):
        self.assertEqual(ll.template('first line\ncommon/a.txt:3: second'), 'first line')

    def test_同じ種類の文は同じ型になる(self):
        other = 'common/national_focus/y.txt:99: add_ideas: Invalid idea: another_idea'
        self.assertEqual(ll.template(M_IDEA_NEW), ll.template(other))

    def test_本文からファイルと行を取り出す(self):
        self.assertEqual(ll.where(M_TWICE), ('common/decisions/x.txt', '5'))
        self.assertEqual(ll.where(M_IDEA_NEW), ('common/national_focus/x.txt', '10'))
        self.assertEqual(ll.where('Error: "x" in file: "common\\ideas\\a.txt" near line: 2'), ('common/ideas/a.txt', '2'))
        self.assertEqual(ll.where(M_OTHER), (None, None))

    def test_コメントを消す_引用符の中の井桁は残す(self):
        self.assertEqual(ll.strip_comments('a = 1 # c\nname = "a # b" # c'), 'a = 1 \nname = "a # b" ')

    def test_walk_は親のキーの列を返す(self):
        got = list(ll.walk('a = { b = 1 c = { d } } # e = 2'))
        self.assertEqual(got, [((), 'a', 'key'), (('a',), 'b', 'key'), (('a',), 'c', 'key'), (('a', 'c'), 'd', 'bare')])

    def test_walk_は閉じ括弧が多くても止まらない(self):
        self.assertEqual(list(ll.walk('a = 1 } } b = 2')), [((), 'a', 'key'), ((), 'b', 'key')])


class IndexTest(Trees):
    def test_定義の名前を_種類ごとに集める(self):
        self.assertEqual(self.van_index['アイデア']['new_idea'], {IDEAS_A})          # 名前は小文字で持つ
        self.assertEqual(self.van_index['ユニット区分']['category_new'], {TAGS})    # 値だけのトークン
        self.assertEqual(self.van_index['スクリプトトリガー']['twice_trigger'], {T1, T2})
        self.assertEqual(self.van_index['ゲームルール']['new_rule'], {RULES})

    def test_コメントにした定義と_深さの違うキーは数えない(self):
        self.assertNotIn('gone_idea', self.van_index['アイデア'])
        self.assertNotIn('country', self.van_index['アイデア'])       # アイデアの種類の名前
        self.assertNotIn('option', self.van_index['ゲームルール'])    # ルールの中のキー
        self.assertNotIn('new_idea', self.mod_index['アイデア'])

    def test_建物の定義が古い形式かを見分ける(self):
        self.assertEqual(ll.old_format_buildings(self.mod), [BUILDINGS])
        self.assertEqual(ll.old_format_buildings(self.van), [])   # level_cap の中の shares_slots は数えない
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(ll.old_format_buildings(empty), [])


class ClassifyTest(Trees):
    def row(self, msg, base=frozenset(), old=(BUILDINGS,)):
        return ll.classify([('09:50:40', 'no_game_date', msg)], self.mod, self.van_index, self.mod_index, base, old)[0]

    def test_建物の文は_A(self):
        self.assertEqual(self.row(M_BUILD), ll.Row(ll.G_A, '定義が古い形式', (BUILDINGS,), None))
        r = self.row("common/national_focus/x.txt:12: add_building_construction: Building type doesn't use shared slots")
        self.assertEqual((r.group, r.files), (ll.G_A, (BUILDINGS,)))
        r = self.row('Error: "Unknown modifier: production_speed_naval_facility_factor, near line: 9" in file: "common/ideas/a.txt" near line: 9')
        self.assertEqual(r.group, ll.G_A)

    def test_建物の定義が現行の形式なら_原因のファイルは付けない(self):
        self.assertEqual(self.row(M_BUILD, old=()), ll.Row(ll.G_A, '定義は現行の形式', (), None))

    def test_廃止の知らせは_建物の語があっても_A_にしない(self):
        r = self.row('Using deprecated property supply_node')
        self.assertEqual((r.group, r.sub), (ll.G_E, '未分類'))

    def test_MOD_を入れないログにもある文は_無関係(self):
        r = self.row(M_BUILD, base=frozenset([M_BUILD]))
        self.assertEqual((r.group, r.files), (ll.G_BASE, ()))

    def test_MOD_の上書きが隠している名前は_B(self):
        self.assertEqual(self.row(M_IDEA_NEW), ll.Row(ll.G_B, 'アイデア', (IDEAS_A,), 'new_idea'))
        self.assertEqual(self.row('Invalid subunit category: category_new'), ll.Row(ll.G_B, 'ユニットの区分', (TAGS,), 'category_new'))
        r = self.row('common/x.txt:3: has_game_rule: game rule new_rule does not exist')
        self.assertEqual((r.group, r.sub, r.files), (ll.G_B, 'ゲームルール', (RULES,)))

    def test_同じ名前が_2_本にあれば_両方を原因にする(self):
        self.assertEqual(self.row(M_TWICE), ll.Row(ll.G_B, 'スクリプトトリガー', (T1, T2), 'twice_trigger'))

    def test_ゲームルールの選択肢が無い文は_ルールのファイルを原因にする(self):
        r = self.row('common/x.txt:3: B is not valid for the rule my_rule')
        self.assertEqual(r, ll.Row(ll.G_B, 'ゲームルール', (RULES,), None))
        r = self.row('common/x.txt:3: B is not valid for the rule unknown_rule')
        self.assertEqual(r.group, ll.G_E)

    def test_上書きしていないファイルの名前は_E(self):
        r = self.row('common/national_focus/x.txt:10: add_ideas: Invalid idea: free_idea')
        self.assertEqual((r.group, r.sub, r.files), (ll.G_E, 'バニラのファイルは上書きしていないのに定義が無い: Invalid idea', ()))

    def test_MOD_にも定義がある名前と_どこにも無い名前は_E(self):
        for name in ('shared_idea', 'mod_idea', 'nowhere_idea'):
            r = self.row(f'common/national_focus/x.txt:10: add_ideas: Invalid idea: {name}')
            self.assertEqual((r.group, r.sub, r.files), (ll.G_E, '定義の場所が分からない: Invalid idea', ()), name)

    def test_廃止された書き方は_C(self):
        self.assertEqual(self.row(M_AI).sub, 'AI テンプレート (common/ai_templates)')
        r = self.row(f'Error: "Unknown modifier: gone_factor, near line: 9" in file: "{IDEAS_A}" near line: 9')
        self.assertEqual((r.group, r.sub), (ll.G_C, '無くなった補正名 (MOD のファイル)'))
        r = self.row('Error: "Unknown modifier: gone_factor, near line: 9" in file: "common/ideas/zz.txt" near line: 9')
        self.assertEqual((r.group, r.sub), (ll.G_C, '無くなった補正名 (バニラのファイル)'))

    def test_人物の重複は_D(self):
        self.assertEqual(self.row(M_DUP), ll.Row(ll.G_D, 'Multiple character have the', (), None))
        self.assertEqual(self.row('Several characters have the name Foo Bar').sub, 'Several characters have the')

    def test_画面と画像は_F(self):
        self.assertEqual(self.row(M_GUI), ll.Row(ll.G_F, 'GUI', (), None))
        self.assertEqual(self.row("Couldn't find texture file gfx/x.dds").sub, '画像が無い')

    def test_どれにも当てはまらない文は_未分類(self):
        self.assertEqual(self.row(M_OTHER), ll.Row(ll.G_E, '未分類', (), None))

    def test_並びは入力と同じ(self):
        es = [('09:50:40', 'no_game_date', m) for m in ALL]
        rows = ll.classify(es, self.mod, self.van_index, self.mod_index, frozenset([M_BASE]), (BUILDINGS,))
        self.assertEqual([r.group for r in rows], [ll.G_A, ll.G_B, ll.G_B, ll.G_B, ll.G_C, ll.G_D, ll.G_F, ll.G_E, ll.G_BASE])


class TallyTest(Trees):
    def setUp(self):
        self.es = [('09:50:40', 'no_game_date', m) for m in ALL]
        self.rows = ll.classify(self.es, self.mod, self.van_index, self.mod_index, frozenset([M_BASE]), (BUILDINGS,))
        self.res = ll.tally(self.es, self.rows)

    def test_まとまりごとの件数は_足すとエントリの数になる(self):
        self.assertEqual(sum(self.res['groups'].values()), len(ALL))
        self.assertEqual(self.res['groups'][ll.G_B], 3)
        self.assertEqual(sum(self.res['types'].values()), len(ALL))

    def test_原因のファイルは_エントリが行き着いた数(self):
        self.assertEqual(dict(self.res['cause_files']), {BUILDINGS: 1, IDEAS_A: 2, T1: 1, T2: 1})
        self.assertEqual(self.res['with_cause'], 4)                     # ファイルの数ではなく，エントリの数
        self.assertEqual(self.res['cause_names'][IDEAS_A], {'new_idea'})  # 同じ名前は 1 個に数える
        self.assertEqual(ll.reaching(self.rows, [T1, T2]), 1)           # 2 本に行き着くエントリも 1 件
        self.assertEqual(ll.reaching(self.rows, []), 0)

    def test_未分類の型(self):
        self.assertEqual(dict(self.res['rest']), {ll.template(M_OTHER): 1})

    def test_型ごとの件数は_件数の多い順(self):
        rows = ll.type_rows(self.res['types'])
        self.assertEqual(rows[0], [2, ll.G_B, 'アイデア', ll.template(M_IDEA_NEW)])
        self.assertEqual([r[0] for r in rows], sorted((r[0] for r in rows), reverse=True))


class CompareTest(unittest.TestCase):
    def test_まとまりと型を前回と比べる(self):
        prev = [{'entries': '5', 'group': 'A', 'sub': 's', 'template': 't1'}, {'entries': '2', 'group': 'E', 'sub': 's', 'template': 't2'}]
        now = [{'entries': 1, 'group': 'E', 'sub': 's', 'template': 't2'}, {'entries': 3, 'group': 'E', 'sub': 's', 'template': 't3'}]
        groups, added, gone = ll.compare_types(prev, now)
        self.assertEqual(groups, {'A': (5, 0), 'E': (2, 4)})
        self.assertEqual((added, gone), ({'t3': 3}, {'t1': 5}))

    def test_原因のファイルを前回と比べる(self):
        prev = [{'rel': 'a', 'entries': '10'}, {'rel': 'b', 'entries': '4'}, {'rel': 'c', 'entries': '1'}]
        now = collections.Counter({'b': 4, 'c': 3, 'd': 2})
        self.assertEqual(ll.compare_causes(prev, now), [('a', 10, 0), ('c', 1, 3), ('d', 0, 2)])   # 変わらない b は出さない


class MainTest(Trees):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.log = write(self.work.name, 'logs/error.log', log_text(*ALL))
        self.base = write(self.work.name, 'logs/base.log', log_text(M_BASE))

    def path(self, name):
        return os.path.join(self.work.name, name)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ll.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def rows(self, name):
        with open(self.path(name), 'rb') as f:
            data = f.read()
        self.assertNotIn(b'\r', data)
        self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
        return [line.split('\t') for line in data.decode('utf-8').split('\n')[:-1]]

    def test_集計して_3_つの表を書き出す(self):
        code, out, err = self.run_main(self.log, self.mod, self.van, '--base', self.base, '--out', self.path('out.tsv'),
                                       '--causes', self.path('causes.tsv'), '--types', self.path('types.tsv'))
        self.assertEqual((code, err), (0, ''))
        self.assertIn(f'エントリ: {len(ALL)}', out)
        self.assertIn(f'MOD の建物の定義: 古い形式 ({BUILDINGS})', out)
        self.assertRegex(out, r'(?m)^\s+3\s+33\.3%\s+B\. ')
        self.assertIn('原因のファイルが分かったエントリ: 4 (44.4%)', out)
        rows = self.rows('out.tsv')
        self.assertEqual(rows[0], ll.OUT_COLS)
        self.assertEqual([r[2] for r in rows[1:]], [ll.G_A, ll.G_B, ll.G_B, ll.G_B, ll.G_C, ll.G_D, ll.G_F, ll.G_E, ll.G_BASE])
        self.assertEqual(rows[4][4], f'{T1};{T2}')
        causes = self.rows('causes.tsv')
        self.assertEqual(causes[0], ll.CAUSE_COLS)
        self.assertEqual(causes[1][:4], [IDEAS_A, '-', '2', '1'])
        types = self.rows('types.tsv')
        self.assertEqual(types[0], ll.TYPE_COLS)
        self.assertEqual(sum(int(r[0]) for r in types[1:]), len(ALL))

    def test_仕分けの区分と_古い版の調査の列を付ける(self):
        cls = write(self.work.name, 'cls.tsv', f'rel\tbucket\n{IDEAS_A.upper()}\t2c: 衝突あり\n')
        old = write(self.work.name, 'old.tsv', f'rel\tkind\tnearest\tdist_near\tconf_base\tconf_after\n{IDEAS_A}\tclean\t1.9.3\t7\t3\t0\n')
        code, out, _ = self.run_main(self.log, self.mod, self.van, '--classification', cls, '--old-tsv', old, '--causes', self.path('causes.tsv'))
        self.assertEqual(code, 0)
        self.assertRegex(out, r'(?m)^\s+2\s+区分 2c\s+' + re.escape(IDEAS_A) + '$')
        self.assertEqual(self.rows('causes.tsv')[1], [IDEAS_A, '2c', '2', '1', 'clean', '1.9.3', '7', '3', '0'])

    def test_前回の表と比べる(self):
        self.run_main(self.log, self.mod, self.van, '--causes', self.path('c1.tsv'), '--types', self.path('t1.tsv'))
        log2 = write(self.work.name, 'logs/error2.log', log_text(M_IDEA_NEW, M_OTHER, 'A brand new kind of message'))
        code, out, _ = self.run_main(log2, self.mod, self.van, '--prev-types', self.path('t1.tsv'), '--prev-causes', self.path('c1.tsv'))
        self.assertEqual(code, 0)
        self.assertRegex(out, r'(?m)^\s+1\s+0\s+-1\s+A\. 建物$')
        self.assertRegex(out, r'(?m)^\s+3\s+1\s+-2\s+B\. ')
        self.assertRegex(out, r'(?m)^\s+9\s+3\s+-6\s+合計$')
        self.assertIn('--- 新しく出た型: 1 型，1 件', out)
        self.assertIn('件数が減ったファイル: 4 本 (うち 0 件になったもの 3 本)，計 -4 件', out)
        self.assertRegex(out, r'(?m)^\s+1\s+0\s+-1\s+' + re.escape(BUILDINGS) + '$')

    def test_grep_に合うエントリを_割り振りつきで出す(self):
        code, out, _ = self.run_main(self.log, self.mod, self.van, '--grep', 'Invalid idea', '--show', 1)
        self.assertEqual(code, 0)
        self.assertIn('--grep に合うエントリ: 2 件 (先頭 1 件)', out)
        self.assertEqual(out.count('[B.] '), 1)

    def test_空のログでも落ちない(self):
        empty = write(self.work.name, 'logs/empty.log', '')
        code, out, _ = self.run_main(empty, self.mod, self.van)
        self.assertEqual(code, 0)
        self.assertIn('エントリ: 0', out)

    def test_無いファイルを渡したら_何も書かずに終わる(self):
        cases = [
            (self.path('no.log'), self.mod, self.van),
            (self.log, self.path('no-mod'), self.van),
            (self.log, self.mod, self.log),                          # フォルダの所にファイル
            (self.log, self.mod, self.van, '--base', self.path('no-base.log')),
            (self.log, self.mod, self.van, '--prev-types', self.path('no-types.tsv')),
        ]
        for args in cases:
            code, out, err = self.run_main(*args, '--types', self.path('never.tsv'))
            self.assertEqual((code, out), (2, ''), args)
            self.assertIn('見つからない', err)
        self.assertFalse(os.path.exists(self.path('never.tsv')))

    def test_ログと_MOD_とバニラを書き換えない(self):
        before = snapshot(self.tmp.name), snapshot(os.path.join(self.work.name, 'logs'))
        self.run_main(self.log, self.mod, self.van, '--base', self.base, '--out', self.path('out.tsv'),
                      '--causes', self.path('causes.tsv'), '--types', self.path('types.tsv'))
        self.assertEqual((snapshot(self.tmp.name), snapshot(os.path.join(self.work.name, 'logs'))), before)

    def test_コマンドとして動き_出力は_UTF8(self):
        r = subprocess.run([sys.executable, '-I', TOOL, self.log, self.mod, self.van], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        self.assertIn(f'エントリ: {len(ALL)}', r.stdout.decode('utf-8'))
        r = subprocess.run([sys.executable, '-I', TOOL, self.path('no.log'), self.mod, self.van], capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn('error.log が見つからない', r.stderr.decode('utf-8'))


if __name__ == '__main__':
    unittest.main()
