# -*- coding: utf-8 -*-
"""merge_overrides.py の検査．実行: python -I tools/tests/test_merge_overrides.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import merge_overrides as mo  # noqa: E402

BOM = b'\xef\xbb\xbf'


def crlf(text):
    return text.replace('\n', '\r\n').encode('utf-8')


def lf(text):
    return text.encode('utf-8')


BASE = 'a = 1\nb = 2\nc = 3\nd = 4\ne = 5\nf = 6\ng = 7\n'
OURS = BASE.replace('b = 2', 'b = 20')        # MOD は 2 行目を変えた
THEIRS = BASE.replace('f = 6', 'f = 60')      # バニラは 6 行目を変えた
BOTH = BASE.replace('b = 2', 'b = 20').replace('f = 6', 'f = 60')


class PureFunctions(unittest.TestCase):
    def test_split_bom(self):
        self.assertEqual(mo.split_bom(BOM + b'x'), (True, b'x'))
        self.assertEqual(mo.split_bom(b'x'), (False, b'x'))
        self.assertEqual(mo.split_bom(b''), (False, b''))

    def test_eol_counts(self):
        self.assertEqual(mo.eol_counts(b'a\r\nb\nc\rd'), (1, 1, 1))
        self.assertEqual(mo.eol_counts(b''), (0, 0, 0))

    def test_dominant_eol(self):
        self.assertEqual(mo.dominant_eol(b'a\r\nb\r\nc\n'), b'\r\n')
        self.assertEqual(mo.dominant_eol(b'a\nb\nc\r\n'), b'\n')
        self.assertEqual(mo.dominant_eol(b'no newline'), b'\r\n')

    def test_lf_round_trip(self):
        src = b'a\r\nb\r\n'
        self.assertEqual(mo.to_lf(src), b'a\nb\n')
        self.assertEqual(mo.from_lf(mo.to_lf(src), b'\r\n'), src)
        self.assertEqual(mo.from_lf(b'a\nb\n', b'\n'), b'a\nb\n')
        self.assertEqual(mo.to_lf(b'a\rb\r\nc\n'), b'a\nb\nc\n')

    def test_strip_ws(self):
        self.assertEqual(mo.strip_ws(b'a  \n\tb\t \n\n\n'), b'a\n\tb\n')
        self.assertEqual(mo.strip_ws(b'a'), b'a\n')

    def test_brace_balance_ignores_comments_and_strings(self):
        self.assertEqual(mo.brace_balance(b'a = { b = { } }\n'), 0)
        self.assertEqual(mo.brace_balance(b'a = {\n'), 1)
        self.assertEqual(mo.brace_balance(b'a = { # } } }\n}\n'), 0)
        self.assertEqual(mo.brace_balance(b'a = { name = "}}" }\n'), 0)
        self.assertEqual(mo.brace_balance(b'a = { }\r\n}\r\n'), -1)

    def test_duplicated_by_merge_detects_same_addition_on_both_sides(self):
        base = b'x = 1\ny = 2\n'
        ours = b'my_idea_definition = { }\nx = 1\ny = 2\n'
        theirs = b'x = 1\ny = 2\nmy_idea_definition = { }\n'
        merged = b'my_idea_definition = { }\nx = 1\ny = 2\nmy_idea_definition = { }\n'
        self.assertEqual(mo.duplicated_by_merge(base, ours, theirs, merged), [b'my_idea_definition = { }'])

    def test_duplicated_by_merge_ignores_different_additions_and_short_lines(self):
        base = b'x = 1\n'
        ours = b'mod_only_definition = { }\nx = 1\n}\n'
        theirs = b'x = 1\nvanilla_only_definition = { }\n}\n'
        merged = b'mod_only_definition = { }\nx = 1\nvanilla_only_definition = { }\n}\n}\n'
        self.assertEqual(mo.duplicated_by_merge(base, ours, theirs, merged), [])

    def test_source_path(self):
        self.assertEqual(mo.source_path('R', 'root', 'a/b.txt'), os.path.join('R', 'a', 'b.txt'))
        self.assertEqual(mo.source_path('R', 'dlc/dlc001_x', 'a/b.txt'), os.path.join('R', 'dlc', 'dlc001_x', 'a', 'b.txt'))
        self.assertIsNone(mo.source_path('R', 'dlc/dlc003_x!zip', 'a/b.txt'))


class Structure(unittest.TestCase):
    def test_nested_paths(self):
        leaves, keys = mo.structure(b'a = { b = 1 c = { d = 2 } }\n')
        self.assertEqual(dict(leaves), {(b'a', b'b=1'): 1, (b'a', b'c', b'd=2'): 1})
        self.assertEqual(dict(keys), {(b'a', b'b'): 1, (b'a', b'c', b'd'): 1})

    def test_repeated_blocks_are_labelled_by_id(self):
        leaves, _ = mo.structure(b'focus = { id = X cost = 1 }\nfocus = { cost = 1 id = Y }\n')
        self.assertEqual(leaves[(b'focus[X]', b'cost=1')], 1)
        self.assertEqual(leaves[(b'focus[Y]', b'cost=1')], 1)
        self.assertEqual(leaves[(b'focus[X]', b'id=X')], 1)

    def test_unique_block_is_not_labelled(self):
        # 兄弟に同じキーが無ければ，name があってもラベルを付けない
        leaves, _ = mo.structure(b'GER_someone = { name = "Some One" v = 1 }\nGER_other = { name = B v = 2 }\n')
        self.assertEqual(leaves[(b'GER_someone', b'v=1')], 1)
        self.assertEqual(leaves[(b'GER_other', b'v=2')], 1)

    def test_label_uses_direct_children_only(self):
        leaves, _ = mo.structure(b'o = { inner = { id = Z } v = 1 }\no = { inner = { id = W } v = 2 }\n')
        self.assertEqual(leaves[(b'o', b'v=1')], 1)          # 直下に id が無いのでラベルなし
        self.assertEqual(leaves[(b'o', b'inner', b'id=Z')], 1)

    def test_label_priority_and_placeholder_id(self):
        # id = -1 は識別子ではないので，次の候補 (ideology) を使う
        src = b'c = { id = -1 ideology = a_type v = 1 }\nc = { id = -1 ideology = b_type v = 1 }\n'
        leaves, _ = mo.structure(src)
        self.assertEqual(leaves[(b'c[a_type]', b'v=1')], 1)
        self.assertEqual(leaves[(b'c[b_type]', b'v=1')], 1)

    def test_quoted_name_becomes_label(self):
        leaves, _ = mo.structure(b'a = {\n  name = "a } b"\n  v = 1\n}\na = { name = "c" v = 2 }\n')
        self.assertEqual(leaves[(b'a["a } b"]', b'v=1')], 1)
        self.assertEqual(leaves[(b'a["c"]', b'v=2')], 1)

    def test_list_values_and_typed_blocks(self):
        leaves, _ = mo.structure(b'provinces = { 1 2 3 }\ncolor = rgb { 10 20 30 }\ncolor_ui = HSV { 1 2 3 }\n')
        self.assertEqual(leaves[(b'provinces', b'2')], 1)
        self.assertEqual(leaves[(b'color=rgb', b'20')], 1)
        self.assertEqual(leaves[(b'color_ui=HSV', b'3')], 1)

    def test_value_followed_by_anonymous_block_is_not_a_typed_block(self):
        leaves, _ = mo.structure(b'a = { k = v\n{ 1 2 } }\n')
        self.assertEqual(leaves[(b'a', b'k=v')], 1)
        self.assertEqual(leaves[(b'a', b'{}', b'2')], 1)

    def test_comments_strings_and_operators(self):
        leaves, _ = mo.structure(b'a = { # x = 9 }\n  desc = "a } b"\n  value > 3\n  n = -1\n}\n')
        self.assertEqual(leaves[(b'a', b'desc="a } b"')], 1)
        self.assertEqual(leaves[(b'a', b'value>3')], 1)
        self.assertEqual(leaves[(b'a', b'n=-1')], 1)
        self.assertNotIn((b'a', b'x=9'), leaves)

    def test_unbalanced_or_broken_input_does_not_crash(self):
        leaves, _ = mo.structure(b'}\na = { b = 1\n')
        self.assertEqual(leaves[(b'a', b'b=1')], 1)
        leaves, _ = mo.structure(b'a = \n}\n= b\nc =')
        self.assertEqual(leaves[(b'a=',)], 1)
        self.assertEqual(leaves[(b'c=',)], 1)

    def test_expected_count(self):
        self.assertEqual(mo.expected_count(1, 1, 2), 2)   # バニラだけ変えた
        self.assertEqual(mo.expected_count(1, 0, 1), 0)   # MOD だけ変えた
        self.assertEqual(mo.expected_count(0, 1, 1), 1)   # 双方が同じ変更 (1 回分だけ)
        self.assertEqual(mo.expected_count(1, 0, 2), 1)   # MOD が 1 つ消し，バニラが 1 つ足した
        self.assertEqual(mo.expected_count(2, 3, 4), 5)

    def test_keywords_are_case_insensitive_in_paths(self):
        a, _ = mo.structure(b'IF = { LIMIT = { NOT = { x = 1 } } y = 2 }\n')
        b, _ = mo.structure(b'if = { limit = { not = { x = 1 } } y = 2 }\n')
        self.assertEqual(a, b)
        self.assertEqual(a[(b'if', b'limit', b'not', b'x=1')], 1)
        c, _ = mo.structure(b'GER = { x = 1 }\nger = { x = 1 }\n')   # キーワード以外は区別する
        self.assertEqual(c[(b'GER', b'x=1')], 1)
        self.assertEqual(c[(b'ger', b'x=1')], 1)

    def test_type_is_the_last_resort_label(self):
        src = b'1 = { type = navy v = 1 }\n1 = { type = army v = 1 }\n'
        leaves, _ = mo.structure(src)
        self.assertEqual(leaves[(b'1[navy]', b'v=1')], 1)
        self.assertEqual(leaves[(b'1[army]', b'v=1')], 1)
        leaves, _ = mo.structure(b'e = { id = A type = t v = 1 }\ne = { id = B type = t v = 1 }\n')
        self.assertEqual(leaves[(b'e[A]', b'v=1')], 1)

    def test_strip_labels(self):
        self.assertEqual(mo.strip_labels((b'focus[X]', b'ai[a]', b'v=1')), (b'focus', b'ai', b'v=1'))
        self.assertEqual(mo.strip_labels((b'a', b'v=[x]y')), (b'a', b'v=[x]y'))


class SemanticCheck(unittest.TestCase):
    BASE = b'1 = { m = { x = 0.01 } }\n2 = { m = { x = 0.03 } }\n'
    OURS = b'1 = { m = { x = 0.01 } }\n2 = { m = { x = 0.02 } }\n3 = { m = { x = 0.03 } }\n'
    THEIRS = b'1 = { m = { x = 0.01 } }\n2 = { m = { x = 0.03 } b = { y = 5 } }\n'

    def test_correct_merge_has_no_problems(self):
        merged = b'1 = { m = { x = 0.01 } }\n2 = { m = { x = 0.02 } b = { y = 5 } }\n3 = { m = { x = 0.03 } }\n'
        self.assertEqual(mo.semantic_check(self.BASE, self.OURS, self.THEIRS, merged), [])

    def test_block_merged_into_wrong_place_is_reported(self):
        # バニラが 2 に足したブロックが，MOD の 3 に入ってしまった場合
        merged = b'1 = { m = { x = 0.01 } }\n2 = { m = { x = 0.02 } }\n3 = { m = { x = 0.03 } b = { y = 5 } }\n'
        problems = mo.semantic_check(self.BASE, self.OURS, self.THEIRS, merged)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any(p.startswith('不足: 2/b/y=5') for p in problems))
        self.assertTrue(any(p.startswith('余分: 3/b/y=5') for p in problems))

    def test_addition_landing_in_another_repeated_block_is_reported(self):
        base = b'focus = { id = A cost = 1 }\nfocus = { id = B cost = 1 }\n'
        ours = b'focus = { id = A cost = 1 }\nfocus = { id = M cost = 1 }\nfocus = { id = B cost = 1 }\n'
        theirs = b'focus = { id = A cost = 1 }\nfocus = { id = B cost = 1 x = 9 }\n'
        wrong = b'focus = { id = A cost = 1 }\nfocus = { id = M cost = 1 x = 9 }\nfocus = { id = B cost = 1 }\n'
        right = b'focus = { id = A cost = 1 }\nfocus = { id = M cost = 1 }\nfocus = { id = B cost = 1 x = 9 }\n'
        self.assertEqual(mo.semantic_check(base, ours, theirs, right), [])
        problems = mo.semantic_check(base, ours, theirs, wrong)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any(p.startswith('不足: focus[B]/x=9') for p in problems))
        self.assertTrue(any(p.startswith('余分: focus[M]/x=9') for p in problems))
        self.assertTrue(all('ラベルを外すと同数' in p for p in problems))

    def test_rename_of_unique_block_name_is_not_reported(self):
        # バニラが name を変え，MOD が中身を変えた．ブロックが 1 つだけならラベルが無いので食い違わない
        base = b'ch = { A = { name = "Old" skill = 1 } }\n'
        ours = b'ch = { A = { name = "Old" skill = 5 } }\n'
        theirs = b'ch = { A = { name = NEW_KEY skill = 1 } }\n'
        merged = b'ch = { A = { name = NEW_KEY skill = 5 } }\n'
        self.assertEqual(mo.semantic_check(base, ours, theirs, merged), [])

    def test_vanilla_changing_keyword_case_is_not_reported(self):
        # MOD が行を消し，バニラが同じブロックの if を IF に書き換えた
        base = b'a = { if = { limit = { d = 1 } add = { X } } }\n'
        ours = b'a = { if = { limit = { d = 1 } } }\n'
        theirs = b'a = { IF = { limit = { d = 1 } add = { X } } z = 1 }\n'
        merged = b'a = { IF = { limit = { d = 1 } } z = 1 }\n'
        self.assertEqual(mo.semantic_check(base, ours, theirs, merged), [])

    def test_addition_landing_in_block_of_another_type_is_reported(self):
        base = b's = { 1 = { type = navy m = 1 } 1 = { type = army m = 1 } }\n'
        ours = base
        theirs = b's = { 1 = { type = navy m = 1 b = { q = 2 } } 1 = { type = army m = 1 } }\n'
        wrong = b's = { 1 = { type = navy m = 1 } 1 = { type = army m = 1 b = { q = 2 } } }\n'
        self.assertEqual(mo.semantic_check(base, ours, theirs, theirs), [])
        problems = mo.semantic_check(base, ours, theirs, wrong)
        self.assertTrue(any(p.startswith('不足: s/1[navy]/b/q=2') for p in problems))
        self.assertTrue(any(p.startswith('余分: s/1[army]/b/q=2') for p in problems))

    def test_same_key_twice_is_reported(self):
        base = b'f = { id = A cost = 10 }\n'
        ours = b'f = { id = A cost = 5 }\n'
        theirs = b'f = { id = A cost = 7 }\n'
        merged = b'f = { id = A cost = 5 cost = 7 }\n'
        problems = mo.semantic_check(base, ours, theirs, merged)
        self.assertEqual(problems, ['同じキーが二重: f/cost (2 回)'])

    def test_same_addition_on_both_sides_is_fine_when_merged_once(self):
        base = b'a = { x = 1 }\n'
        both = b'a = { x = 1 y = 2 }\n'
        self.assertEqual(mo.semantic_check(base, both, both, both), [])

    def test_same_addition_on_both_sides_merged_twice_is_reported(self):
        base = b'a = { x = 1 }\n'
        both = b'a = { x = 1 y = 2 }\n'
        merged = b'a = { y = 2 x = 1 y = 2 }\n'
        problems = mo.semantic_check(base, both, both, merged)
        self.assertTrue(any(p.startswith('余分: a/y=2') for p in problems))
        self.assertTrue(any(p.startswith('同じキーが二重: a/y') for p in problems))

    def test_independent_removal_and_addition_of_same_leaf(self):
        # MOD が 1 つ消し，バニラが別の場所に 1 つ足した: 差し引き 1 つ残るのが正しい
        base = b'a = { OR = { g = f } }\n'
        ours = b'a = { OR = { } }\n'
        theirs = b'a = { OR = { g = f } z = 1 OR = { g = f } }\n'
        merged = b'a = { OR = { } z = 1 OR = { g = f } }\n'
        self.assertEqual(mo.semantic_check(base, ours, theirs, merged), [])

    def test_lost_vanilla_addition_is_reported(self):
        base = b'a = { x = 1 }\n'
        ours = b'a = { x = 1 z = 3 }\n'
        theirs = b'a = { x = 1 y = 2 }\n'
        merged = b'a = { x = 1 z = 3 }\n'   # バニラの y = 2 が落ちている
        problems = mo.semantic_check(base, ours, theirs, merged)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith('不足: a/y=2'))


class LineRestore(unittest.TestCase):
    def test_split_keep(self):
        self.assertEqual(mo.split_keep(b'a\r\nb\n\nc\rd'), [b'a\r\n', b'b\n', b'\n', b'c\r', b'd'])
        self.assertEqual(mo.split_keep(b''), [])
        self.assertEqual(mo.split_keep(b'x\n'), [b'x\n'])

    def test_parse_hunks(self):
        out = b'diff --git a/x b/y\n@@ -3 +3 @@\n-a\n+b\n@@ -5,0 +6,2 @@ ctx\n+c\n+d\n@@ -9,2 +11,0 @@\n-e\n-f\n'
        self.assertEqual(mo.parse_hunks(out), [(3, 1, 3, 1), (5, 0, 6, 2), (9, 2, 11, 0)])
        self.assertEqual(mo.parse_hunks(b''), [])

    def test_rebuild_replace_insert_delete(self):
        orig = [b'a \r\n', b'b\n', b'c\r\n', b'd\r\n', b'e\r\n']
        merged = [b'a', b'B', b'c', b'x', b'y', b'd']          # b を B に，c の後ろに x y，e を削除
        hunks = [(2, 1, 2, 1), (3, 0, 4, 2), (5, 1, 6, 0)]
        self.assertEqual(mo.rebuild(orig, merged, hunks, b'\r\n', True),
                         b'a \r\n' + b'B\r\n' + b'c\r\n' + b'x\r\ny\r\n' + b'd\r\n')

    def test_rebuild_insert_at_top_and_no_final_newline(self):
        orig = [b'a\n', b'b']
        merged = [b'top', b'a', b'b']
        self.assertEqual(mo.rebuild(orig, merged, [(0, 0, 1, 1)], b'\n', False), b'top\na\nb')
        self.assertEqual(mo.rebuild(orig, merged, [(0, 0, 1, 1)], b'\n', True), b'top\na\nb\n')

    def test_rebuild_appends_after_line_without_newline(self):
        orig = [b'a\r\n', b'b']
        merged = [b'a', b'b', b'c']
        self.assertEqual(mo.rebuild(orig, merged, [(2, 0, 3, 1)], b'\r\n', True), b'a\r\nb\r\nc\r\n')


class MergeModes(unittest.TestCase):
    def setUp(self):
        self.m = mo.Merger()

    def tearDown(self):
        self.m.close()

    def test_eol_mode_keeps_crlf_and_both_changes(self):
        mode, out, tried = self.m.merge(crlf(OURS), crlf(BASE), crlf(THEIRS))
        self.assertEqual(mode, 'eol')
        self.assertEqual(out, crlf(BOTH))

    def test_bom_follows_ours(self):
        mode, out, _ = self.m.merge(BOM + crlf(OURS), crlf(BASE), crlf(THEIRS))
        self.assertEqual(out, BOM + crlf(BOTH))
        mode, out, _ = self.m.merge(crlf(OURS), BOM + crlf(BASE), BOM + crlf(THEIRS))
        self.assertEqual(out, crlf(BOTH))

    def test_eol_follows_ours_when_ours_is_lf_and_vanilla_is_crlf(self):
        mode, out, tried = self.m.merge(lf(OURS), crlf(BASE), crlf(THEIRS))
        self.assertEqual(mode, 'eol')
        self.assertEqual(out, lf(BOTH))  # 改行コードは MOD 側 (LF)

    def test_untouched_lines_keep_their_own_eol(self):
        # MOD の 2 行目だけ LF．変わらない行は元の改行コードのまま，バニラが変えた行は多い方 (CRLF)
        ours = b'a = 1\r\nb = 20\nc = 3\r\nd = 4\r\ne = 5\r\nf = 6\r\ng = 7\r\n'
        mode, out, _ = self.m.merge(ours, crlf(BASE), lf(THEIRS))
        self.assertEqual(mode, 'eol')
        self.assertEqual(out, b'a = 1\r\nb = 20\nc = 3\r\nd = 4\r\ne = 5\r\nf = 60\r\ng = 7\r\n')

    def test_ws_mode_when_only_trailing_space_differs(self):
        ours = crlf(BASE.replace('f = 6', 'f = 6  '))   # MOD は行末に空白を足しただけ
        mode, out, tried = self.m.merge(ours, crlf(BASE), crlf(THEIRS))
        # eol では「双方が 6 行目を変えた」ことになり衝突する
        self.assertNotEqual(tried['eol'], 0)
        self.assertEqual(mode, 'ws')
        self.assertEqual(out, crlf(THEIRS))

    def test_ws_mode_keeps_trailing_space_and_blank_lines_of_untouched_lines(self):
        ours = crlf(BASE.replace('a = 1', 'a = 1\t').replace('f = 6', 'f = 6  ')) + b'\r\n\r\n'
        mode, out, _ = self.m.merge(ours, crlf(BASE), crlf(THEIRS))
        self.assertEqual(mode, 'ws')
        self.assertEqual(out, crlf(THEIRS.replace('a = 1', 'a = 1\t')) + b'\r\n\r\n')

    def test_vanilla_appends_after_last_line_without_newline(self):
        ours = crlf(OURS)[:-2]                           # MOD は末尾の改行なし
        theirs = crlf(BASE + 'h = 8\n')
        mode, out, _ = self.m.merge(ours, crlf(BASE), theirs)
        self.assertIsNotNone(mode)
        self.assertEqual(out, crlf(OURS + 'h = 8\n'))

    def test_real_conflict_returns_none(self):
        ours = crlf(BASE.replace('f = 6', 'f = 600'))
        mode, out, tried = self.m.merge(ours, crlf(BASE), crlf(THEIRS))
        self.assertIsNone(mode)
        self.assertIsNone(out)
        self.assertTrue(all(v != 0 for v in tried.values()))

    def test_unmodified_ours_becomes_theirs(self):
        mode, out, _ = self.m.merge(crlf(BASE), crlf(BASE), crlf(THEIRS))
        self.assertEqual(mode, 'eol')
        self.assertEqual(out, crlf(THEIRS))

    def test_vanilla_unchanged_keeps_ours_byte_for_byte(self):
        ours = b'a = 1 \nb = 20\r\nc = 3\rd = 4\r\ne = 5\r\nf = 6\r\ng = 7'
        mode, out, _ = self.m.merge(ours, crlf(BASE), crlf(BASE))
        self.assertEqual(out, ours)


if __name__ == '__main__':
    unittest.main(verbosity=1)
