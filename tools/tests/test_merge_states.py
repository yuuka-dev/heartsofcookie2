# -*- coding: utf-8 -*-
"""merge_states.py の検査．実行: python -I tools/tests/test_merge_states.py"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import merge_overrides as mo  # noqa: E402
import merge_states as ms  # noqa: E402

BOM = b'\xef\xbb\xbf'

BASE = b'''state={
	id=1
	name="STATE_1"
	manpower = 1000
	state_category = town
	resources={
		oil=5 # was: 4
	}
	history={
		owner = AAA
		add_core_of = AAA
		victory_points = { 10 5 } # Capital
		buildings = {
			infrastructure = 3
			industrial_complex = 1
			20 = {
				naval_base = 1
			}
		}
	}
	provinces={
		10 20 30
	}
	buildings_max_level_factor=1.000
	local_supplies=0.0
}
'''

# 現行バニラ: 州 40 を足し，石炭を足し，DLC 条件のブロックを足した．書式も少し違う
THEIRS = b'''state = {
	id = 1
	name = "STATE_1"
	manpower = 1000
	state_category = town
	resources = {
		oil = 5 # was: 4
		coal = 7
	}
	history = {
		owner = AAA
		add_core_of = AAA
		victory_points = { 10 5 } # Capital
		buildings = {
			infrastructure = 3
			industrial_complex = 1
			20 = {
				naval_base = 1
			}
		}
		1939.1.1 = {
			IF = {
				limit = { has_dlc = "X" }
				add_core_of = CCC
			}
		}
	}
	provinces = {
		10 20 30 40
	}
	buildings_max_level_factor = 1.000
	local_supplies = 0.0
}
'''


def view(body):
    return ms.kv_view(mo.parse_tree(body))


SLOTS = {b'rural': 2, b'town': 4, b'city': 6}


def merged(ours, base=BASE, theirs=THEIRS, **kw):
    return ms.merge_state(base, ours, theirs, **kw)


class Scanner(unittest.TestCase):
    def test_tokens_have_exact_spans(self):
        src = b'a = { b="x } # y" # c = 1\n  d >= 3 }\n'
        toks = ms.scan(src)
        self.assertEqual([t.text for t in toks], [b'a', b'=', b'{', b'b', b'=', b'"x } # y"', b'd', b'>=', b'3', b'}'])
        for t in toks:
            self.assertEqual(src[t.start:t.end], t.text)

    def test_cst_matches_parse_tree(self):
        samples = [BASE, THEIRS, b'', b'}\na = { b = 1\n', b'a = \n}\n= b\nc =', b'color = rgb { 1 2 3 }\nx = y\n{ 1 2 }\n',
                   b'a = { IF = { limit = { NOT = { x = 1 } } } v < 3 "q" }\n', b'a="unterminated\nb=1\n']
        for s in samples:
            self.assertEqual(ms.cst_as_tree(ms.parse_cst(s)), mo.parse_tree(s), s)

    def test_block_spans(self):
        src = b'a = {\n\tb = 1\n}\nc = 2\n'
        root = ms.parse_cst(src)
        a = root.children[0]
        self.assertEqual(src[a.start:a.end], b'a = {\n\tb = 1\n}')
        self.assertEqual(src[a.open:a.open + 1], b'{')
        self.assertEqual(src[a.close:a.close + 1], b'}')
        b = a.children[0]
        self.assertEqual(src[b.start:b.end], b'b = 1')
        self.assertEqual(src[b.vtok.start:b.vtok.end], b'1')


class View(unittest.TestCase):
    def test_victory_points_and_provinces(self):
        v = view(BASE)
        self.assertEqual(v[((b'state', b'history'), b'victory_points[10]')], [b'5'])
        self.assertEqual(sorted(v[((b'state',), b'provinces')]), [b'10', b'20', b'30'])
        self.assertEqual(v[((b'state', b'history', b'buildings', b'20'), b'naval_base')], [b'=1'])

    def test_keyword_case_is_folded(self):
        v = view(THEIRS)
        self.assertEqual(v[((b'state', b'history', b'1939.1.1', b'if'), b'add_core_of')], [b'=CCC'])


class Classify(unittest.TestCase):
    def issues(self, ours, base=BASE, theirs=THEIRS, **kw):
        return [k for k, _ in ms.classify(view(base), view(ours), view(theirs), **kw)]

    def test_one_sided_changes_are_clean(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000').replace(b'owner = AAA', b'owner = BBB')
        self.assertEqual(self.issues(ours), [])

    def test_scalar_conflict(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800')
        self.assertEqual(self.issues(ours, theirs=theirs), ['conflict'])

    def test_same_change_on_both_sides_is_clean(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 5000')
        self.assertEqual(self.issues(ours, theirs=theirs), [])

    def test_multi_valued_changed_on_both_sides(self):
        ours = BASE.replace(b'add_core_of = AAA', b'add_core_of = BBB')
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = DDD\n')
        self.assertEqual(self.issues(ours, theirs=theirs), ['multi'])

    def test_moved_province(self):
        # MOD が州 30 の勝利点を足したが，現行では州 30 が別のステートへ移っている
        ours = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 5 }\n\t\tvictory_points = { 30 3 }')
        theirs = THEIRS.replace(b'10 20 30 40', b'10 20 40')
        self.assertEqual(self.issues(ours, theirs=theirs), ['moved'])
        self.assertEqual(self.issues(ours), [])          # 州 30 が残っていれば問題なし

    def test_moved_province_building(self):
        ours = BASE.replace(b'naval_base = 1', b'naval_base = 5')
        theirs = THEIRS.replace(b'10 20 30 40', b'10 30 40').replace(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n', b'')
        self.assertIn('moved', self.issues(ours, theirs=theirs))

    def test_ownership_clash(self):
        ours = BASE.replace(b'owner = AAA', b'owner = BBB')
        theirs = THEIRS.replace(b'add_core_of = CCC', b'ZZZ = { transfer_state = PREV }')
        self.assertEqual(self.issues(ours, theirs=theirs), ['ownership'])

    def test_transfer_to_the_same_owner_is_not_a_clash(self):
        ours = BASE.replace(b'owner = AAA', b'owner = BBB')
        theirs = THEIRS.replace(b'add_core_of = CCC', b'transfer_state_to = BBB')
        self.assertEqual(self.issues(ours, theirs=theirs), [])
        theirs = THEIRS.replace(b'add_core_of = CCC', b'BBB = { transfer_state = PREV }')
        self.assertEqual(self.issues(ours, theirs=theirs), [])

    def test_transfer_without_owner_change_is_clean(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'add_core_of = CCC', b'transfer_state_to = ZZZ')
        self.assertEqual(self.issues(ours, theirs=theirs), [])

    def test_mod_changing_provinces(self):
        ours = BASE.replace(b'10 20 30', b'10 20')
        self.assertEqual(self.issues(ours), ['provinces'])


class Merge(unittest.TestCase):
    def check(self, ours, expected, base=BASE, theirs=THEIRS, **kw):
        r = merged(ours, base, theirs, **kw)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.problems, [])
        self.assertEqual(r.out, expected)
        return r

    def test_no_mod_change_returns_canvas_exactly(self):
        self.check(BASE, THEIRS)

    def test_value_replace_keeps_everything_else(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000').replace(b'oil=5', b'oil=50')
        self.check(ours, THEIRS.replace(b'manpower = 1000', b'manpower = 5000').replace(b'oil = 5 # was: 4', b'oil = 50 # was: 4'))

    def test_quoted_value_replace(self):
        ours = BASE.replace(b'name="STATE_1"', b'name="MY STATE"')
        self.check(ours, THEIRS.replace(b'name = "STATE_1"', b'name = "MY STATE"'))

    def test_insert_scalar_after_last_scalar_sibling(self):
        ours = BASE.replace(b'industrial_complex = 1\n', b'industrial_complex = 1\n\t\t\tarms_factory = 4\n')
        self.check(ours, THEIRS.replace(b'\t\t\tindustrial_complex = 1\n', b'\t\t\tindustrial_complex = 1\n\t\t\tarms_factory = 4\n'))

    def test_insert_into_resources_block(self):
        ours = BASE.replace(b'oil=5 # was: 4\n', b'oil=5 # was: 4\n\t\tsteel=10\n')
        self.check(ours, THEIRS.replace(b'\t\tcoal = 7\n', b'\t\tcoal = 7\n\t\tsteel = 10\n'))

    def test_insert_into_one_line_and_empty_blocks(self):
        base = b'state={\n\tid=1\n\tresources={ oil=5 }\n\tprovinces={ 1 }\n}\n'
        ours = b'state={\n\tid=1\n\tresources={ oil=5 steel=10 }\n\tprovinces={ 1 }\n}\n'
        theirs = b'state = {\n\tid = 1\n\tresources = { oil = 5 }\n\tprovinces = { 1 2 }\n}\n'
        self.check(ours, b'state = {\n\tid = 1\n\tresources = { oil = 5 steel = 10 }\n\tprovinces = { 1 2 }\n}\n', base, theirs)
        base2, ours2 = base.replace(b'{ oil=5 }', b'{}'), ours.replace(b'{ oil=5 steel=10 }', b'{ steel=10 }')
        self.check(ours2, b'state = {\n\tid = 1\n\tresources = { steel = 10 }\n\tprovinces = { 1 2 }\n}\n',
                   base2, theirs.replace(b'{ oil = 5 }', b'{}'))
        self.check(ours2, b'state = {\n\tid = 1\n\tresources = {\n\t\tsteel = 10\n\t}\n\tprovinces = { 1 2 }\n}\n',
                   base2, theirs.replace(b'{ oil = 5 }', b'{\n\t}'))

    def test_delete_whole_line_with_comment(self):
        ours = BASE.replace(b'\t\tvictory_points = { 10 5 } # Capital\n', b'').replace(b'\tlocal_supplies=0.0\n', b'')
        self.check(ours, THEIRS.replace(b'\t\tvictory_points = { 10 5 } # Capital\n', b'').replace(b'\tlocal_supplies = 0.0\n', b''),
                   stale='mod')

    def test_delete_inside_one_line_block(self):
        base = b'state={\n\tid=1\n\tresources={ oil=5 steel=3 }\n\tprovinces={ 1 }\n}\n'
        ours = b'state={\n\tid=1\n\tresources={ steel=3 }\n\tprovinces={ 1 }\n}\n'
        theirs = b'state = {\n\tid = 1\n\tresources = { oil = 5 steel = 3 coal = 1 }\n\tprovinces = { 1 }\n}\n'
        self.check(ours, b'state = {\n\tid = 1\n\tresources = { steel = 3 coal = 1 }\n\tprovinces = { 1 }\n}\n', base, theirs,
                   stale='mod')

    def test_delete_multi_line_statement(self):
        base = b'state={\n\tid=1\n\thistory={\n\t\towner = A\n\t\tvictory_points = {\n\t\t\t5 1 # x\n\t\t}\n\t}\n\tprovinces={ 5 }\n}\n'
        ours = base.replace(b'\t\tvictory_points = {\n\t\t\t5 1 # x\n\t\t}\n', b'')
        theirs = base.replace(b'provinces={ 5 }', b'provinces={ 5 6 }')
        self.check(ours, theirs.replace(b'\t\tvictory_points = {\n\t\t\t5 1 # x\n\t\t}\n', b''), base, theirs, stale='mod')

    def test_victory_points_change_and_add(self):
        ours = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 20 }\n\t\tvictory_points = { 30 3 }')
        self.check(ours, THEIRS.replace(b'\t\tvictory_points = { 10 5 } # Capital\n',
                                        b'\t\tvictory_points = { 10 20 } # Capital\n\t\tvictory_points = { 30 3 }\n'))

    def test_core_replace_add_remove(self):
        # 1 つ消して 1 つ足す = その場で置き換え．さらに 1 つ足す = 同じキーの最後の行の後ろ
        ours = BASE.replace(b'add_core_of = AAA', b'add_core_of = BBB\n\t\tadd_core_of = EEE')
        r = merged(ours)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.problems, [])
        self.assertIn(b'\t\tadd_core_of = BBB\n\t\tadd_core_of = EEE\n\t\tvictory_points', r.out)
        self.assertNotIn(b'add_core_of = AAA', r.out)
        self.assertIn(b'add_core_of = CCC', r.out)          # バニラが足した分は残る
        ours = BASE.replace(b'\t\tadd_core_of = AAA\n', b'')
        self.check(ours, THEIRS.replace(b'\t\tadd_core_of = AAA\n', b''), stale='mod')

    def test_new_block_is_created_from_mod(self):
        base = b'state={\n\tid=1\n\tmanpower=10\n\thistory={\n\t\towner = A\n\t}\n\tprovinces={ 5 }\n}\n'
        ours = base.replace(b'\tmanpower=10\n', b'\tmanpower=10\n\tresources={\n\t\tsteel=4\n\t\toil=2\n\t}\n')
        theirs = b'state = {\r\n\tid = 1\r\n\tmanpower = 10\r\n\thistory = {\r\n\t\towner = A\r\n\t}\r\n\tprovinces = { 5 6 }\r\n}\r\n'
        r = merged(ours, base, theirs)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.problems, [])
        self.assertIn(b'\tprovinces = { 5 6 }\r\n\tresources={\r\n\t\tsteel=4\r\n\t\toil=2\r\n\t}\r\n}', r.out)   # MOD の書き方のまま
        self.assertEqual(r.out.count(b'\n'), r.out.count(b'\r\n'))      # 足した行も土台の改行コード

    def test_new_block_keeps_mod_comments_and_blank_lines(self):
        base = b'state={\n  id=1\n  manpower=10\n  provinces={ 5 }\n}\n'
        block = b'  resources={\r\n    steel= 4\t\t# \xe9\x8b\xbc\xe9\x89\x84\r\n\r\n    oil=2   \r\n  } # end\r\n'
        ours = base.replace(b'\n', b'\r\n').replace(b'  manpower=10\r\n', b'  manpower=10\r\n' + block)
        theirs = b'state = {\n\tid = 1\n\tmanpower = 10\n\tprovinces = { 5 6 }\n}\n'
        r = merged(ours, base, theirs)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, b'state = {\n\tid = 1\n\tmanpower = 10\n\tprovinces = { 5 6 }\n'
                                b'\tresources={\n\t  steel= 4\t\t# \xe9\x8b\xbc\xe9\x89\x84\n\n\t  oil=2\n\t} # end\n}\n')
        self.assertEqual(ms.lost_comments(base, ours, r.out), [])

    def test_new_block_written_on_one_line_in_mod(self):
        base = b'state={\n\tid=1\n\tmanpower=10\n\tprovinces={ 5 }\n}\n'
        ours = base.replace(b'\tmanpower=10\n', b'\tmanpower=10 resources={ steel=4 } # x\n')
        theirs = b'state = {\n\tid = 1\n\tmanpower = 10\n\tprovinces = { 5 6 }\n}\n'
        r = merged(ours, base, theirs)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'\tprovinces = { 5 6 }\n', b'\tprovinces = { 5 6 }\n\tresources = {\n\t\tsteel = 4\n\t}\n'))

    def test_new_nested_block_under_existing_parent(self):
        ours = BASE.replace(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n',
                            b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n\t\t\t30 = {\n\t\t\t\tnaval_base = 3\n\t\t\t\tbunker = 2\n\t\t\t}\n')
        self.check(ours, THEIRS.replace(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n',
                                        b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n\t\t\t30 = {\n\t\t\t\tnaval_base = 3\n\t\t\t\tbunker = 2\n\t\t\t}\n'))

    def test_change_inside_keyword_block_with_other_case(self):
        base = BASE.replace(b'\t}\n\tprovinces', b'\t\t1939.1.1 = {\n\t\t\tif = {\n\t\t\t\tlimit = { has_dlc = "X" }\n\t\t\t\tadd_core_of = CCC\n\t\t\t}\n\t\t}\n\t}\n\tprovinces')
        ours = base.replace(b'add_core_of = CCC', b'add_core_of = QQQ')
        self.check(ours, THEIRS.replace(b'add_core_of = CCC', b'add_core_of = QQQ'), base)

    def test_bom_and_eol_follow_canvas(self):
        theirs = BOM + THEIRS.replace(b'\n', b'\r\n')
        ours = BOM + BASE.replace(b'manpower = 1000', b'manpower = 5000').replace(b'industrial_complex = 1\n', b'industrial_complex = 1\n\t\t\tarms_factory = 4\n')
        r = merged(ours, BASE, theirs)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.out, BOM + THEIRS.replace(b'manpower = 1000', b'manpower = 5000')
                         .replace(b'\t\t\tindustrial_complex = 1\n', b'\t\t\tindustrial_complex = 1\n\t\t\tarms_factory = 4\n').replace(b'\n', b'\r\n'))
        r = merged(BOM + BASE.replace(b'manpower = 1000', b'manpower = 5000'), BOM + BASE, THEIRS)   # 土台に BOM が無ければ付けない
        self.assertFalse(r.out.startswith(BOM))

    def test_insert_at_end_of_file_without_newline(self):
        base = b'state={\n\tid=1\n\tprovinces={ 5 }\n}'
        ours = b'state={\n\tid=1\n\tmanpower=3\n\tprovinces={ 5 }\n}'
        theirs = b'state = {\n\tid = 1\n\tprovinces = { 5 6 }\n}'
        self.check(ours, b'state = {\n\tid = 1\n\tmanpower = 3\n\tprovinces = { 5 6 }\n}', base, theirs)

    def test_same_change_on_both_sides_is_noop(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 5000')
        self.check(ours, theirs, BASE, theirs)

    def test_issue_blocks_output(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800')
        r = merged(ours, BASE, theirs)
        self.assertIsNone(r.out)
        self.assertEqual([k for k, _ in r.issues], ['conflict'])

    def test_ambiguous_duplicate_block_is_not_edited(self):
        theirs = THEIRS.replace(b'\t\t1939.1.1 = {', b'\t\tbuildings = {\n\t\t\tair_base = 1\n\t\t}\n\t\t1939.1.1 = {')
        ours = BASE.replace(b'industrial_complex = 1\n', b'industrial_complex = 1\n\t\t\tarms_factory = 4\n')
        r = merged(ours, BASE, theirs)
        self.assertIsNone(r.out)
        self.assertEqual([k for k, _ in r.issues], ['unsupported'])

    def test_operator_change_is_not_edited(self):
        base = BASE.replace(b'local_supplies=0.0', b'local_supplies=0.0\n\tx > 1')
        ours = base.replace(b'x > 1', b'x < 1')
        theirs = THEIRS.replace(b'local_supplies = 0.0', b'local_supplies = 0.0\n\tx > 1')
        r = merged(ours, base, theirs)
        # 値 (演算子込み) が変わった扱いになる．演算子が違う置き換えはしない
        self.assertIsNone(r.out)
        self.assertEqual([k for k, _ in r.issues], ['unsupported'])

    def test_result_view_equals_expected_view(self):
        ours = (BASE.replace(b'manpower = 1000', b'manpower = 5000').replace(b'state_category = town', b'state_category = megalopolis')
                .replace(b'owner = AAA', b'owner = BBB').replace(b'infrastructure = 3', b'infrastructure = 8')
                .replace(b'naval_base = 1', b'naval_base = 5').replace(b'\tbuildings_max_level_factor=1.000\n', b'')
                .replace(b'oil=5 # was: 4\n', b'oil=50\n\t\tsteel=10\n'))
        r = merged(ours, stale='mod')
        self.assertEqual(r.issues, [])
        self.assertEqual(r.problems, [])
        got = view(r.out)
        self.assertEqual(got[((b'state',), b'manpower')], [b'=5000'])
        self.assertEqual(got[((b'state', b'resources'), b'coal')], [b'=7'])            # バニラの追加
        self.assertEqual(got[((b'state', b'resources'), b'steel')], [b'=10'])          # MOD の追加
        self.assertEqual(sorted(got[((b'state',), b'provinces')]), [b'10', b'20', b'30', b'40'])
        self.assertNotIn(((b'state',), b'buildings_max_level_factor'), got)
        self.assertEqual(mo.brace_balance(r.out), 0)


class Canon(unittest.TestCase):
    def test_numbers_are_compared_by_value(self):
        self.assertEqual(ms.canon(b'=0.000'), ms.canon(b'=0.0'))
        self.assertEqual(ms.canon(b'=16.000'), b'=16')
        self.assertEqual(ms.canon(b'=1.50'), b'=1.5')
        self.assertEqual(ms.canon(b'=1000'), b'=1000')
        self.assertEqual(ms.canon(b'=-0.0'), b'=0')
        self.assertEqual(ms.canon(b'<3.0'), b'<3')
        self.assertEqual(ms.canon(b'5'), b'5')
        self.assertEqual(ms.canon(b'=-2.50'), b'=-2.5')

    def test_other_values_are_left_alone(self):
        for v in (b'="1.0"', b'=1939.1.1', b'=yes', b'=AAA', b'=', b'=1.', b'=.5', b'=1e3'):
            self.assertEqual(ms.canon(v), v)


class Stale(unittest.TestCase):
    """MOD がバニラより下げた・消した項目は，古いままなだけかもしれないので，勝手に書き込まない．"""

    def issues(self, ours, base=BASE, theirs=THEIRS, **kw):
        return [k for k, _ in ms.classify(view(base), view(ours), view(theirs), **kw)]

    def test_number_format_only_is_not_a_change(self):
        ours = BASE.replace(b'buildings_max_level_factor=1.000', b'buildings_max_level_factor=1.0').replace(b'oil=5 ', b'oil=5.000 ')
        r = merged(ours)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.out, THEIRS)
        self.assertEqual(sum(r.ops.values()), 0)

    def test_number_format_only_does_not_conflict(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 1000.0')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800')
        r = merged(ours, theirs=theirs)
        self.assertEqual(r.issues, [])
        self.assertEqual(r.out, theirs)

    def test_written_value_keeps_mod_spelling(self):
        ours = BASE.replace(b'local_supplies=0.0', b'local_supplies=2.50')
        r = merged(ours)
        self.assertEqual(r.out, THEIRS.replace(b'local_supplies = 0.0', b'local_supplies = 2.50'))

    def test_lowered_value_is_held(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 500')
        self.assertEqual(self.issues(ours), ['stale'])
        self.assertIsNone(merged(ours).out)
        self.assertEqual(merged(ours, stale='mod').out, THEIRS.replace(b'manpower = 1000', b'manpower = 500'))
        r = merged(ours, stale='vanilla')
        self.assertEqual((r.issues, r.problems, r.out), ([], [], THEIRS))

    def test_raised_value_is_not_held(self):
        self.assertEqual(self.issues(BASE.replace(b'manpower = 1000', b'manpower = 1001')), [])
        self.assertEqual(self.issues(BASE.replace(b'infrastructure = 3', b'infrastructure = 3.5')), [])

    def test_lowered_victory_points_are_held(self):
        ours = BASE.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 1 }')
        self.assertEqual(self.issues(ours), ['stale'])
        self.assertEqual(self.issues(BASE.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 6 }')), [])

    def test_removed_item_is_held(self):
        for old in (b'\tlocal_supplies=0.0\n', b'\t\tvictory_points = { 10 5 } # Capital\n', b'\t\tadd_core_of = AAA\n',
                    b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n'):
            ours = BASE.replace(old, b'')
            self.assertNotEqual(ours, BASE)
            self.assertEqual(self.issues(ours), ['stale'], old)
            r = merged(ours, stale='vanilla')
            self.assertEqual((r.issues, r.problems, r.out), ([], [], THEIRS), old)

    def test_partial_removal_of_multi_valued_is_held(self):
        base = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = BBB')
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = BBB\n')
        ours = base.replace(b'\t\tadd_core_of = BBB\n', b'')
        self.assertEqual(self.issues(ours, base, theirs), ['stale'])

    def test_replacement_and_addition_are_not_held(self):
        self.assertEqual(self.issues(BASE.replace(b'add_core_of = AAA', b'add_core_of = BBB')), [])
        self.assertEqual(self.issues(BASE.replace(b'owner = AAA', b'owner = BBB')), [])
        self.assertEqual(self.issues(BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = BBB')), [])

    def test_removal_also_done_by_vanilla_is_not_held(self):
        ours = BASE.replace(b'\tlocal_supplies=0.0\n', b'')
        theirs = THEIRS.replace(b'\tlocal_supplies = 0.0\n', b'')
        r = merged(ours, theirs=theirs)
        self.assertEqual((r.issues, r.out), ([], theirs))

    def test_lower_category_is_held_when_slots_are_known(self):
        down = BASE.replace(b'state_category = town', b'state_category = rural')
        up = BASE.replace(b'state_category = town', b'state_category = city')
        other = BASE.replace(b'state_category = town', b'state_category = my_own')
        self.assertEqual(self.issues(down, slots=SLOTS), ['stale'])
        self.assertEqual(self.issues(up, slots=SLOTS), [])
        self.assertEqual(self.issues(other, slots=SLOTS), [])      # 枠の分からない区分は MOD の変更として扱う
        self.assertEqual(self.issues(down), [])                    # 枠の表が無ければ向きは分からない

    def test_stale_item_does_not_hide_other_changes(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 500').replace(b'infrastructure = 3', b'infrastructure = 8')
        r = merged(ours, stale='vanilla')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'infrastructure = 3', b'infrastructure = 8'))

    def test_verify_follows_the_same_rule(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 500')
        lowered = THEIRS.replace(b'manpower = 1000', b'manpower = 500')
        self.assertEqual(ms.verify(BASE, ours, THEIRS, THEIRS, stale='vanilla'), [])
        self.assertTrue(ms.verify(BASE, ours, THEIRS, lowered, stale='vanilla'))
        self.assertEqual(ms.verify(BASE, ours, THEIRS, lowered, stale='mod'), [])
        self.assertTrue(ms.verify(BASE, ours, THEIRS, THEIRS, stale='mod'))
        self.assertTrue(ms.verify(BASE, ours, THEIRS, lowered))    # 保留のままなら，どちらの結果も通さない


class Olds(unittest.TestCase):
    """古い版のバニラと同じ値は「MOD が直していない」と見なし，現行バニラに合わせる．どの版とも違う値は MOD の変更．"""

    CORES = ((b'state', b'history'), b'add_core_of')

    def old(self, body, name='1.8.2'):
        return (name, view(body))

    def issues(self, *a, **kw):
        return [k for k, _ in merged(*a, **kw).issues]

    def test_value_equal_to_old_vanilla_follows_current(self):
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        r = merged(old, olds=[self.old(old)])                    # MOD は古い版のまま
        self.assertEqual((r.issues, r.problems, r.out), ([], [], THEIRS))
        self.assertEqual(self.issues(old), ['stale'])            # 古い版が無いと，MOD が下げたように見える

    def test_value_not_in_any_version_is_a_mod_change(self):
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        raised = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        self.assertEqual(merged(raised, olds=[self.old(old)]).out, THEIRS.replace(b'manpower = 1000', b'manpower = 5000'))
        lowered = BASE.replace(b'manpower = 1000', b'manpower = 700')
        self.assertEqual(self.issues(lowered, olds=[self.old(old)]), ['stale'])
        self.assertEqual(merged(lowered, olds=[self.old(old)], stale='mod').out, THEIRS.replace(b'manpower = 1000', b'manpower = 700'))

    def test_old_value_is_not_a_conflict(self):
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800')
        self.assertEqual(self.issues(old, theirs=theirs), ['conflict'])
        r = merged(old, theirs=theirs, olds=[self.old(old)])
        self.assertEqual((r.issues, r.problems, r.out), ([], [], theirs))

    def test_item_missing_in_old_vanilla_and_in_mod(self):
        old = BASE.replace(b'\t\tvictory_points = { 10 5 } # Capital\n', b'').replace(b'\tlocal_supplies=0.0\n', b'')
        r = merged(old, olds=[self.old(old)])
        self.assertEqual((r.issues, r.problems, r.out), ([], [], THEIRS))

    def test_any_of_several_versions_explains(self):
        v1 = BASE.replace(b'manpower = 1000', b'manpower = 300')
        v2 = BASE.replace(b'manpower = 1000', b'manpower = 500').replace(b'infrastructure = 3', b'infrastructure = 9')
        ours = BASE.replace(b'manpower = 1000', b'manpower = 300').replace(b'infrastructure = 3', b'infrastructure = 9')
        r = merged(ours, olds=[self.old(v2, '1.9.3'), self.old(v1, '1.5.4')])
        self.assertEqual((r.issues, r.out), ([], THEIRS))

    def test_mod_addition_on_top_of_old_vanilla(self):
        # 基準の中核州は AAA と SCO．古い版は AAA だけ．MOD は古い版に ISR を足した
        base = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = SCO')
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = SCO\n')
        ours = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = ISR')
        olds = [self.old(BASE)]
        self.assertEqual(self.issues(ours, base, theirs, olds=olds), ['multi'])
        r = merged(ours, base, theirs, olds=olds, multi='merge')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR', b'=SCO'])
        # 古い版が無いと，SCO を ISR に置き換えたように見える
        self.assertEqual(sorted(view(merged(ours, base, theirs).out)[self.CORES]), [b'=AAA', b'=ISR'])
        # multi=mod なら，MOD が直した項目は丸ごと MOD の値
        r = merged(ours, base, theirs, olds=olds, multi='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR'])

    def test_provinces_equal_to_old_vanilla(self):
        old = BASE.replace(b'10 20 30', b'10 20')
        self.assertEqual(self.issues(old), ['provinces'])
        r = merged(old, olds=[self.old(old)])
        self.assertEqual((r.issues, r.out), ([], THEIRS))

    def test_victory_point_on_moved_province_from_old_vanilla(self):
        old = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 5 }\n\t\tvictory_points = { 30 3 }')
        theirs = THEIRS.replace(b'10 20 30 40', b'10 20 40')
        self.assertEqual(self.issues(old, theirs=theirs), ['moved'])
        r = merged(old, theirs=theirs, olds=[self.old(old)])
        self.assertEqual((r.issues, r.out), ([], theirs))

    def test_owner_equal_to_old_vanilla_is_not_a_mod_owner(self):
        old = BASE.replace(b'owner = AAA', b'owner = BBB')
        theirs = THEIRS.replace(b'add_core_of = CCC', b'ZZZ = { transfer_state = PREV }')
        self.assertEqual(self.issues(old, theirs=theirs), ['ownership'])
        r = merged(old, theirs=theirs, olds=[self.old(old)])
        self.assertEqual((r.issues, r.out), ([], theirs))

    def test_keep_old_keeps_mod_value_for_named_keys(self):
        old = BASE.replace(b'infrastructure = 3', b'infrastructure = 8').replace(b'manpower = 1000', b'manpower = 500')
        self.assertEqual(merged(old, olds=[self.old(old)]).out, THEIRS)
        r = merged(old, olds=[self.old(old)], keep_old=('infrastructure',))
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'infrastructure = 3', b'infrastructure = 8'))   # このキーだけ MOD の値を保つ
        r = merged(BASE.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 9 }'),
                   olds=[self.old(BASE.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 9 }'))], keep_old=('victory_points',))
        self.assertEqual(r.out, THEIRS.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 9 }'))

    def test_nearest_version_is_used_and_ties_prefer_base(self):
        pk = self.CORES
        o = [b'=AAA', b'=ISR']
        b = [b'=AAA', b'=SCO']
        self.assertEqual(ms.effective_base(pk, o, b, [('1.9.3', {pk: [b'=BBB', b'=AAA']}), ('1.8.2', {pk: [b'=AAA']})]), ([b'=AAA'], '1.8.2'))
        self.assertEqual(ms.effective_base(pk, o, b, [('1.9.3', {pk: [b'=AAA', b'=BBB']})]), (b, None))      # 同点なら基準
        self.assertEqual(ms.effective_base(pk, o, b, [('1.9.3', {pk: [b'=AAA']}), ('1.8.2', {pk: [b'=AAA']})]), ([b'=AAA'], '1.9.3'))  # 同点なら先に渡した版
        self.assertEqual(ms.effective_base(pk, o, b, []), (b, None))

    def test_partly_old_block_is_rebuilt_from_mod_changes_only(self):
        base = b'state={\n\tid=1\n\tmanpower=10\n\tprovinces={ 5 }\n}\n'
        old = base.replace(b'\tmanpower=10\n', b'\tmanpower=10\n\tresources={\n\t\tsteel=5\n\t}\n')
        ours = base.replace(b'\tmanpower=10\n', b'\tmanpower=10\n\tresources={\n\t\tsteel=5 # old\n\t\toil=3\n\t}\n')
        theirs = b'state = {\n\tid = 1\n\tmanpower = 10\n\tprovinces = { 5 6 }\n}\n'
        r = merged(ours, base, theirs, olds=[('1.8.2', view(old))])
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'\tprovinces = { 5 6 }\n', b'\tprovinces = { 5 6 }\n\tresources = {\n\t\toil = 3\n\t}\n'))

    def test_scalar_missing_in_old_version_does_not_become_the_base(self):
        # 古い版には local_supplies が無い．MOD は基準 0.0 を 5.0 に上げた．現行は基準のまま
        old = BASE.replace(b'\tlocal_supplies=0.0\n', b'')
        ours = BASE.replace(b'local_supplies=0.0', b'local_supplies=5.0')
        r = merged(ours, olds=[self.old(old)])
        self.assertEqual((r.issues, r.problems), ([], []))       # 「双方が足した」扱いにしない
        self.assertEqual(r.out, THEIRS.replace(b'local_supplies = 0.0', b'local_supplies = 5.0'))
        pk = ((b'state',), b'local_supplies')
        self.assertEqual(ms.effective_base(pk, [b'=5'], [b'=0'], [('1.8.2', {})]), ([b'=0'], None))
        self.assertEqual(ms.effective_base(pk, [], [b'=0'], [('1.8.2', {})]), ([], '1.8.2'))   # MOD にも無ければ，古い版と同じ

    def test_lowered_scalar_missing_in_old_version_is_still_stale(self):
        old = BASE.replace(b'\tbuildings_max_level_factor=1.000\n', b'')
        ours = BASE.replace(b'buildings_max_level_factor=1.000', b'buildings_max_level_factor=0.5')
        theirs = THEIRS.replace(b'buildings_max_level_factor = 1.000', b'buildings_max_level_factor = 1.500')
        self.assertEqual(self.issues(ours, olds=[self.old(old)]), ['stale'])
        self.assertEqual(self.issues(ours, theirs=theirs, olds=[self.old(old)]), ['conflict'])
        self.assertEqual(self.issues(ours, olds=[self.old(old)], conflict='mod'), ['stale'])    # conflict の規則で素通りしない

    def test_additive_key_uses_the_nearest_version_even_with_single_values(self):
        # 古い版には中核州が無く，基準で AAA が足された．MOD は ISR を足した (AAA を消したのではない)
        self.assertEqual(ms.effective_base(self.CORES, [b'=ISR'], [b'=AAA'], [('1.5.4', {})]), ([], '1.5.4'))
        old = BASE.replace(b'\t\tadd_core_of = AAA\n', b'')
        ours = BASE.replace(b'add_core_of = AAA', b'add_core_of = ISR')
        self.assertEqual(self.issues(ours, olds=[self.old(old)]), ['multi'])
        r = merged(ours, olds=[self.old(old)], multi='merge', conflict='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR'])
        self.assertEqual(sorted(view(merged(ours).out)[self.CORES]), [b'=ISR'])                 # 古い版が無ければ置き換え

    def test_transfer_added_after_the_old_version_is_flagged_for_mod_owner(self):
        # 基準と現行には 1938 年に BBB へ渡すブロックがある．古い版と MOD には無い
        blk = b'\t\t1938.6.1 = {\n\t\t\towner = BBB\n\t\t}\n'
        base = BASE.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n' + blk)
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n' + blk)
        ours = BASE.replace(b'owner = AAA', b'owner = ISR')                                    # MOD は所有国を ISR にした
        olds = [self.old(BASE)]
        self.assertEqual(self.issues(ours, base, theirs), ['stale'])                           # 古い版が無いと，MOD が消したように見える
        self.assertEqual(self.issues(ours, base, theirs, olds=olds), ['ownership'])
        r = merged(BASE, base, theirs, olds=olds)                                              # 所有国が古い版のままなら，現行のまま
        self.assertEqual((r.issues, r.out), ([], theirs))

    def test_verify_uses_the_same_versions(self):
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        self.assertEqual(ms.verify(BASE, old, THEIRS, THEIRS, olds=[self.old(old)]), [])
        self.assertTrue(ms.verify(BASE, old, THEIRS, THEIRS.replace(b'manpower = 1000', b'manpower = 500'), olds=[self.old(old)]))


class Policies(unittest.TestCase):
    """保留にする代わりに，決めた規則で解く．"""

    CORES = ((b'state', b'history'), b'add_core_of')

    def test_conflict_takes_mod_value_when_asked(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000').replace(b'victory_points = { 10 5 }', b'victory_points = { 10 50 }')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800').replace(b'victory_points = { 10 5 }', b'victory_points = { 10 7 }')
        self.assertIsNone(merged(ours, theirs=theirs).out)
        r = merged(ours, theirs=theirs, conflict='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'manpower = 800', b'manpower = 5000').replace(b'victory_points = { 10 7 }', b'victory_points = { 10 50 }'))

    def test_conflict_where_vanilla_removed_the_item(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'\tmanpower = 1000\n', b'')
        r = merged(ours, theirs=theirs, conflict='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'\tlocal_supplies = 0.0\n', b'\tlocal_supplies = 0.0\n\tmanpower = 5000\n'))

    def test_conflict_where_mod_removed_the_item(self):
        ours = BASE.replace(b'\tlocal_supplies=0.0\n', b'')
        theirs = THEIRS.replace(b'local_supplies = 0.0', b'local_supplies = 4.0')
        r = merged(ours, theirs=theirs, conflict='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'\tlocal_supplies = 4.0\n', b''))

    def test_multi_merge_adds_and_removes_by_value(self):
        base = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = BBB')
        ours = base.replace(b'\t\tadd_core_of = BBB\n', b'\t\tadd_core_of = ISR\n')                 # BBB を消して ISR を足した
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = BBB\n\t\tadd_core_of = NEW\n')
        self.assertEqual([k for k, _ in merged(ours, base, theirs).issues], ['multi'])
        r = merged(ours, base, theirs, multi='merge')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR', b'=NEW'])

    def test_multi_takes_the_mod_value_when_asked(self):
        base = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = BBB')
        ours = base.replace(b'\t\tadd_core_of = BBB\n', b'\t\tadd_core_of = ISR\n')
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = BBB\n\t\tadd_core_of = NEW\n')
        r = merged(ours, base, theirs, multi='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR'])         # バニラが足した NEW は入れない
        self.assertEqual(ms.verify(base, ours, theirs, r.out, multi='mod'), [])
        self.assertTrue(ms.verify(base, ours, theirs, r.out, multi='merge'))

    def test_block_removed_by_vanilla_is_recreated_for_mod_values(self):
        theirs = THEIRS.replace(b'\tresources = {\n\t\toil = 5 # was: 4\n\t\tcoal = 7\n\t}\n', b'')
        self.assertNotEqual(theirs, THEIRS)
        ours = BASE.replace(b'oil=5 # was: 4', b'oil=50 # boosted')
        self.assertEqual([k for k, _ in merged(ours, theirs=theirs).issues], ['conflict'])
        r = merged(ours, theirs=theirs, conflict='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out)[((b'state', b'resources'), b'oil')], [b'=50'])
        self.assertIn(b'oil=50 # boosted', r.out)                                      # MOD の書き方とコメントごと写る

    def test_block_emptied_by_deletion_is_removed(self):
        port = b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n'
        self.assertIn(port, THEIRS)
        r = merged(BASE.replace(port, b''), stale='mod')                               # MOD は州 20 の港を消した
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(port, b''))                             # 空の 20 = { } を残さない
        self.assertEqual(dict(r.ops), {'行の削除': 1, 'ブロックの削除': 1})

    def test_block_with_other_content_stays(self):
        ours = BASE.replace(b'\tresources={\n\t\toil=5 # was: 4\n\t}\n', b'')
        r = merged(ours, stale='mod')                                                  # MOD は資源を消したが，バニラが石炭を足している
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'\t\toil = 5 # was: 4\n', b''))

    def test_nested_blocks_emptied_by_deletion_are_removed_together(self):
        blk = b'\t\t1939.1.1 = {\n\t\t\tIF = {\n\t\t\t\tlimit = { has_dlc = "X" }\n\t\t\t\tadd_core_of = CCC\n\t\t\t}\n\t\t}\n'
        self.assertIn(blk, THEIRS)
        base = BASE.replace(b'\t\tvictory_points = { 10 5 } # Capital\n', b'\t\tvictory_points = { 10 5 } # Capital\n' + blk)
        r = merged(BASE, base, THEIRS, stale='mod')                                    # 基準にあった条件つきブロックを MOD が消した
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(blk, b''))                              # 条件だけ・枠だけを残さない

    def test_block_receiving_a_new_line_is_not_removed(self):
        # 州 20 の港を消し，同じブロックに沿岸砲台を足す
        ours = BASE.replace(b'\t\t\t\tnaval_base = 1\n', b'\t\t\t\tcoastal_bunker = 2\n')
        r = merged(ours, stale='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'\t\t\t\tnaval_base = 1\n', b'\t\t\t\tcoastal_bunker = 2\n'))

    def test_multi_merge_does_not_double_a_value_added_by_both(self):
        ours = BASE.replace(b'add_core_of = AAA', b'add_core_of = AAA\n\t\tadd_core_of = XXX\n\t\tadd_core_of = ISR')
        theirs = THEIRS.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n\t\tadd_core_of = XXX\n\t\tadd_core_of = YYY\n')
        r = merged(ours, theirs=theirs, multi='merge')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[self.CORES]), [b'=AAA', b'=ISR', b'=XXX', b'=YYY'])

    def test_merge_counts(self):
        self.assertEqual(ms.merge_counts([b'a', b'b'], [b'a', b'c'], [b'a', b'b', b'd']), [b'a', b'c', b'd'])
        self.assertEqual(ms.merge_counts([b'a'], [b'a', b'x'], [b'a', b'x']), [b'a', b'x'])
        self.assertEqual(ms.merge_counts([b'a', b'a'], [b'a'], [b'a', b'a', b'a']), [b'a'])          # 両方が違う個数にしたら MOD の個数
        self.assertEqual(ms.merge_counts([b'a'], [], [b'a', b'b']), [b'b'])

    def test_verify_follows_the_policies(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        theirs = THEIRS.replace(b'manpower = 1000', b'manpower = 800')
        out = theirs.replace(b'manpower = 800', b'manpower = 5000')
        self.assertEqual(ms.verify(BASE, ours, theirs, out, conflict='mod'), [])
        self.assertTrue(ms.verify(BASE, ours, theirs, theirs, conflict='mod'))
        self.assertTrue(ms.verify(BASE, ours, theirs, out))                                         # 保留のままなら通さない

    def test_unknown_rule_is_rejected(self):
        with self.assertRaises((TypeError, ValueError)):
            merged(BASE, nonsense='x')
        with self.assertRaises(ValueError):
            merged(BASE, conflict='vanilla')


class DuplicateKeys(unittest.TestCase):
    """同じキーが 2 行あるとき (MOD の強化値と，古いバニラの行が両方残っているファイル)．

    ゲームがどちらの行を使うかは並びで決まるので，値の組だけでなく並びも MOD のとおりにする．
    """
    MP = ((b'state',), b'manpower')
    # MOD: 先頭の行を 7000 にし，古い 1000 の行が後ろに残っている
    OURS = BASE.replace(b'\tmanpower = 1000\n', b'\tmanpower = 7000\n').replace(
        b'\tlocal_supplies=0.0\n', b'\tlocal_supplies=0.0\n\tmanpower=1000\n')

    def test_fixture(self):
        self.assertEqual(view(self.OURS)[self.MP], [b'=7000', b'=1000'])

    def test_order_follows_the_mod(self):
        r = merged(self.OURS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out)[self.MP], [b'=7000', b'=1000'])

    def test_order_follows_the_mod_when_vanilla_changed_the_value(self):
        theirs = THEIRS.replace(b'\tmanpower = 1000\n', b'\tmanpower = 900 # lowered\n')
        for multi in ('mod', 'merge'):                                                 # 足し合わせるキーではないので，merge でも MOD の並び
            r = merged(self.OURS, theirs=theirs, multi=multi)
            self.assertEqual((r.issues, r.problems), ([], []), multi)
            self.assertEqual(view(r.out)[self.MP], [b'=7000', b'=1000'], multi)
        self.assertEqual([k for k, _ in merged(self.OURS, theirs=theirs).issues], ['multi'])   # 既定は保留

    def test_verify_detects_a_swapped_order(self):
        good = merged(self.OURS).out
        swapped = good.replace(b'7000', b'@@@@').replace(b'1000', b'7000').replace(b'@@@@', b'1000')
        self.assertEqual(sorted(view(swapped)[self.MP]), sorted(view(good)[self.MP]))
        self.assertNotEqual(view(swapped)[self.MP], view(good)[self.MP])
        self.assertEqual(ms.verify(BASE, self.OURS, THEIRS, good), [])
        self.assertTrue(ms.verify(BASE, self.OURS, THEIRS, swapped))

    def test_swapped_order_in_the_mod_counts_as_a_change(self):
        dup = b'\tmanpower = 1000\n\tmanpower = 2000\n'                              # バニラ自身が 2 行持っている
        base = BASE.replace(b'\tmanpower = 1000\n', dup)
        theirs = THEIRS.replace(b'\tmanpower = 1000\n', dup)
        ours = base.replace(dup, b'\tmanpower = 2000\n\tmanpower = 1000\n')           # MOD は並びだけを入れ替えた
        r = merged(ours, base, theirs)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out)[self.MP], [b'=2000', b'=1000'])
        self.assertEqual(merged(base, base, theirs).out, theirs)                       # 入れ替えていなければ，現行のまま

    def test_extra_line_is_removed_and_order_kept(self):
        dup = b'\tmanpower = 1000\n\tmanpower = 2000\n\tmanpower = 3000\n'
        base = BASE.replace(b'\tmanpower = 1000\n', dup)
        theirs = THEIRS.replace(b'\tmanpower = 1000\n', dup)
        ours = base.replace(dup, b'\tmanpower = 3000\n\tmanpower = 1000\n')           # 2000 を消し，並びを変えた
        r = merged(ours, base, theirs, stale='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out)[self.MP], [b'=3000', b'=1000'])

    def test_work_canvas_with_the_mod_order_is_untouched(self):
        r = merged(self.OURS, canvas_raw=self.OURS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out)[self.MP], [b'=7000', b'=1000'])
        self.assertEqual(view(r.out)[((b'state', b'resources'), b'coal')], [b'=7'])    # バニラが足した石炭は入る
        self.assertIn(b'\tmanpower = 7000\n', r.out)
        self.assertIn(b'\tmanpower=1000\n', r.out)

    def test_core_order_is_free(self):
        CORES = ((b'state', b'history'), b'add_core_of')
        ours = BASE.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = ZZZ\n\t\tadd_core_of = AAA\n')
        r = merged(ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(r.out)[CORES]), [b'=AAA', b'=ZZZ'])
        swapped = r.out.replace(b'add_core_of = ZZZ', b'add_core_of = @@@').replace(
            b'add_core_of = AAA', b'add_core_of = ZZZ').replace(b'add_core_of = @@@', b'add_core_of = AAA')
        self.assertNotEqual(swapped, r.out)
        self.assertEqual(sorted(view(swapped)[CORES]), [b'=AAA', b'=ZZZ'])
        self.assertEqual(ms.verify(BASE, ours, THEIRS, swapped), [])                   # 中核州は並びを問わない


class TakeVanilla(unittest.TestCase):
    """MOD が変えていても現行バニラの値にするキー (--take-vanilla)．"""
    LS = ((b'state',), b'local_supplies')
    BASE5 = BASE.replace(b'local_supplies=0.0', b'local_supplies=5.0')
    THEIRS6 = THEIRS.replace(b'local_supplies = 0.0', b'local_supplies = 6.0')
    KEYS = ('local_supplies',)

    def test_fixture(self):
        self.assertEqual((view(self.BASE5)[self.LS], view(self.THEIRS6)[self.LS]), ([b'=5.0'], [b'=6.0']))

    def test_lowered_value_gives_way_to_vanilla(self):
        ours = BASE                                                                    # MOD は 5.0 を 0.0 にした
        self.assertTrue(merged(ours, self.BASE5, self.THEIRS6).issues)                 # 既定は保留
        self.assertEqual(view(merged(ours, self.BASE5, self.THEIRS6, stale='mod', conflict='mod').out)[self.LS], [b'=0.0'])
        r = merged(ours, self.BASE5, self.THEIRS6, take_vanilla=self.KEYS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, self.THEIRS6)

    def test_raised_value_gives_way_too(self):
        ours = self.BASE5.replace(b'local_supplies=5.0', b'local_supplies=9.0')
        self.assertEqual(view(merged(ours, self.BASE5, self.THEIRS6, conflict='mod').out)[self.LS], [b'=9.0'])
        r = merged(ours, self.BASE5, self.THEIRS6, take_vanilla=self.KEYS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, self.THEIRS6)

    def test_other_keys_keep_the_mod_value(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 7000')
        r = merged(ours, self.BASE5, self.THEIRS6, take_vanilla=self.KEYS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, self.THEIRS6.replace(b'manpower = 1000', b'manpower = 7000'))

    def test_key_removed_by_the_mod_comes_back(self):
        ours = BASE.replace(b'\tlocal_supplies=0.0\n', b'')
        r = merged(ours, self.BASE5, self.THEIRS6, take_vanilla=self.KEYS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, self.THEIRS6)

    def test_victory_points_are_named_without_the_province(self):
        ours = BASE.replace(b'victory_points = { 10 5 }', b'victory_points = { 10 9 }')
        self.assertEqual(view(merged(ours).out)[((b'state', b'history'), b'victory_points[10]')], [b'9'])
        r = merged(ours, take_vanilla=('victory_points',))
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS)

    def test_work_canvas_gets_the_vanilla_value(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 7000')
        r = merged(ours, self.BASE5, self.THEIRS6, canvas_raw=ours, take_vanilla=self.KEYS)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertIn(b'\tlocal_supplies=6.0\n', r.out)                                # 書式は MOD のまま，値はバニラ
        self.assertIn(b'\tmanpower = 7000\n', r.out)

    def test_verify_follows_the_same_rule(self):
        ours = BASE
        out = merged(ours, self.BASE5, self.THEIRS6, take_vanilla=self.KEYS).out
        self.assertEqual(ms.verify(self.BASE5, ours, self.THEIRS6, out, take_vanilla=self.KEYS), [])
        self.assertTrue(ms.verify(self.BASE5, ours, self.THEIRS6, out, stale='mod', conflict='mod'))   # 指定が無ければ MOD の 0.0 があるべき値

    def test_old_version_does_not_matter(self):
        ours = BASE                                                                    # MOD の 0.0 が，どの版とも違っていても
        olds = [('1.12.14', view(self.BASE5.replace(b'local_supplies=5.0', b'local_supplies=4.0')))]
        r = merged(ours, self.BASE5, self.THEIRS6, olds=olds, take_vanilla=self.KEYS, stale='mod', conflict='mod')
        self.assertEqual(r.out, self.THEIRS6)


def _write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(body)


class Renamed(unittest.TestCase):
    """バニラが名前を変えたステート (仕分けの 2e)．同じ ID の現行バニラのファイルを探し，その名前で書き出す．"""
    HEAD = 'rel\tkind\tbase_src\ttheirs_src\tbucket\n'
    OLD, NEW = 'history/states/1-Old Name.txt', 'history/states/1-New Name.txt'
    OURS = BASE.replace(b'manpower = 1000', b'manpower = 7000')
    WANT = THEIRS.replace(b'manpower = 1000', b'manpower = 7000')

    def tree(self, tmp, ours=None, theirs_name='1-New Name.txt', rows=None):
        mod, base, theirs = (os.path.join(tmp, x) for x in ('mod', 'base', 'theirs'))
        _write(os.path.join(mod, self.OLD), self.OURS if ours is None else ours)
        _write(os.path.join(base, self.OLD), BASE)
        _write(os.path.join(theirs, 'history', 'states', theirs_name), THEIRS)
        _write(os.path.join(theirs, 'history', 'states', '2-Other.txt'), THEIRS.replace(b'id = 1', b'id = 2'))
        tsv = os.path.join(tmp, 'c.tsv')
        with open(tsv, 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.HEAD + (rows or f'{self.OLD}\ttext\troot\t\t2e gone\n'))
        return mod, base, theirs, tsv

    def run_main(self, *args):
        argv, out = sys.argv, io.StringIO()
        sys.argv = ['merge_states.py'] + list(args)
        try:
            with contextlib.redirect_stdout(out):
                rc = ms.main()
        finally:
            sys.argv = argv
        return rc, out.getvalue()

    def report(self, path):
        with open(path, encoding='utf-8', newline='') as f:
            lines = f.read().split('\n')
        head = lines[0].split('\t')
        return [dict(zip(head, ln.split('\t'))) for ln in lines[1:] if ln]

    def test_state_files_by_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            _write(os.path.join(theirs, 'history', 'states', '1-Zzz copy.txt'), THEIRS)          # 同じ ID の 2 本目は使わない
            _write(os.path.join(theirs, 'history', 'states', 'no id.txt'), b'state = { }\n')
            files = ms.state_files(theirs)
            self.assertEqual({k: os.path.basename(v) for k, v in files.items()}, {1: '1-New Name.txt', 2: '2-Other.txt'})

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep = os.path.join(tmp, 'r.tsv')
            rc, out = self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--report', rep)
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(os.path.join(mod, self.OLD)))
            self.assertFalse(os.path.exists(os.path.join(mod, self.NEW)))
            rec = self.report(rep)[0]
            self.assertEqual(rec['status'], 'ready')
            self.assertIn('1-New Name.txt', rec['note'])

    def test_apply_writes_under_the_new_name_and_removes_the_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep = os.path.join(tmp, 'r.tsv')
            rc, out = self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--apply', '--report', rep)
            self.assertEqual(rc, 0)
            self.assertFalse(os.path.exists(os.path.join(mod, self.OLD)))
            self.assertEqual(mo.read(os.path.join(mod, self.NEW)), self.WANT)
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            # もう一度実行しても，ファイルは変わらない (git の版を渡さないと MOD の元が分からないので，保留になる)
            rc, out = self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--apply', '--report', rep)
            self.assertEqual(mo.read(os.path.join(mod, self.NEW)), self.WANT)
            self.assertFalse(os.path.exists(os.path.join(mod, self.OLD)))

    def git(self, cwd, *args):
        subprocess.run([mo.GIT, '-C', cwd, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                        '-c', 'core.autocrlf=false', '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True)

    def test_with_a_git_revision_runs_are_repeatable_and_verifiable(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            self.git(mod, 'init', '-q')
            self.git(mod, 'add', '-A')
            self.git(mod, 'commit', '-q', '-m', 'v0')
            rep = os.path.join(tmp, 'r.tsv')
            args = (mod, base, theirs, tsv, '--bucket', '2e', '--report', rep)
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.report(rep)[0]['status'], 'untouched')               # まだ新しい名前になっていない
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'unchanged')
            self.assertEqual(mo.read(os.path.join(mod, self.NEW)), self.WANT)
            self.assertFalse(os.path.exists(os.path.join(mod, self.OLD)))
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.report(rep)[0]['status'], 'ok')
            _write(os.path.join(mod, self.OLD), self.OURS)                               # 古い名前のファイルが残っていたら
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.report(rep)[0]['status'], 'ng')                      # 検査で見つかる
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'diverged')                # 断りなしには消さない
            self.assertTrue(os.path.exists(os.path.join(mod, self.OLD)))
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply', '--overwrite')
            self.assertFalse(os.path.exists(os.path.join(mod, self.OLD)))
            self.assertEqual(mo.read(os.path.join(mod, self.NEW)), self.WANT)

    def test_out_dir_uses_the_new_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            outd = os.path.join(tmp, 'out')
            self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--out-dir', outd)
            self.assertEqual(mo.read(os.path.join(outd, self.NEW)), self.WANT)
            self.assertFalse(os.path.exists(os.path.join(outd, self.OLD)))

    def test_work_canvas_keeps_the_mod_formatting_under_the_new_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--canvas', 'work', '--apply')
            got = mo.read(os.path.join(mod, self.NEW))
            self.assertFalse(os.path.exists(os.path.join(mod, self.OLD)))
            self.assertEqual(view(got), view(self.WANT))
            self.assertIn(b'state={\n\tid=1\n', got)                                    # MOD の書式

    def test_state_missing_from_current_vanilla_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, theirs_name='3-Unrelated.txt')
            os.remove(os.path.join(theirs, 'history', 'states', '3-Unrelated.txt'))
            rep = os.path.join(tmp, 'r.tsv')
            self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--apply', '--report', rep)
            self.assertEqual(self.report(rep)[0]['status'], 'missing')
            self.assertEqual(mo.read(os.path.join(mod, self.OLD)), self.OURS)            # 何も消さない

    def test_held_file_is_neither_written_nor_renamed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ours = BASE.replace(b'manpower = 1000', b'manpower = 500')                   # 下げた: 既定では保留
            mod, base, theirs, tsv = self.tree(tmp, ours=ours)
            rep = os.path.join(tmp, 'r.tsv')
            self.run_main(mod, base, theirs, tsv, '--bucket', '2e', '--apply', '--report', rep)
            self.assertEqual(self.report(rep)[0]['status'], 'held')
            self.assertEqual(mo.read(os.path.join(mod, self.OLD)), ours)
            self.assertFalse(os.path.exists(os.path.join(mod, self.NEW)))

    def test_same_name_rows_work_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, theirs_name='1-Old Name.txt',
                                               rows=f'{self.OLD}\ttext\troot\troot\t2c both\n')
            rep = os.path.join(tmp, 'r.tsv')
            self.run_main(mod, base, theirs, tsv, '--bucket', '2c', '--apply', '--report', rep)
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            self.assertEqual(self.report(rep)[0]['note'], '')
            self.assertEqual(mo.read(os.path.join(mod, self.OLD)), self.WANT)


# MOD が州 20 の港を 5 にした．現行バニラでは，州 20 は別のステート (ID 2) へ移っている
OURS_NB = BASE.replace(b'naval_base = 1', b'naval_base = 5')
THEIRS_GONE = THEIRS.replace(b'10 20 30 40', b'10 30 40').replace(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1\n\t\t\t}\n', b'')
NB = ((b'state', b'history', b'buildings', b'20'), b'naval_base')
DEST = b'''state = {
	id = 2
	name = "STATE_2"
	manpower = 500
	state_category = rural
	history = {
		owner = AAA
		buildings = {
			infrastructure = 1
			20 = {
				naval_base = 1 # port
			}
		}
	}
	provinces = {
		20 50
	}
	local_supplies = 0.0
}
'''
DEST_5 = DEST.replace(b'naval_base = 1 # port', b'naval_base = 5 # port')


class Moved(unittest.TestCase):
    """MOD が値を入れた州を，バニラが別のステートへ移している項目 (--moved carry)．"""

    def test_fixture(self):
        self.assertNotIn(NB, view(THEIRS_GONE))
        self.assertEqual((view(BASE)[NB], view(OURS_NB)[NB], view(DEST)[NB]), ([b'=1'], [b'=5'], [b'=1']))

    def test_default_is_held(self):
        r = merged(OURS_NB, theirs=THEIRS_GONE)
        self.assertIsNone(r.out)
        self.assertEqual([k for k, _ in r.issues], ['moved'])
        self.assertEqual(tuple(r.carry), ())

    def test_carry_drops_the_item_here_and_reports_it(self):
        r = merged(OURS_NB, theirs=THEIRS_GONE, moved='carry')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS_GONE)
        self.assertEqual(len(r.carry), 1)
        c = r.carry[0]
        self.assertEqual((c.prov, c.pk, c.value, c.base), (b'20', NB, [b'=5'], [b'=1']))

    def test_carry_on_the_work_canvas_removes_the_item(self):
        r = merged(OURS_NB, theirs=THEIRS_GONE, canvas_raw=OURS_NB, moved='carry')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertNotIn(NB, view(r.out))
        self.assertNotIn(b'naval_base', r.out)
        self.assertNotIn(b'20 = {', r.out)                                             # 空になったブロックは残さない
        self.assertEqual(len(r.carry), 1)

    def test_victory_point_is_carried(self):
        ours = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 5 }\n\t\tvictory_points = { 30 3 }')
        theirs = THEIRS.replace(b'10 20 30 40', b'10 20 40')
        r = merged(ours, theirs=theirs, moved='carry')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs)
        self.assertEqual([(c.prov, c.pk, c.value) for c in r.carry], [(b'30', ((b'state', b'history'), b'victory_points[30]'), [b'3'])])

    def test_item_the_mod_did_not_change_is_not_carried(self):
        r = merged(BASE, theirs=THEIRS_GONE, moved='carry')                              # 港は基準のまま
        self.assertEqual((r.issues, r.problems, tuple(r.carry)), ([], [], ()))
        self.assertEqual(r.out, THEIRS_GONE)

    def test_item_in_a_dated_block_is_still_held(self):
        ours = BASE.replace(b'\t\t}\n\t}\n\tprovinces={',
                            b'\t\t}\n\t\t1939.1.1 = {\n\t\t\tbuildings = {\n\t\t\t\t20 = {\n\t\t\t\t\tbunker = 2\n\t\t\t\t}\n\t\t\t}\n\t\t}\n\t}\n\tprovinces={')
        self.assertIn(((b'state', b'history', b'1939.1.1', b'buildings', b'20'), b'bunker'), view(ours))
        r = merged(ours, theirs=THEIRS_GONE, moved='carry')
        self.assertIsNone(r.out)
        self.assertEqual([k for k, _ in r.issues], ['moved'])

    def test_verify_needs_a_place_to_put_the_carried_items(self):
        args = (BASE, OURS_NB, THEIRS_GONE, THEIRS_GONE)
        self.assertTrue(ms.verify(*args))                                              # 既定は保留
        self.assertTrue(ms.verify(*args, moved='carry'))                               # 持っていく項目の受け取り先が無い
        got = []
        self.assertEqual(ms.verify(*args, carry=got, moved='carry'), [])
        self.assertEqual([c.pk for c in got], [NB])
        left = THEIRS.replace(b'10 20 30 40', b'10 30 40').replace(b'naval_base = 1', b'naval_base = 5')   # 元のステートに残っている
        self.assertTrue(ms.verify(BASE, OURS_NB, THEIRS_GONE, left, carry=[], moved='carry'))

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            merged(OURS_NB, theirs=THEIRS_GONE, moved='somewhere')

    # ---- 移った先のステートへの書き込み

    def test_destination_gets_the_value(self):
        items = [(NB, [b'=5'], OURS_NB)]
        r = ms.carry_to(DEST, items)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, DEST_5)                                                # 値だけが変わり，コメントも残る
        self.assertEqual(ms.verify_carry(DEST, items, r.out), [])

    def test_destination_without_the_block_gets_one(self):
        bare = DEST.replace(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 1 # port\n\t\t\t}\n', b'')
        self.assertNotIn(NB, view(bare))
        r = ms.carry_to(bare, [(NB, [b'=5'], OURS_NB)])
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out), {**view(bare), NB: [b'=5']})
        self.assertIn(b'\t\t\t20 = {\n\t\t\t\tnaval_base = 5\n\t\t\t}\n', r.out)

    def test_destination_victory_point(self):
        pk = ((b'state', b'history'), b'victory_points[20]')
        donor = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 5 }\n\t\tvictory_points = { 20 3 }')
        r = ms.carry_to(DEST, [(pk, [b'3'], donor)])
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out), {**view(DEST), pk: [b'3']})

    def test_two_values_for_one_item_cannot_be_written(self):
        r = ms.carry_to(DEST, [(NB, [b'=5'], OURS_NB), (NB, [b'=7'], OURS_NB.replace(b'naval_base = 5', b'naval_base = 7'))])
        self.assertIsNone(r.out)
        self.assertTrue(r.issues)

    def test_verify_carry_allows_only_the_carried_items(self):
        items = [(NB, [b'=5'], OURS_NB)]
        self.assertTrue(ms.verify_carry(DEST, items, DEST))                            # 値が入っていない
        self.assertTrue(ms.verify_carry(DEST, items, DEST_5.replace(b'manpower = 500', b'manpower = 501')))
        self.assertTrue(ms.verify_carry(DEST, items, DEST_5.replace(b'\tlocal_supplies = 0.0\n}', b'\tlocal_supplies = 0.0\n')))
        self.assertEqual(ms.verify_carry(DEST, items, DEST_5), [])


class MovedMain(unittest.TestCase):
    """--moved carry を付けて実行したときの，元のステートと移った先のステートの扱い．"""
    HEAD = 'rel\tkind\tbase_src\ttheirs_src\tbucket\n'
    SRC, DST = 'history/states/1-Here.txt', 'history/states/2-There.txt'
    ROW = SRC + '\ttext\troot\troot\t2c both\n'
    run_main, report, git = Renamed.run_main, Renamed.report, Renamed.git

    def tree(self, tmp, dest=DEST, rows=None):
        mod, base, theirs = (os.path.join(tmp, x) for x in ('mod', 'base', 'theirs'))
        _write(os.path.join(mod, self.SRC), OURS_NB)
        _write(os.path.join(base, self.SRC), BASE)
        _write(os.path.join(theirs, self.SRC), THEIRS_GONE)
        if dest is not None:
            _write(os.path.join(theirs, self.DST), dest)
        tsv = os.path.join(tmp, 'c.tsv')
        with open(tsv, 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.HEAD + (rows or self.ROW))
        return mod, base, theirs, tsv, os.path.join(tmp, 'r.tsv')

    def statuses(self, rep):
        return {r['rel']: r['status'] for r in self.report(rep)}

    def test_without_the_rule_the_file_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp)
            self.run_main(mod, base, theirs, tsv, '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'held'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), OURS_NB)
            self.assertFalse(os.path.exists(os.path.join(mod, self.DST)))

    def test_carry_writes_both_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp)
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'applied', self.DST: 'applied'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), THEIRS_GONE)
            self.assertEqual(mo.read(os.path.join(mod, self.DST)), DEST_5)
            notes = {r['rel']: r['note'] for r in self.report(rep)}
            self.assertIn('2-There.txt', notes[self.SRC])
            self.assertIn('1-Here.txt', notes[self.DST])

    def test_dry_run_writes_nothing_but_the_out_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp)
            outd = os.path.join(tmp, 'out')
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--report', rep, '--out-dir', outd)
            self.assertEqual(self.statuses(rep), {self.SRC: 'ready', self.DST: 'ready'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), OURS_NB)
            self.assertFalse(os.path.exists(os.path.join(mod, self.DST)))
            self.assertEqual(mo.read(os.path.join(outd, self.SRC)), THEIRS_GONE)
            self.assertEqual(mo.read(os.path.join(outd, self.DST)), DEST_5)

    def test_destination_overridden_by_the_mod_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp, rows=self.ROW + self.DST + '\ttext\troot\troot\t2a mod only\n')
            mine = DEST.replace(b'manpower = 500', b'manpower = 900')
            _write(os.path.join(mod, self.DST), mine)
            _write(os.path.join(base, self.DST), DEST)
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'held'})
            self.assertEqual(self.report(rep)[0]['issues'], 'moved:1')
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), OURS_NB)
            self.assertEqual(mo.read(os.path.join(mod, self.DST)), mine)

    def test_province_missing_from_current_vanilla_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp, dest=None)
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'held'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), OURS_NB)

    def test_value_changed_by_vanilla_too_follows_the_conflict_rule(self):
        dest3 = DEST.replace(b'naval_base = 1 # port', b'naval_base = 3 # port')
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp, dest=dest3)
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'held'})
            self.assertFalse(os.path.exists(os.path.join(mod, self.DST)))
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--conflict', 'mod', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'applied', self.DST: 'applied'})
            self.assertEqual(mo.read(os.path.join(mod, self.DST)), DEST_5)

    def test_destination_that_already_has_the_value_needs_no_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp, dest=DEST_5)
            self.run_main(mod, base, theirs, tsv, '--moved', 'carry', '--apply', '--report', rep)
            self.assertEqual(self.statuses(rep), {self.SRC: 'applied'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), THEIRS_GONE)
            self.assertFalse(os.path.exists(os.path.join(mod, self.DST)))

    def test_with_a_git_revision_runs_are_repeatable_and_verifiable(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp)
            self.git(mod, 'init', '-q')
            self.git(mod, 'add', '-A')
            self.git(mod, 'commit', '-q', '-m', 'v0')
            args = (mod, base, theirs, tsv, '--report', rep, '--moved', 'carry')
            src, dst = os.path.join(mod, self.SRC), os.path.join(mod, self.DST)
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.statuses(rep), {self.SRC: 'untouched'})              # 移った先は，まだ見ない
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.statuses(rep), {self.SRC: 'applied', self.DST: 'applied'})
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.statuses(rep), {self.SRC: 'unchanged', self.DST: 'unchanged'})
            self.assertEqual((mo.read(src), mo.read(dst)), (THEIRS_GONE, DEST_5))
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.statuses(rep), {self.SRC: 'ok', self.DST: 'ok'})
            # 移った先が手で変えられていたら，検査で見つかり，断りなしには上書きしない
            _write(dst, DEST_5.replace(b'naval_base = 5', b'naval_base = 4'))
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.statuses(rep), {self.SRC: 'ok', self.DST: 'ng'})
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.statuses(rep)[self.DST], 'diverged')
            self.assertEqual(mo.read(dst), DEST_5.replace(b'naval_base = 5', b'naval_base = 4'))
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply', '--overwrite')
            self.assertEqual(self.statuses(rep), {self.SRC: 'unchanged', self.DST: 'applied'})
            self.assertEqual(mo.read(dst), DEST_5)
            # 移った先が無くなっていたら，検査で見つかる (MOD の値がどこにも無い)
            os.remove(dst)
            self.run_main(*args, '--verify-against', 'HEAD')
            self.assertEqual(self.statuses(rep), {self.SRC: 'ok', self.DST: 'ng'})
            # --moved carry を付けずに検査すると，元のステートが食い違いになる
            self.run_main(mod, base, theirs, tsv, '--report', rep, '--verify-against', 'HEAD')
            self.assertEqual(self.statuses(rep), {self.SRC: 'ng'})

    def test_source_that_cannot_be_written_does_not_touch_the_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv, rep = self.tree(tmp)
            self.git(mod, 'init', '-q')
            self.git(mod, 'add', '-A')
            self.git(mod, 'commit', '-q', '-m', 'v0')
            edited = OURS_NB.replace(b'manpower = 1000', b'manpower = 1234')            # 元とも結果とも違う作業ツリー
            _write(os.path.join(mod, self.SRC), edited)
            self.run_main(mod, base, theirs, tsv, '--report', rep, '--moved', 'carry', '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.statuses(rep), {self.SRC: 'diverged'})
            self.assertEqual(mo.read(os.path.join(mod, self.SRC)), edited)
            self.assertFalse(os.path.exists(os.path.join(mod, self.DST)))


# MOD が所有国を BBB に変えたステートに，現行バニラが別の国 ZZZ への譲渡を足した
OURS_OWN = BASE.replace(b'owner = AAA', b'owner = BBB')
T_BLOCK = THEIRS.replace(b'\t\t\t\tadd_core_of = CCC\n',
                         b'\t\t\t\tZZZ = { transfer_state = PREV }\n\t\t\t\tadd_core_of = CCC\n\t\t\t\tremove_core_of = AAA\n')
T_LINE = THEIRS.replace(b'\t\t\t\tadd_core_of = CCC\n', b'\t\t\t\ttransfer_state_to = ZZZ\n\t\t\t\tadd_core_of = CCC\n')
T_DATED = THEIRS.replace(b'\t\t1939.1.1 = {\n', b'\t\t1939.1.1 = {\n\t\t\towner = ZZZ\n\t\t\tcontroller = ZZZ\n')


class OwnershipMod(unittest.TestCase):
    """MOD が所有国を変えたステートで，バニラが足した別の国への譲渡を入れない (--ownership mod)．"""

    def test_fixture(self):
        self.assertEqual(T_BLOCK.count(b'ZZZ'), 1)
        self.assertEqual((T_LINE.count(b'ZZZ'), T_DATED.count(b'ZZZ')), (1, 2))

    def test_default_is_held(self):
        for theirs in (T_BLOCK, T_LINE, T_DATED):
            r = merged(OURS_OWN, theirs=theirs)
            self.assertIsNone(r.out)
            self.assertEqual({k for k, _ in r.issues}, {'ownership'})

    def test_transfer_block_is_left_out_and_the_rest_of_the_condition_stays(self):
        r = merged(OURS_OWN, theirs=T_BLOCK, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, T_BLOCK.replace(b'owner = AAA', b'owner = BBB').replace(b'\t\t\t\tZZZ = { transfer_state = PREV }\n', b''))
        self.assertIn(b'limit = { has_dlc = "X" }\n\t\t\t\tadd_core_of = CCC\n\t\t\t\tremove_core_of = AAA\n', r.out)
        self.assertEqual([(ms.label(pk), vals) for pk, vals in r.skipped],
                         [('history/1939.1.1/if/ZZZ/transfer_state', [b'=PREV'])])
        self.assertEqual(r.ops['ブロックの削除'], 1)

    def test_transfer_line_is_left_out(self):
        r = merged(OURS_OWN, theirs=T_LINE, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'owner = AAA', b'owner = BBB'))

    def test_later_owner_change_is_left_out(self):
        r = merged(OURS_OWN, theirs=T_DATED, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'owner = AAA', b'owner = BBB'))

    def test_dated_block_that_becomes_empty_is_removed(self):
        theirs = THEIRS.replace(b'\t}\n\tprovinces = {', b'\t\t1940.1.1 = {\n\t\t\towner = ZZZ\n\t\t\tcontroller = ZZZ\n\t\t}\n\t}\n\tprovinces = {')
        self.assertEqual(theirs.count(b'ZZZ'), 2)
        r = merged(OURS_OWN, theirs=theirs, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, THEIRS.replace(b'owner = AAA', b'owner = BBB'))

    def test_condition_left_alone_is_not_written(self):
        # 譲渡を外すと limit だけの IF が残る形．何もしないブロックを黙って残さず，人に回す
        theirs = THEIRS.replace(b'\t\t\t\tadd_core_of = CCC\n', b'\t\t\t\tZZZ = { transfer_state = PREV }\n')
        self.assertEqual(theirs.count(b'ZZZ'), 1)
        r = merged(OURS_OWN, theirs=theirs, ownership='mod')
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'unsupported'})

    def test_vanilla_rewriting_a_transfer_keeps_the_mod_value(self):
        # MOD の元からある譲渡 (CCC へ) を，バニラが別の国 (ZZZ へ) に書き換えた: 書き換えを入れず，元の値のまま
        dated = b'\t\t}\n\t\t1939.1.1 = {\n\t\t\towner = CCC\n\t\t}\n\t}\n\tprovinces={'
        base = BASE.replace(b'\t\t}\n\t}\n\tprovinces={', dated)
        self.assertEqual(base.count(b'CCC'), 1)
        ours = base.replace(b'owner = AAA', b'owner = BBB')
        theirs = THEIRS.replace(b'\t\t1939.1.1 = {\n', b'\t\t1939.1.1 = {\n\t\t\towner = ZZZ\n')
        r = merged(ours, base, theirs, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'owner = AAA', b'owner = BBB').replace(b'owner = ZZZ', b'owner = CCC'))
        # バニラがその譲渡を消しただけなら，消える (別の国へは移していない)
        gone = merged(ours, base, THEIRS, ownership='mod')
        self.assertEqual((gone.issues, gone.problems), ([], []))
        self.assertEqual(gone.out, THEIRS.replace(b'owner = AAA', b'owner = BBB'))

    def test_transfer_to_the_mod_owner_is_kept(self):
        theirs = THEIRS.replace(b'\t\t\t\tadd_core_of = CCC\n',
                                b'\t\t\t\ttransfer_state_to = BBB\n\t\t\t\ttransfer_state_to = ZZZ\n\t\t\t\tadd_core_of = CCC\n')
        r = merged(OURS_OWN, theirs=theirs, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, theirs.replace(b'owner = AAA', b'owner = BBB').replace(b'\t\t\t\ttransfer_state_to = ZZZ\n', b''))

    def test_state_whose_owner_the_mod_did_not_change_takes_vanilla(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        r = merged(ours, theirs=T_BLOCK, ownership='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, T_BLOCK.replace(b'manpower = 1000', b'manpower = 5000'))

    def test_verify_follows_the_same_rule(self):
        good = T_BLOCK.replace(b'owner = AAA', b'owner = BBB').replace(b'\t\t\t\tZZZ = { transfer_state = PREV }\n', b'')
        self.assertEqual(ms.verify(BASE, OURS_OWN, T_BLOCK, good, ownership='mod'), [])
        self.assertTrue(ms.verify(BASE, OURS_OWN, T_BLOCK, T_BLOCK.replace(b'owner = AAA', b'owner = BBB'), ownership='mod'))   # 譲渡が残っている
        self.assertTrue(ms.verify(BASE, OURS_OWN, T_BLOCK, good))                      # 指定が無ければ保留のまま

    def test_work_canvas_cannot_take_a_part_of_the_condition(self):
        # MOD のファイルを土台にすると，条件つきのブロックを譲渡抜きで写すことになる．条件が壊れないよう，書かない
        r = merged(OURS_OWN, theirs=T_BLOCK, canvas_raw=OURS_OWN, ownership='mod')
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'unsupported'})

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            merged(OURS_OWN, theirs=T_BLOCK, ownership='vanilla')

    def test_command_line(self):
        rel = 'history/states/1-Here.txt'
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs = (os.path.join(tmp, x) for x in ('mod', 'base', 'theirs'))
            _write(os.path.join(mod, rel), OURS_OWN)
            _write(os.path.join(base, rel), BASE)
            _write(os.path.join(theirs, rel), T_DATED)
            tsv, rep = os.path.join(tmp, 'c.tsv'), os.path.join(tmp, 'r.tsv')
            with open(tsv, 'w', encoding='utf-8', newline='\n') as f:
                f.write('rel\tkind\tbase_src\ttheirs_src\tbucket\n' + rel + '\ttext\troot\troot\t2c both\n')
            Renamed.run_main(self, mod, base, theirs, tsv, '--apply', '--report', rep)
            self.assertEqual(Renamed.report(self, rep)[0]['status'], 'held')
            self.assertEqual(mo.read(os.path.join(mod, rel)), OURS_OWN)
            rc, out = Renamed.run_main(self, mod, base, theirs, tsv, '--ownership', 'mod', '--apply', '--report', rep)
            rec = Renamed.report(self, rep)[0]
            self.assertEqual(rec['status'], 'applied')
            self.assertIn('入れなかった譲渡: history/1939.1.1/controller =ZZZ, history/1939.1.1/owner =ZZZ', rec['note'])
            self.assertIn('ownership=mod', out)
            self.assertIn('入れなかった譲渡 2 件 (1 本)', out)
            self.assertEqual(mo.read(os.path.join(mod, rel)), THEIRS.replace(b'owner = AAA', b'owner = BBB'))


class Canvas(unittest.TestCase):
    """MOD のファイルを土台にして，あるべき値と違う項目だけを直す (バニラが変えていないファイル向け)．"""

    def test_mod_canvas_changes_only_what_differs(self):
        # MOD は人口を上げた (MOD の変更)．勝利点は古い版のまま (5 ではなく 3)．現行バニラは基準と同じ
        old = BASE.replace(b'victory_points = { 10 5 } # Capital', b'victory_points = { 10 3 } # Capital')
        ours = old.replace(b'manpower = 1000', b'manpower = 9000 # boosted')
        r = ms.merge_state(BASE, ours, BASE, olds=[('1.5.4', view(old))], canvas_raw=ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, ours.replace(b'{ 10 3 }', b'{ 10 5 }'))                # 書式もコメントもそのまま
        self.assertEqual(dict(r.ops), {'勝利点の変更': 1})

    def test_mod_canvas_is_untouched_when_nothing_differs(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 9000').replace(b'\n', b'\r\n')
        r = ms.merge_state(BASE, ours, BASE, canvas_raw=ours)
        self.assertEqual((r.issues, r.problems, r.out, dict(r.ops)), ([], [], ours, {}))

    def test_mod_canvas_keeps_bom_and_crlf(self):
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        ours = BOM + old.replace(b'\n', b'\r\n')
        r = ms.merge_state(BASE, ours, BASE, olds=[('1.5.4', view(old))], canvas_raw=ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, BOM + BASE.replace(b'\n', b'\r\n'))                  # 人口だけが現行の 1000 になる

    def test_mod_canvas_gets_items_vanilla_added_later(self):
        # 古い版には buildings_max_level_factor も勝利点も無く，MOD も持っていない
        old = BASE.replace(b'\tbuildings_max_level_factor=1.000\n', b'').replace(b'\t\tvictory_points = { 10 5 } # Capital\n', b'')
        ours = old.replace(b'owner = AAA', b'owner = ISR').replace(b'\n', b'\r\n')
        r = ms.merge_state(BASE, ours, BASE, olds=[('1.5.4', view(old))], canvas_raw=ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out), view(BASE.replace(b'owner = AAA', b'owner = ISR')))
        self.assertIn(b'\t\tadd_core_of = AAA\r\n\t\tvictory_points = { 10 5 }\r\n', r.out)
        self.assertIn(b'\tlocal_supplies=0.0\r\n\tbuildings_max_level_factor = 1.000\r\n', r.out)
        self.assertNotIn(b'\n', r.out.replace(b'\r\n', b''))                         # 足した行も CRLF

    def test_mod_canvas_takes_blocks_and_provinces_from_vanilla(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 9000')
        r = ms.merge_state(BASE, ours, THEIRS, canvas_raw=ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(view(r.out), view(THEIRS.replace(b'manpower = 1000', b'manpower = 9000')))
        self.assertIn(b'\tmanpower = 9000\n', r.out)
        self.assertIn(b'\tresources={\n\t\toil=5 # was: 4\n\t\tcoal = 7\n\t}\n', r.out)   # MOD の書式の中に 1 行だけ足す
        self.assertIn(b'\t\t1939.1.1 = {\n\t\t\tIF = {\n\t\t\t\tlimit = { has_dlc = "X" }\n', r.out)   # バニラのブロックを丸ごと写す
        self.assertIn(b'\t\t10 20 30 40\n', r.out)

    def test_mod_canvas_removes_a_province(self):
        ours = BASE.replace(b'10 20 30', b'10 20 30 99')
        old = ours
        r = ms.merge_state(BASE, ours, BASE, olds=[('1.5.4', view(old))], canvas_raw=ours)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, BASE)

    def test_work_canvas_differs_from_the_mod_source(self):
        # 土台は取り込み済みのファイル (現行バニラの書式)．MOD の元は v2.7.0 のまま渡す
        old = BASE.replace(b'manpower = 1000', b'manpower = 500')
        work = THEIRS.replace(b'manpower = 1000', b'manpower = 500')                    # 古い値を MOD の値として書いてしまった
        r = ms.merge_state(BASE, old, THEIRS, olds=[('1.5.4', view(old))], canvas_raw=work)
        self.assertEqual((r.issues, r.problems, r.out), ([], [], THEIRS))

    def test_conditional_block_is_not_written_partially(self):
        # MOD は古い版の条件つきブロックの中身を 1 つ変えた．基準にも現行バニラにも，そのブロックは無い
        blk_old = b'\t\tif = {\n\t\t\tlimit = { has_dlc = "Y" }\n\t\t\tadd_core_of = DDD\n\t\t}\n'
        blk_mod = blk_old.replace(b'DDD', b'ISR')
        old = BASE.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n' + blk_old)
        ours = BASE.replace(b'\t\tadd_core_of = AAA\n', b'\t\tadd_core_of = AAA\n' + blk_mod)
        r = merged(ours, olds=[('1.5.4', view(old))], multi='mod')
        self.assertIsNone(r.out)                                                        # 条件を落とした if を書かない
        self.assertEqual([k for k, _ in r.issues], ['unsupported'])
        # 条件ごと MOD が足したブロックなら，丸ごと写せる
        r = merged(ours, multi='mod')
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertIn(b'limit = { has_dlc = "Y" }', r.out)


class Comments(unittest.TestCase):
    def test_lost_comments(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000 # \xe5\xa2\x97\xe5\x93\xa1').replace(b'oil=5 # was: 4', b'oil=50 # was: 4')
        out = merged(ours).out
        self.assertEqual(ms.lost_comments(BASE, ours, out), [b'# \xe5\xa2\x97\xe5\x93\xa1'])
        self.assertEqual(ms.lost_comments(BASE, BASE, THEIRS), [])

    def test_hash_inside_quotes_is_not_a_comment(self):
        base = b'a = "x # y" # real\n'
        ours = b'a = "x # z" # real\n'
        self.assertEqual(ms.lost_comments(base, ours, base), [])


class CategorySlots(unittest.TestCase):
    def test_later_root_wins_by_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            for root, files in (('van', {'town.txt': b'state_categories={\n\ttown = {\n\t\tlocal_building_slots = 4\n\t}\n}\n',
                                         'isle.txt': b'state_categories = { large_island = { local_building_slots = 3 } }\n'}),
                                ('mod', {'town.txt': b'\xef\xbb\xbfstate_categories={\n\ttown = {\n\t\tlocal_building_slots = 8\n\t}\n}\n',
                                         'mega2.txt': b'state_categories={ megalopolis2 = { local_building_slots = 35 color = { 0 1 2 } } }\n'})):
                d = os.path.join(tmp, root, 'common', 'state_category')
                os.makedirs(d)
                for name, body in files.items():
                    with open(os.path.join(d, name), 'wb') as f:
                        f.write(body)
            slots = ms.load_category_slots(os.path.join(tmp, 'van'), os.path.join(tmp, 'mod'), os.path.join(tmp, 'none'))
            self.assertEqual({k: int(v) for k, v in slots.items()}, {b'town': 8, b'large_island': 3, b'megalopolis2': 35})


class Verify(unittest.TestCase):
    def test_verify_detects_wrong_result(self):
        ours = BASE.replace(b'manpower = 1000', b'manpower = 5000')
        good = THEIRS.replace(b'manpower = 1000', b'manpower = 5000')
        self.assertEqual(ms.verify(BASE, ours, THEIRS, good), [])
        self.assertTrue(ms.verify(BASE, ours, THEIRS, THEIRS))                          # MOD の変更が入っていない
        self.assertTrue(ms.verify(BASE, ours, THEIRS, good.replace(b'coal = 7', b'coal = 8')))   # バニラの値が変わっている
        self.assertTrue(ms.verify(BASE, ours, THEIRS, good.replace(b'\tlocal_supplies = 0.0\n}', b'\tlocal_supplies = 0.0\n')))  # 括弧


if __name__ == '__main__':
    unittest.main(verbosity=1)
