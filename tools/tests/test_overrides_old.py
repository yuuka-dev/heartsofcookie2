# -*- coding: utf-8 -*-
"""overrides_old.py の検査．実行: python -I tools/tests/test_overrides_old.py"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import merge_overrides as mo  # noqa: E402
import overrides_old as oo  # noqa: E402


def doc(**kv):
    """キーごとに 1 行．間に変わらない行を挟んで，変更が別々の箇所になるようにする．"""
    lines = []
    for k, v in kv.items():
        lines.append(f'{k} = {v}')
        lines += [f'# {k} の後ろの行 {i}' for i in range(5)]
    return ('\n'.join(lines) + '\n').encode()


# 古い版 → 基準でバニラは b を 1 → 2 にし，基準 → 現行で b を 3 に，c を 5 にした．
OLD = doc(a=1, b=1, c=1, d=1)
BASE = doc(a=1, b=2, c=1, d=1)
THEIRS = doc(a=1, b=3, c=5, d=1)
OLDS = [('1.0', OLD)]

# 古い版 → 基準でバニラは mv のまとまりを b の前へ移した．MOD は古い版の場所の mv の隣に，自分の行を足した．
# 移した後の場所 (行が無い) は古い版の写しに見え，移す前の場所は MOD の変更に見える．
MV_OLD = doc(a=1, b=1, bb=1, mv=7, c=1, d=1)
MV_BASE = doc(a=1, mv=7, b=1, bb=1, c=1, d=1)
MV_THEIRS = doc(a=1, mv=7, b=1, bb=1, c=1, d=5)
MV_OURS = MV_OLD.replace(b'mv = 7\n', b'mv = 7\nmine = 9\n')


def pad(name):
    return [f'# {name} の後ろの行 {i}' for i in range(5)]


def text(*lines):
    return ('\n'.join(lines) + '\n').encode()


# 古い版 → 基準でバニラは blk の囲みを外した．MOD は古い版の囲みの中の，閉じ括弧のすぐ前に自分の行を足した．
# 開き括弧は古い版の写しに見え，閉じ括弧は MOD の変更と同じ箇所に入る．
BR_OLD = text('a = 1', *pad('a'), 'blk = {', *pad('blk'), 'k = 1', *pad('k'), '}', *pad('close'), 'z = 1')
BR_BASE = text('a = 1', *pad('a'), *pad('blk'), 'k = 1', *pad('k'), *pad('close'), 'z = 1')
BR_THEIRS = BR_BASE.replace(b'z = 1', b'z = 2')
BR_OURS = BR_OLD.replace(b'}\n', b'mine = 9\n}\n')


class Lines(unittest.TestCase):
    def test_distance_ignores_bom_eol_and_indent(self):
        a = b'x = 1\n\ty = 2\n'
        b = b'\xef\xbb\xbfx = 1\r\ny = 2   \r\n\r\n'
        self.assertEqual(oo.distance(oo.body_lines(a), oo.body_lines(b)), 0)

    def test_distance_counts_both_sides(self):
        self.assertEqual(oo.distance(oo.body_lines(OLD), oo.body_lines(BASE)), 2)      # 1 行が別の 1 行になった
        self.assertEqual(oo.distance(oo.body_lines(OLD), oo.body_lines(THEIRS)), 4)
        self.assertEqual(oo.distance([b'x', b'x'], [b'x']), 1)                         # 同じ行の数も見る

    def test_nearest_prefers_the_first_on_a_tie(self):
        ours = doc(a=1, b=1, c=1, d=9)
        self.assertEqual(oo.nearest(ours, [('base', BASE), ('1.0', OLD)]), ('1.0', 2, {'base': 4, '1.0': 2}))
        self.assertEqual(oo.nearest(ours, [('base', OLD), ('1.0', OLD)])[0], 'base')


class Hunks(unittest.TestCase):
    def setUp(self):
        self.m = mo.Merger()
        self.addCleanup(self.m.close)

    def test_revert_all_gives_the_base_and_none_gives_the_mod(self):
        ours = doc(a=1, b=1, d=9) + b'tail = 1\n'
        base = b'head = 1\n' + doc(a=1, n=1, b=2, d=1)
        hunks = self.m.diff_hunks(base, ours)
        self.assertGreaterEqual(len(hunks), 4)                           # 先頭の削除，途中の削除，置き換え，末尾の追加
        o, b = oo.lines_of(ours), oo.lines_of(base)
        self.assertEqual(oo.revert(o, b, hunks, [True] * len(hunks)), b)
        self.assertEqual(oo.revert(o, b, hunks, [False] * len(hunks)), o)

    def test_revert_one_hunk(self):
        ours, base = doc(a=1, b=1, d=9), doc(a=1, b=2, d=1)
        hunks = self.m.diff_hunks(base, ours)
        self.assertEqual(len(hunks), 2)
        self.assertEqual(oo.revert(oo.lines_of(ours), oo.lines_of(base), hunks, [True, False]), oo.lines_of(doc(a=1, b=2, d=9)))

    def test_slide_span(self):
        lines = [b'a', b'', b'x', b'', b'b']
        # 3〜4 行目 (x と空行) を消すのは，2〜3 行目 (空行と x) を消すのと同じ差分．上へ 1 行ずらせる
        self.assertEqual(oo.slide_span(lines, [(3, 2, 2, 0)], 0), (1, 0))
        self.assertEqual(oo.slide_span(lines, [(2, 2, 1, 0)], 0), (0, 1))
        # 隣の箇所は越えない
        self.assertEqual(oo.slide_span(lines, [(2, 1, 2, 1), (3, 2, 2, 0)], 1), (0, 0))
        self.assertEqual(oo.slide_span(lines, [(2, 2, 1, 0), (4, 1, 2, 1)], 0), (0, 0))
        self.assertEqual(oo.slide_span(lines, [(2, 2, 1, 0), (4, 0, 2, 1)], 0), (0, 1))     # 4 行目の後ろへの追加なら，4 行目までは動ける
        # ずらせない
        self.assertEqual(oo.slide_span([b'a', b'x', b'y', b'b'], [(2, 2, 1, 0)], 0), (0, 0))
        # 同じ行が続くところは，端まで動ける
        self.assertEqual(oo.slide_span([b'', b'', b'', b''], [(2, 1, 1, 0)], 0), (1, 2))

    def test_old_line_maps_an_unchanged_line_back(self):
        # 左の 2 行目を 2 行に置き換え，5 行目を消し，7 行目の後ろに 1 行足した差分
        shifts = oo.shifts_of([(2, 1, 2, 2), (5, 1, 5, 0), (7, 0, 8, 1)])
        self.assertEqual([oo.old_line(shifts, i) for i in (1, 4, 5, 6, 7, 9)], [1, 3, 4, 6, 7, 8])
        # 先頭の 2 行を消した差分 (継ぎ目は先頭の前)
        self.assertEqual(oo.old_line(oo.shifts_of([(1, 2, 0, 0)]), 1), 3)
        self.assertEqual(oo.old_line([], 4), 4)

    def test_all_marked_skips_blank_and_brace_lines_and_may_slide(self):
        lines = [b'a = 1', b'\t}', b'x = 1', b'', b'b = 1']
        self.assertTrue(oo.all_marked(lines, 2, 3, {3}))                 # 括弧だけの行と空行は見ない
        self.assertFalse(oo.all_marked(lines, 2, 4, {3}))                # 5 行目に印が無い
        self.assertTrue(oo.all_marked(lines, 3, 0, set()))               # 行が無ければ成り立つ
        self.assertFalse(oo.all_marked(lines, 1, 3, {2, 3}))
        self.assertTrue(oo.all_marked(lines, 1, 3, {2, 3}, (0, 1)))      # 1 行後ろへずらせば成り立つ
        self.assertTrue(oo.all_marked(lines, 4, 2, {3}, (1, 0)))         # 1 行前へずらせば成り立つ
        self.assertFalse(oo.all_marked(lines, 4, 2, {3}, (0, 1)))        # ファイルの外へはずらさない

    def test_vanilla_marks(self):
        gone, came = oo.vanilla_marks(self.m, doc(a=1, b=1, c=1), doc(a=1, n=1, b=2))
        self.assertEqual((gone, came), ({7} | set(range(13, 19)), set(range(7, 14))))

    def test_stale_flags_name_the_newest_version_with_the_same_text(self):
        ours = doc(a=1, b=1, c=1, d=9)
        hunks = self.m.diff_hunks(BASE, ours)
        olds = [('1.1', OLD), ('1.0', OLD), ('0.9', doc(a=1, b=0, c=1, d=1))]
        self.assertEqual(oo.stale_flags(self.m, ours, hunks, olds, BASE), ['1.1', None])


class Survey(unittest.TestCase):
    def setUp(self):
        self.m = mo.Merger()
        self.addCleanup(self.m.close)

    def run_survey(self, ours, olds=OLDS, base=BASE, theirs=THEIRS):
        return oo.survey(self.m, ours, base, theirs, olds, '.txt', 'base')

    def test_fixture_conflicts_with_the_base(self):
        ours = doc(a=1, b=1, c=1, d=9)
        self.assertEqual(self.m.merge(ours, BASE, THEIRS)[0], None)

    def test_unmodified_copy_of_an_old_version(self):
        r = self.run_survey(OLD.replace(b'\n', b'\r\n'))
        self.assertEqual((r.kind, r.nearest, r.eq, r.dist_near, r.conf_base, r.conf_after), ('stale', '1.0', 'norm', 0, 1, 0))
        self.assertEqual(r.merged, THEIRS)                               # 取り込むと現行バニラそのものになる

    def test_comment_only_changes_count_as_unmodified(self):
        ours = OLD.replace('# a の後ろの行 0'.encode(), '# MOD のコメント'.encode())
        self.assertNotEqual(ours, OLD)
        r = self.run_survey(ours)
        self.assertEqual((r.kind, r.eq), ('stale', 'token'))

    def test_part_copied_from_an_old_version_is_not_a_mod_change(self):
        r = self.run_survey(doc(a=1, b=1, c=1, d=9))                     # b は古い版のまま，d は MOD が直した
        self.assertEqual((r.kind, r.nearest, r.eq, r.dist_base, r.dist_near), ('clean', '1.0', 'diff', 4, 2))
        self.assertEqual((r.hunks, r.stale_hunks, r.conf_base, r.conf_near, r.conf_after), (2, 1, 1, 0, 0))
        self.assertEqual(r.merged, doc(a=1, b=3, c=5, d=9))              # MOD の d と，バニラの b・c
        self.assertEqual((r.problems, r.broken, dict(r.stale_by)), ([], [], {'1.0': 1}))

    def test_real_conflict_remains(self):
        r = self.run_survey(doc(a=1, b=1, c=7, d=9))                     # c は MOD もバニラも変えた
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('fewer', 3, 1, 2, 1))
        self.assertIsNone(r.merged)

    def test_only_real_conflicts(self):
        base = doc(a=2, b=1, c=1, d=1)                                   # 古い版 → 基準で変わったのは a だけ
        theirs = doc(a=2, b=1, c=5, d=1)
        r = self.run_survey(doc(a=1, b=1, c=7, d=1), base=base, theirs=theirs)
        self.assertEqual((r.kind, r.nearest, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', '1.0', 2, 1, 1, 1))

    def test_mix_of_two_versions_has_no_mod_change(self):
        older = doc(a=0, b=0, c=1, d=1)
        r = self.run_survey(doc(a=0, b=1, c=1, d=1), olds=[('1.0', OLD), ('0.9', older)])
        self.assertEqual((r.kind, r.eq, r.hunks, r.stale_hunks, r.conf_after), ('vanilla', 'diff', 2, 2, 0))
        self.assertEqual(r.merged, THEIRS)
        self.assertEqual((dict(r.stale_by), r.broken), ({'1.0': 1, '0.9': 1}, []))

    def test_nothing_is_stale_when_the_mod_edited_the_base(self):
        r = self.run_survey(doc(a=1, b=2, c=7, d=1))
        self.assertEqual((r.kind, r.nearest, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', 'base', 1, 0, 1, 1))

    def test_no_old_version(self):
        r = self.run_survey(doc(a=1, b=1, c=1, d=9), olds=[])
        self.assertEqual((r.kind, r.nearest, r.stale_hunks), ('none', 'base', 0))

    def test_stale_file_names_the_newest_identical_version(self):
        older = doc(a=0, b=0, c=1, d=1)
        r = self.run_survey(older, olds=[('1.0', OLD), ('0.9', older)])
        self.assertEqual((r.kind, r.nearest), ('stale', '0.9'))

    def test_line_the_mod_deleted_is_a_mod_change(self):
        ours = OLD.replace(b'c = 1\n', b'')                              # 古い版にもある行を MOD が消した
        self.assertNotEqual(ours, OLD)
        r = self.run_survey(ours)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('fewer', 2, 1, 2, 1))

    def test_deletion_next_to_a_line_vanilla_changed_is_a_mod_change(self):
        # 古い版 → 基準でバニラは k を変えた．MOD は基準の k を持ち，その隣の n を消した．
        # 古い版から MOD への差分では，k の置き換えに n の削除が吸収されて，削除だけの箇所としては出てこない．
        old = b'a = 1\n# c1\n# c2\nk = 1\nn = 1\n# c3\n# c4\nz = 1\n'
        base = old.replace(b'k = 1', b'k = 2')
        theirs = base.replace(b'n = 1', b'n = 2')
        ours = base.replace(b'n = 1\n', b'')
        self.assertEqual(self.m.diff_hunks(old, ours), [(4, 2, 4, 1)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', 1, 0, 1, 1))

    def test_deletion_seen_one_blank_line_off_is_a_mod_change(self):
        # 古い版にある r の 2 行を MOD が消した．古い版との差分では，削除は空行の後ろに出る．
        # 基準 (バニラが空行を詰めて n と r = 3 を足した) との差分では，同じ場所の削除が空行の前に出る．
        old = text('head = 1', '}', '', 'r = 1', 'r = 2', '', 'tail = 1', *pad('t'), 'z = 1')
        base = text('head = 1', '}', 'n = 1', 'r = 1', 'r = 2', 'r = 3', '', 'tail = 1', *pad('t'), 'z = 1')
        ours = text('head = 1', '}', '', 'tail = 1', *pad('t'), 'z = 1')
        theirs = base.replace(b'n = 1', b'n = 2')
        self.assertEqual(self.m.diff_hunks(base, ours), [(3, 4, 2, 0)])
        self.assertEqual(self.m.diff_hunks(old, ours), [(4, 3, 3, 0)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', 1, 0, 1, 1))

    def test_deletion_whose_own_place_can_move_is_a_mod_change(self):
        # 古い版にある r を MOD が消した．基準との差分のほうが，空行をはさんで 1 行後ろに出る．
        old = text('head = 1', '}', 'r = 1', '', 'tail = 1', *pad('t'), 'z = 1')
        base = text('head = 1', '}', '', 'n = 1', '', 'tail = 1', *pad('t'), 'z = 1')
        ours = text('head = 1', '}', '', 'tail = 1', *pad('t'), 'z = 1')
        theirs = base.replace(b'n = 1', b'n = 2')
        self.assertEqual(self.m.diff_hunks(base, ours), [(4, 2, 3, 0)])
        self.assertEqual(self.m.diff_hunks(old, ours), [(3, 1, 2, 0)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', 1, 0, 1, 1))

    def test_deletion_elsewhere_does_not_hide_a_stale_part(self):
        # MOD は古い版の q を消した．その 1 行先の継ぎ目に，バニラが後から n を足した．場所が違うので，n が無いのは写し
        old = text('head = 1', 'q = 1', 'k = 1', 'tail = 1', *pad('t'), 'z = 1')
        base = text('head = 1', 'q = 1', 'k = 1', 'n = 1', 'tail = 1', *pad('t'), 'z = 1')
        ours = text('head = 1', 'k = 1', 'tail = 1', *pad('t'), 'z = 1')
        theirs = base.replace(b'n = 1', b'n = 2')
        self.assertEqual(self.m.diff_hunks(base, ours), [(2, 1, 1, 0), (4, 1, 2, 0)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('clean', 2, 1, 1, 0))
        self.assertEqual(r.merged, ours.replace(b'k = 1\n', b'k = 1\nn = 2\n'))

    def test_block_of_the_old_version_deleted_by_the_mod_is_a_mod_change(self):
        # 古い版にある b1〜b3 を MOD が消し，すぐ後ろの q を自分の行に置き換えた．バニラは後から，p の後ろの空行を n に替えた．
        # 古い版との差分では，b の削除は q の置き換えに吸収されて，2 行後ろの箇所に出る．
        # 基準との差分では，n と b がまとめて消えた箇所になる．n は古い版に無いが，b は古い版にあるので，写しではない
        old = text('head = 1', 'p = 1', '', 'b1 = 1', 'b2 = 1', 'b3 = 1', '', 'q1 = 1', 'q2 = 1', 'tail = 1', *pad('t'), 'z = 1')
        base = old.replace(b'p = 1\n\n', b'p = 1\nn = 1\n')
        ours = text('head = 1', 'p = 1', '', 'm1 = 1', 'm2 = 1', 'tail = 1', *pad('t'), 'z = 1')
        theirs = base.replace(b'b2 = 1', b'b2 = 2')
        self.assertEqual(self.m.diff_hunks(base, ours), [(3, 4, 2, 0), (8, 2, 4, 2)])
        self.assertEqual(self.m.diff_hunks(old, ours), [(4, 6, 4, 2)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('same', 2, 0, 1, 1))

    def test_lines_vanilla_kept_are_not_a_copy_even_where_the_old_version_has_them(self):
        # バニラは c と z のまとまりを y の前へ移し，z を q に書き換えた (y は変えていない)．
        # MOD は q を持つが，並びは古い版のまま．基準との差分では「y を前に足し，後ろの y を消した」と出る．
        # 前の y は古い版にもそのまま在るが，バニラが消した行ではないので，写しではない (基準に戻すと y が無くなる)
        old = text('head = 1', 'y1 = 1', 'y2 = 1', 'y3 = 1', 'c1 = 1', 'c2 = 1', 'z1 = 1', 'z2 = 1', 'z3 = 1',
                   'tail = 1', *pad('t'), 'end = 1')
        base = text('head = 1', 'c1 = 1', 'c2 = 1', 'q1 = 1', 'q2 = 1', 'q3 = 1', 'y1 = 1', 'y2 = 1', 'y3 = 1',
                    'tail = 1', *pad('t'), 'end = 1')
        ours = text('head = 1', 'y1 = 1', 'y2 = 1', 'y3 = 1', 'c1 = 1', 'c2 = 1', 'q1 = 1', 'q2 = 1', 'q3 = 1',
                    'tail = 1', *pad('t'), 'end = 1')
        theirs = base.replace(b'end = 1', b'end = 2')
        self.assertEqual(self.m.diff_hunks(base, ours), [(1, 0, 2, 3), (7, 3, 9, 0)])
        self.assertEqual(self.m.diff_hunks(old, base), [(1, 0, 2, 5), (5, 5, 9, 0)])
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('clean', 2, 0, 0, 0))
        self.assertEqual(r.broken, [])
        self.assertEqual(r.merged, ours.replace(b'end = 1', b'end = 2'))

    def test_line_vanilla_added_later_is_not_a_mod_deletion(self):
        old = doc(a=1, b=1, d=1)
        base, theirs = doc(a=1, n=1, b=1, d=1), doc(a=1, n=2, b=1, d=1)  # バニラが後から n を足し，さらに変えた
        r = self.run_survey(doc(a=1, b=1, d=9), olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('clean', 2, 1, 1, 0))
        self.assertEqual(r.merged, doc(a=1, n=2, b=1, d=9))

    def test_mod_change_next_to_a_stale_part_is_left_as_a_conflict(self):
        old = doc(a=1, b=1, d=1)
        base, theirs = doc(a=1, n=1, b=1, d=1), doc(a=1, n=2, b=1, d=1)
        r = self.run_survey(doc(a=1, b=9, d=1), olds=[('1.0', old)], base=base, theirs=theirs)   # n の直後の b を MOD が直した
        self.assertEqual((r.kind, r.stale_hunks, r.conf_base, r.conf_after), ('same', 0, 1, 1))

    def test_clean_merge_with_a_structural_problem_is_reported(self):
        # 行単位では衝突しないが，MOD とバニラが同じブロックを別々の場所に足していて，二重になる
        old = b'a = 1\n' + b''.join(b'# f%d\n' % i for i in range(8)) + b'z = 1\n'
        base = old.replace(b'z = 1', b'z = 2')
        ours = old.replace(b'a = 1\n', b'a = 1\nnew = { x = 1 }\n')
        theirs = base.replace(b'z = 2\n', b'z = 2\nnew = { x = 1 }\n')
        r = self.run_survey(ours, olds=[('1.0', old)], base=base, theirs=theirs)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks), ('clean', 2, 1))
        self.assertTrue(r.problems)
        self.assertEqual(r.broken, [])                                   # 写しを戻した結果そのものは崩れていない

    def test_block_vanilla_moved_is_doubled_and_reported(self):
        self.assertEqual(self.m.diff_hunks(MV_BASE, MV_OURS), [(7, 6, 6, 0), (24, 0, 19, 7)])
        r = self.run_survey(MV_OURS, olds=[('1.0', MV_OLD)], base=MV_BASE, theirs=MV_THEIRS)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks, r.conf_base, r.conf_after), ('clean', 2, 1, 0, 0))
        self.assertEqual(r.merged.count(b'mv = 7\n'), 2)                 # 取り込むと，同じ行が 2 か所に入る
        self.assertEqual(r.broken, ['余分: mv=7 (基準 1 / MOD 1 / 戻した後 2)'])

    def test_reverting_half_of_a_pair_of_braces_is_reported(self):
        self.assertEqual(self.m.diff_hunks(BR_BASE, BR_OURS), [(6, 0, 7, 1), (17, 0, 19, 2)])
        r = self.run_survey(BR_OURS, olds=[('1.0', BR_OLD)], base=BR_BASE, theirs=BR_THEIRS)
        self.assertEqual((r.kind, r.hunks, r.stale_hunks), ('clean', 2, 1))
        self.assertIn('括弧の数が変わる (基準 0 / MOD 0 / 戻した後 -1)', r.broken)

    def test_revert_problems_are_only_for_scripts(self):
        self.assertEqual(oo.revert_problems(b'a = 1\n', b'a = 1\n', b'a = 1\n}\n', '.txt'),
                         ['括弧の数が変わる (基準 0 / MOD 0 / 戻した後 -1)'])
        self.assertEqual(oo.revert_problems(b'a = 1\n', b'a = 1\n', b'a = 1\n}\n', '.csv'), [])

    def test_revert_problems_accept_either_side(self):
        # 箇所ごとに基準か MOD のどちらかなら，括弧の差し引きも値の数も，その間に収まる
        base, ours = b'a = 1\nb = 1\nb = 1\n', b'a = 2\nb = 1\nx = {\n'
        self.assertEqual(oo.revert_problems(base, ours, b'a = 1\nb = 1\nx = {\n', '.txt'), [])
        self.assertEqual(oo.revert_problems(base, ours, b'a = 2\nb = 1\nb = 1\n', '.txt'), [])
        self.assertEqual(oo.revert_problems(base, ours, b'a = 1\na = 2\n', '.txt'),
                         ['不足: b=1 (基準 2 / MOD 1 / 戻した後 0)'])


def _write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(body)


class Main(unittest.TestCase):
    HEAD = 'rel\tkind\tbase_src\ttheirs_src\tbucket\n'
    FILES = {'common/x/clean.txt': doc(a=1, b=1, c=1, d=9), 'common/x/stale.txt': OLD,
             'common/y/real.txt': doc(a=1, b=2, c=7, d=1), 'history/states/1-S.txt': OLD}

    def tree(self, tmp):
        roots = {n: os.path.join(tmp, n) for n in ('mod', '1.3.0', '2.0.0', '1.0.0')}
        for rel, body in self.FILES.items():
            p = rel.replace('/', os.sep)
            _write(os.path.join(roots['mod'], p), body)
            _write(os.path.join(roots['1.3.0'], p), BASE)
            _write(os.path.join(roots['2.0.0'], p), THEIRS)
            if rel != 'common/y/real.txt':                              # この 1 本は古い版に無い
                _write(os.path.join(roots['1.0.0'], p), OLD)
        tsv = os.path.join(tmp, 'c.tsv')
        with open(tsv, 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.HEAD + ''.join(f'{rel}\ttext\troot\troot\t2c both\n' for rel in self.FILES)
                    + 'common/x/other.txt\ttext\troot\troot\t2a only\n')
        return roots, tsv

    def run_main(self, *args):
        argv, out = sys.argv, io.StringIO()
        sys.argv = ['overrides_old.py'] + list(args)
        try:
            with contextlib.redirect_stdout(out):
                rc = oo.main()
        finally:
            sys.argv = argv
        return rc, out.getvalue()

    def report(self, path):
        with open(path, encoding='utf-8', newline='') as f:
            lines = f.read().split('\n')
        head = lines[0].split('\t')
        return {r['rel']: r for r in (dict(zip(head, ln.split('\t'))) for ln in lines[1:] if ln)}

    def snapshot(self, root):
        out = {}
        for dp, _, fns in os.walk(root):
            for fn in fns:
                p = os.path.join(dp, fn)
                out[p] = mo.read(p)
        return out

    def test_report_and_nothing_written_to_the_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots, tsv = self.tree(tmp)
            before = self.snapshot(roots['mod'])
            rep, out_dir = os.path.join(tmp, 'r.tsv'), os.path.join(tmp, 'out')
            rc, out = self.run_main(roots['mod'], roots['1.3.0'], roots['2.0.0'], tsv, '--bucket', '2c',
                                    '--exclude', 'history/states/', '--old', roots['1.0.0'], '--report', rep, '--out-dir', out_dir)
            self.assertEqual(rc, 0)
            self.assertEqual(self.snapshot(roots['mod']), before)
            recs = self.report(rep)
            self.assertEqual(sorted(recs), ['common/x/clean.txt', 'common/x/stale.txt', 'common/y/real.txt'])
            self.assertEqual({rel: r['kind'] for rel, r in recs.items()},
                             {'common/x/clean.txt': 'clean', 'common/x/stale.txt': 'stale', 'common/y/real.txt': 'none'})
            c = recs['common/x/clean.txt']
            self.assertEqual((c['nearest'], c['versions'], c['conf_base'], c['conf_near'], c['problems'], c['broken']),
                             ('1.0.0', '1', '1', '0', '0', '0'))
            self.assertEqual((c['hunks'], c['stale_hunks'], c['conf_after'], c['stale_by']), ('2', '1', '0', '1.0.0:1'))
            self.assertEqual(recs['common/y/real.txt']['versions'], '0')
            # 衝突なしで通り，検査も通ったものだけ，下見用に書き出す
            self.assertEqual(mo.read(os.path.join(out_dir, 'common', 'x', 'clean.txt')), doc(a=1, b=3, c=5, d=9))
            self.assertFalse(os.path.exists(os.path.join(out_dir, 'common', 'y', 'real.txt')))
            self.assertIn('対象 3 本', out)
            self.assertIn('写しを基準に戻すと構造が崩れるファイル: 0 本', out)

    def test_broken_revert_is_reported_and_not_written_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots, tsv = self.tree(tmp)
            p = os.path.join('common', 'z', 'moved.txt')
            for name, body in (('mod', MV_OURS), ('1.3.0', MV_BASE), ('2.0.0', MV_THEIRS), ('1.0.0', MV_OLD)):
                _write(os.path.join(roots[name], p), body)
            with open(tsv, 'a', encoding='utf-8', newline='\n') as f:
                f.write('common/z/moved.txt\ttext\troot\troot\t2c both\n')
            rep, det, out_dir = os.path.join(tmp, 'r.tsv'), os.path.join(tmp, 'd.txt'), os.path.join(tmp, 'out')
            rc, out = self.run_main(roots['mod'], roots['1.3.0'], roots['2.0.0'], tsv, '--bucket', '2c', '--only', 'common/',
                                    '--old', roots['1.0.0'], '--report', rep, '--detail', det, '--out-dir', out_dir)
            self.assertEqual(rc, 0)
            r = self.report(rep)['common/z/moved.txt']
            self.assertEqual((r['kind'], r['conf_after'], r['broken']), ('clean', '0', '1'))
            self.assertIn('写しを基準に戻すと構造が崩れるファイル: 1 本 (clean 1)', out)
            self.assertIn('    1  clean のうち，検査で問題あり', out)
            self.assertIn('    1  clean のうち，検査で問題なし', out)
            with open(det, encoding='utf-8') as f:
                detail = f.read()
            self.assertIn('## common/z/moved.txt [clean]', detail)
            self.assertIn('余分: mv=7 (基準 1 / MOD 1 / 戻した後 2)', detail)
            self.assertNotIn('clean.txt', detail)
            # 検査をすべて通ったものだけ，下見用に書き出す
            self.assertTrue(os.path.exists(os.path.join(out_dir, 'common', 'x', 'clean.txt')))
            self.assertFalse(os.path.exists(os.path.join(out_dir, p)))

    def test_with_a_git_revision_the_mod_is_read_from_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots, tsv = self.tree(tmp)
            git = [mo.GIT, '-C', roots['mod'], '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                   '-c', 'core.autocrlf=false', '-c', 'commit.gpgsign=false']
            for args in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'v0']):
                subprocess.run(git + args, check=True, capture_output=True)
            _write(os.path.join(roots['mod'], 'common', 'x', 'clean.txt'), THEIRS)      # 作業ツリーは取り込み済み
            rep = os.path.join(tmp, 'r.tsv')
            args = (roots['mod'], roots['1.3.0'], roots['2.0.0'], tsv, '--bucket', '2c', '--old', roots['1.0.0'], '--report', rep,
                    '--only', 'common/x/clean')
            self.run_main(*args, '--ours-rev', 'HEAD')
            self.assertEqual(self.report(rep)['common/x/clean.txt']['kind'], 'clean')


if __name__ == '__main__':
    unittest.main()
