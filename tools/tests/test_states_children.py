# -*- coding: utf-8 -*-
"""states_children.py の検査．実行: python -I tools/tests/test_states_children.py"""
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
import states_children as sc  # noqa: E402


def state(sid, owner, cores, provs, extra='', manpower=1000):
    """ステートのファイル 1 本．extra は history の最後 (buildings の後ろ) に入れる行．"""
    lines = ['state = {', f'\tid = {sid}', f'\tname = "STATE_{sid}"', f'\tmanpower = {manpower}', '\tstate_category = town',
             '\thistory = {', f'\t\towner = {owner}']
    lines += [f'\t\tadd_core_of = {c}' for c in cores]
    lines += ['\t\tbuildings = {', '\t\t\tinfrastructure = 2', '\t\t}']
    if extra:
        lines.append(extra.rstrip('\n'))
    lines += ['\t}', '\tprovinces = {', '\t\t' + ' '.join(str(p) for p in provs), '\t}', '\tlocal_supplies = 0.0', '}', '']
    return '\n'.join(lines).encode()


def view(body):
    return ms.kv_view(mo.parse_tree(body))


# 元のステート 1 (州 10 20 30 40) を，MOD は AAA から BBB の領土にし，中核州も AAA から BBB に直した．
# 現行バニラは，州 30 40 を新しいステート 2 に切り出し，解放できる国 CCC の中核州を足した．
P_BASE = state(1, 'AAA', ['AAA'], [10, 20, 30, 40])
P_OURS = state(1, 'BBB', ['BBB'], [10, 20, 30, 40], manpower=9000)
P_THEIRS = state(1, 'AAA', ['AAA'], [10, 20])
CHILD = state(2, 'AAA', ['AAA', 'CCC'], [30, 40])
WANT = state(2, 'BBB', ['BBB', 'CCC'], [30, 40])
RULES = dict(stale='mod', conflict='mod', multi='merge', ownership='mod')
DLC = ('\t\t1936.1.1 = {\n\t\t\tIF = {\n\t\t\t\tlimit = { has_dlc = "X" }\n\t\t\t\tZZZ = { transfer_state = PREV }\n'
       '\t\t\t\tadd_core_of = ZZZ\n\t\t\t}\n\t\t}')
DLC_KEPT = DLC.replace('\t\t\t\tZZZ = { transfer_state = PREV }\n', '')
OLD_TRANSFER = '\t\t1939.1.1 = {\n\t\t\tDDD = { transfer_state = PREV }\n\t\t}'


def parent(base=P_BASE, ours=P_OURS, name='1-Parent.txt', olds=()):
    return sc.Parent(name, base, ours, olds)


class Build(unittest.TestCase):
    def good(self, child, parents, want, **rules):
        r = sc.build_child(child, parents, **(rules or RULES))
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(r.out, want)
        return r

    def test_fixture(self):
        self.assertEqual(ms.state_id(view(CHILD)), 2)
        self.assertEqual(view(WANT)[ms.OWNER_KEY], [b'=BBB'])
        self.assertEqual(CHILD.count(b'AAA'), 2)

    def test_owner_and_cores_follow_the_parent(self):
        r = self.good(CHILD, [parent()], WANT)
        self.assertEqual(r.owner, b'BBB')
        self.assertEqual(r.skipped, ())

    def test_nothing_else_of_the_parent_is_carried(self):
        ours = P_OURS.replace(b'infrastructure = 2', b'infrastructure = 9\n\t\t\tarms_factory = 5')
        ours = ours.replace(b'state_category = town', b'state_category = megalopolis')
        self.assertEqual(ours.count(b'arms_factory'), 1)
        self.good(CHILD, [parent(ours=ours)], WANT)                      # 人口 9000，区分，建物は持ってこない

    def test_parent_with_untouched_cores_changes_only_the_owner(self):
        ours = state(1, 'BBB', ['AAA'], [10, 20, 30, 40])
        self.good(CHILD, [parent(ours=ours)], state(2, 'BBB', ['AAA', 'CCC'], [30, 40]))

    def test_core_the_mod_added_is_added(self):
        ours = state(1, 'BBB', ['AAA', 'BBB'], [10, 20, 30, 40])
        r = sc.build_child(CHILD, [parent(ours=ours)], **RULES)
        self.assertEqual((r.issues, r.problems), ([], []))
        self.assertEqual(sorted(view(mo.split_bom(r.out)[1])[((b'state', b'history'), b'add_core_of')]), [b'=AAA', b'=BBB', b'=CCC'])

    def test_foreign_transfer_is_held_by_default(self):
        child = state(2, 'AAA', ['AAA', 'CCC'], [30, 40], extra=DLC)
        r = sc.build_child(child, [parent()], stale='mod', conflict='mod', multi='merge')
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'ownership'})

    def test_foreign_transfer_is_left_out_with_the_rule(self):
        child = state(2, 'AAA', ['AAA', 'CCC'], [30, 40], extra=DLC)
        r = self.good(child, [parent()], state(2, 'BBB', ['BBB', 'CCC'], [30, 40], extra=DLC_KEPT))
        self.assertEqual([(ms.label(pk), vals) for pk, vals in r.skipped], [('history/1936.1.1/if/ZZZ/transfer_state', [b'=PREV'])])
        self.assertIn(b'add_core_of = ZZZ', r.out)                       # 同じ条件の中核州の変更は残る

    def test_transfer_the_parent_already_had_is_kept(self):
        base = state(1, 'AAA', ['AAA'], [10, 20, 30, 40], extra=OLD_TRANSFER)
        ours = state(1, 'BBB', ['BBB'], [10, 20, 30, 40], extra=OLD_TRANSFER)
        child = state(2, 'AAA', ['AAA', 'CCC'], [30, 40], extra=OLD_TRANSFER)
        r = self.good(child, [parent(base, ours)], state(2, 'BBB', ['BBB', 'CCC'], [30, 40], extra=OLD_TRANSFER))
        self.assertEqual(r.skipped, ())

    def test_two_parents_that_agree(self):
        second = parent(state(3, 'AAA', ['AAA'], [50, 60]), state(3, 'BBB', ['BBB'], [50, 60]), '3-Second.txt')
        self.good(CHILD, [parent(), second], WANT)

    def test_two_parents_that_disagree_are_held(self):
        second = parent(state(3, 'AAA', ['AAA'], [50, 60]), state(3, 'DDD', ['DDD'], [50, 60]), '3-Second.txt')
        r = sc.build_child(CHILD, [parent(), second], **RULES)
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'parents'})

    def test_parent_whose_owner_the_mod_did_not_change_is_held(self):
        second = parent(state(3, 'AAA', ['AAA'], [50, 60]), state(3, 'AAA', ['AAA'], [50, 60], manpower=7), '3-Second.txt')
        r = sc.build_child(CHILD, [parent(), second], **RULES)
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'parents'})

    def test_no_parent_is_held(self):
        r = sc.build_child(CHILD, [], **RULES)
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'parents'})

    def test_mod_owner(self):
        self.assertEqual(sc.mod_owner(parent(), **RULES), b'BBB')
        self.assertIsNone(sc.mod_owner(parent(ours=P_BASE.replace(b'manpower = 1000', b'manpower = 7')), **RULES))
        # MOD の所有国が古い版のバニラと同じ: MOD は直していない
        olds = [('1.0', view(state(1, 'BBB', ['BBB'], [10, 20, 30, 40])))]
        self.assertIsNone(sc.mod_owner(parent(olds=olds), **RULES))

    def test_vanilla_gave_the_child_to_a_third_country(self):
        child = state(2, 'EEE', ['AAA', 'CCC'], [30, 40])
        self.good(child, [parent()], WANT)                               # 双方が変えた: MOD の所有国
        r = sc.build_child(child, [parent()], stale='mod', multi='merge', ownership='mod')
        self.assertIsNone(r.out)
        self.assertEqual({k for k, _ in r.issues}, {'conflict'})

    def test_child_that_already_matches_is_returned_as_is(self):
        r = self.good(WANT, [parent()], WANT)
        self.assertEqual(sum(r.ops.values()), 0)

    def test_dated_owner_change_made_by_the_mod_is_carried(self):
        dated = '\t\t1939.1.1 = {\n\t\t\towner = DDD\n\t\t}'
        ours = state(1, 'BBB', ['BBB'], [10, 20, 30, 40], extra=dated)
        self.good(CHILD, [parent(ours=ours)], state(2, 'BBB', ['BBB', 'CCC'], [30, 40], extra=dated))

    def test_bom_and_crlf_of_the_vanilla_file_are_kept(self):
        child = b'\xef\xbb\xbf' + CHILD.replace(b'\n', b'\r\n')
        self.good(child, [parent()], b'\xef\xbb\xbf' + WANT.replace(b'\n', b'\r\n'))

    def test_result_is_checked(self):
        exp, issues, skipped, owner = sc.child_expected(CHILD, [parent()], **RULES)
        self.assertEqual(issues, [])
        self.assertEqual(sc.check_child(CHILD, exp, WANT), [])
        self.assertTrue(sc.check_child(CHILD, exp, CHILD))                                         # 何も直していない
        self.assertTrue(sc.check_child(CHILD, exp, WANT.replace(b'manpower = 1000', b'manpower = 5')))   # ほかの項目が変わった
        self.assertTrue(sc.check_child(CHILD, exp, WANT.replace(b'\tlocal_supplies = 0.0\n}', b'\tlocal_supplies = 0.0\n')))

    def test_unknown_rule_is_rejected(self):
        with self.assertRaises(ValueError):
            sc.build_child(CHILD, [parent()], ownership='vanilla')


def _write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(body)


class Main(unittest.TestCase):
    HEAD = 'rel\tkind\tbase_src\ttheirs_src\tbucket\n'
    PARENT, CHILD_REL = 'history/states/1-Parent.txt', 'history/states/2-Child.txt'
    FLAGS = ('--stale', 'mod', '--conflict', 'mod', '--multi', 'merge', '--ownership', 'mod')

    def tree(self, tmp, ours=P_OURS, child=CHILD):
        mod, base, theirs = (os.path.join(tmp, x) for x in ('mod', 'base', 'theirs'))
        _write(os.path.join(mod, self.PARENT), ours)
        _write(os.path.join(base, self.PARENT), P_BASE)
        _write(os.path.join(theirs, self.PARENT), P_THEIRS)
        _write(os.path.join(theirs, self.CHILD_REL), child)
        # MOD が上書きしていないステート 9 と，そこから分かれた新しいステート 8 (対象にならない)
        _write(os.path.join(base, 'history', 'states', '9-Other.txt'), state(9, 'AAA', ['AAA'], [90, 91]))
        _write(os.path.join(theirs, 'history', 'states', '9-Other.txt'), state(9, 'AAA', ['AAA'], [90]))
        _write(os.path.join(theirs, 'history', 'states', '8-Unrelated.txt'), state(8, 'AAA', ['AAA'], [91]))
        tsv = os.path.join(tmp, 'c.tsv')
        with open(tsv, 'w', encoding='utf-8', newline='\n') as f:
            f.write(self.HEAD + f'{self.PARENT}\ttext\troot\troot\t2c both\n')
        return mod, base, theirs, tsv

    def run_main(self, *args):
        argv, out = sys.argv, io.StringIO()
        sys.argv = ['states_children.py'] + list(args)
        try:
            with contextlib.redirect_stdout(out):
                rc = sc.main()
        finally:
            sys.argv = argv
        return rc, out.getvalue()

    def report(self, path):
        with open(path, encoding='utf-8', newline='') as f:
            lines = f.read().split('\n')
        head = lines[0].split('\t')
        return [dict(zip(head, ln.split('\t'))) for ln in lines[1:] if ln]

    def git(self, cwd, *args):
        subprocess.run([mo.GIT, '-C', cwd, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                        '-c', 'core.autocrlf=false', '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True)

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep, out_dir = os.path.join(tmp, 'r.tsv'), os.path.join(tmp, 'out')
            rc, out = self.run_main(mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--out-dir', out_dir)
            self.assertEqual(rc, 0)
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))
            recs = self.report(rep)
            self.assertEqual([r['rel'] for r in recs], [self.CHILD_REL])           # ステート 8 は対象外
            rec = recs[0]
            self.assertEqual((rec['status'], rec['parents'], rec['owner'], rec['cores']),
                             ('ready', '1-Parent.txt:2', 'AAA -> BBB', 'AAA,CCC -> BBB,CCC'))
            self.assertEqual(mo.read(os.path.join(out_dir, self.CHILD_REL)), WANT)

    def test_apply_then_rerun_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep = os.path.join(tmp, 'r.tsv')
            args = (mod, base, theirs, tsv, *self.FLAGS, '--report', rep)
            self.run_main(*args, '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            self.assertEqual(mo.read(os.path.join(mod, self.CHILD_REL)), WANT)
            self.run_main(*args, '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'unchanged')
            self.run_main(*args, '--verify')
            self.assertEqual(self.report(rep)[0]['status'], 'ok')

    def test_verify_finds_a_missing_or_altered_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep = os.path.join(tmp, 'r.tsv')
            args = (mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--verify')
            self.run_main(*args)
            self.assertEqual(self.report(rep)[0]['status'], 'ng')                  # まだ作っていない
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))    # 検査は何も書かない
            _write(os.path.join(mod, self.CHILD_REL), WANT.replace(b'owner = BBB', b'owner = AAA'))
            self.run_main(*args)
            self.assertEqual(self.report(rep)[0]['status'], 'ng')
            _write(os.path.join(mod, self.CHILD_REL), WANT.replace(b'manpower = 1000', b'manpower = 5'))
            self.run_main(*args)
            self.assertEqual(self.report(rep)[0]['status'], 'ng')                  # 領有のほかを変えてあっても見つける

    def test_existing_different_file_is_not_overwritten_without_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            rep = os.path.join(tmp, 'r.tsv')
            edited = WANT.replace(b'manpower = 1000', b'manpower = 5')
            _write(os.path.join(mod, self.CHILD_REL), edited)
            args = (mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--apply')
            self.run_main(*args)
            self.assertEqual(self.report(rep)[0]['status'], 'diverged')
            self.assertEqual(mo.read(os.path.join(mod, self.CHILD_REL)), edited)
            self.run_main(*args, '--overwrite')
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            self.assertEqual(mo.read(os.path.join(mod, self.CHILD_REL)), WANT)

    def test_held_child_is_not_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, child=state(2, 'AAA', ['AAA', 'CCC'], [30, 40], extra=DLC))
            rep, det = os.path.join(tmp, 'r.tsv'), os.path.join(tmp, 'd.txt')
            self.run_main(mod, base, theirs, tsv, '--stale', 'mod', '--conflict', 'mod', '--multi', 'merge',
                          '--report', rep, '--detail', det, '--apply')
            rec = self.report(rep)[0]
            self.assertEqual((rec['status'], rec['issues']), ('held', 'ownership:1'))
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))
            with open(det, encoding='utf-8') as f:
                self.assertIn('ownership', f.read())

    def test_parent_the_mod_did_not_give_away_is_not_a_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, ours=P_BASE.replace(b'manpower = 1000', b'manpower = 9000'))
            rep = os.path.join(tmp, 'r.tsv')
            rc, out = self.run_main(mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--apply')
            self.assertEqual(self.report(rep), [])
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))
            self.assertIn('対象 0 本', out)

    def test_child_with_provinces_from_elsewhere_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, child=state(2, 'AAA', ['AAA', 'CCC'], [30, 40, 91]))
            os.remove(os.path.join(theirs, 'history', 'states', '8-Unrelated.txt'))
            rep = os.path.join(tmp, 'r.tsv')
            self.run_main(mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--apply')
            rec = self.report(rep)[0]
            self.assertEqual((rec['status'], rec['issues']), ('held', 'parents:1'))
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))

    def test_child_that_needs_no_change_gets_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp, child=WANT)
            rep = os.path.join(tmp, 'r.tsv')
            self.run_main(mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'asis')
            self.assertFalse(os.path.exists(os.path.join(mod, self.CHILD_REL)))
            self.run_main(mod, base, theirs, tsv, *self.FLAGS, '--report', rep, '--verify')
            self.assertEqual(self.report(rep)[0]['status'], 'ok')

    def test_with_a_git_revision_the_parent_is_read_from_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, base, theirs, tsv = self.tree(tmp)
            self.git(mod, 'init', '-q')
            self.git(mod, 'add', '-A')
            self.git(mod, 'commit', '-q', '-m', 'v0')
            # 元のステートは取り込み済みで，作業ツリーでは中核州が現行バニラの形になっている
            _write(os.path.join(mod, self.PARENT), state(1, 'BBB', ['AAA'], [10, 20]))
            rep = os.path.join(tmp, 'r.tsv')
            args = (mod, base, theirs, tsv, *self.FLAGS, '--report', rep)
            self.run_main(*args, '--ours-rev', 'HEAD', '--apply')
            self.assertEqual(self.report(rep)[0]['status'], 'applied')
            self.assertEqual(mo.read(os.path.join(mod, self.CHILD_REL)), WANT)       # 版の中身 (中核州 BBB) から決めた
            self.run_main(*args, '--ours-rev', 'HEAD', '--verify')
            self.assertEqual(self.report(rep)[0]['status'], 'ok')
            self.run_main(*args, '--verify')                                         # 作業ツリーを元にすると，中核州が合わない
            self.assertEqual(self.report(rep)[0]['status'], 'ng')


if __name__ == '__main__':
    unittest.main()
