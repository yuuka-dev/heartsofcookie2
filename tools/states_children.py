# -*- coding: utf-8 -*-
"""MOD が所有国を変えたステートから，バニラが新しく切り出したステートに，MOD の配分を引き継ぐ．

現行バニラには，基準バニラに無かったステートがある．その州が「MOD が所有国を直したステート」から来ているとき，
MOD は新しいステートを上書きしていないので，何もしなければバニラの所有国に戻ってしまう．
この道具は，新しいステートの上書きファイルを作る．現行バニラのファイルを土台にして，次の項目だけを直す
(ほかは 1 バイトも変えない)．

  領有   : owner, controller, transfer_state_to, set_state_owner_to, set_state_controller_to, <国> = { transfer_state }
  中核州 : add_core_of, remove_core_of

項目ごとの決まりは merge_states.py と同じで，3 者を次のように読み替える．
  基準 = 元のステートの基準バニラ (古い版の指定があれば，それも使う)
  MOD  = 元のステートの MOD のファイル
  現行 = 新しいステートの現行バニラ
つまり，
  - 所有国は，元のステートで MOD が直した国にする (バニラが新しいステートを別の国にしていれば --conflict mod が要る)．
  - 中核州は，元のステートで MOD が足した国を足し，消した国を消す．バニラが新しいステートに足した国は残る (--multi merge)．
  - バニラが足した，MOD の所有国ではない国への譲渡は入れない (--ownership mod)．
    元のステートの MOD のファイルにもある譲渡は，そのまま残る．
ほかの項目 (人口，区分，資源，建物，勝利点，州の一覧，補給) は，現行バニラのまま．請求権は対象にしない．

対象になるのは，次の両方を満たすステート．
  - ID が基準バニラに無い (現行バニラが新しく作った)
  - 州の元のステート (基準バニラでその州が入っていたステート) の中に，MOD が所有国を直したものがある
    (MOD の所有国が，基準バニラとも，どの古い版のバニラとも違う)
次のときは，決められないので書かない (保留)．
  - 州の元のステートに，MOD が所有国を直していないもの・MOD が上書きしていないものが混ざっている
  - 元のステートが複数あって，所有国か結果が食い違う
  - merge_states.py の規則で保留になる項目がある，またはこの道具では安全に書き込めない形だった
結果が現行バニラと同じなら，上書きは要らないので作らない．

使い方:
  python -I tools/states_children.py <MOD> <BASE> <THEIRS> <仕分け TSV> --ours-rev v2.7.0 --old <古い版> ... <規則>
      [--apply [--overwrite]] [--verify] [--report <TSV>] [--detail <テキスト>] [--out-dir <フォルダ>] [--only <名前の先頭>]

--apply を付けないと何も書き換えない．--verify は，いまの MOD のファイルが決まりどおりかを検査する (何も書かない)．
既にあるファイルが結果と違うときは，--overwrite が無ければ上書きしない (手で直されているかもしれないため)．
規則と古い版の指定は merge_states.py と同じ (--stale, --conflict, --multi, --ownership, --old など)．
--ours-rev を付けると，元のステートの MOD のファイルを git の版から読む．元のステートを取り込んだ後は，これを付ける
(作業ツリーのファイルは，もう MOD の元の中身ではないため)．
"""
import argparse
import collections
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merge_overrides as mo  # noqa: E402
import merge_states as ms  # noqa: E402

# 新しいステートに引き継ぐ項目のキー (どのブロックにあっても対象)
ALLOC_KEYS = frozenset(ms.TRANSFER_KEYS | {b'transfer_state', b'add_core_of', b'remove_core_of'})
CORE_KEY = ((b'state', b'history'), b'add_core_of')
# 州の元のステート．name は表示用の名前，base と ours はファイルの中身 (ours が None なら MOD は上書きしていない)，
# olds は古い版での見え方 (ms.resolve に渡す形)
Parent = collections.namedtuple('Parent', 'name base ours olds')
Parent.__new__.__defaults__ = ((),)
# out が None なら書けない (issues に理由)．exp はあるべき値，owner は MOD の所有国，skipped は入れなかった譲渡
Built = collections.namedtuple('Built', 'out issues problems ops skipped owner exp')


def view_of(raw):
    """ファイルの中身 (BOM があってもよい) の，項目単位の見え方．"""
    return ms.kv_view(mo.parse_tree(mo.split_bom(raw)[1]))


def alloc(view):
    """領有と中核州の項目だけの見え方．"""
    return {pk: v for pk, v in view.items() if pk[1] in ALLOC_KEYS}


def mod_owner(parent, **rules):
    """元のステートで MOD が直した所有国．直していなければ None (基準か古い版のバニラと同じ所有国)．"""
    vo = view_of(parent.ours)
    origin = ms.resolve(alloc(view_of(parent.base)), alloc(vo), {}, None, parent.olds, **rules)[3]
    if origin.get(ms.OWNER_KEY, (None, ''))[1] != 'mod' or len(vo.get(ms.OWNER_KEY, [])) != 1:
        return None
    return vo[ms.OWNER_KEY][0].lstrip(b'=')


def child_expected(theirs_raw, parents, **rules):
    """新しいステートのあるべき値．戻り値は (あるべき値, 保留の理由, 入れなかった譲渡, MOD の所有国)．

    parents: 州の元のステート (Parent) の並び．保留の理由は (種類, 説明) のリストで，1 つでもあれば書かない．
    """
    vt = view_of(theirs_raw)
    issues, results = [], []
    if not parents:
        issues.append(('parents', '州の元のステートが無い'))
    for p in parents:
        owner = mod_owner(p, **rules) if p.ours is not None else None
        if owner is None:
            issues.append(('parents', f'{p.name}: MOD が所有国を直していないステートの州が混ざっている'))
            continue
        skipped = []
        exp, _, held, _ = ms.resolve(alloc(view_of(p.base)), alloc(view_of(p.ours)), alloc(vt), None, p.olds, None, skipped,
                                     **rules)
        issues += [(kind, f'{p.name}: {desc}') for kind, desc, _ in held]
        results.append((p.name, owner, exp, skipped))
    for name, owner, exp, _ in results[1:]:
        if owner != results[0][1] or exp != results[0][2]:
            issues.append(('parents', f'元のステートで結果が食い違う: {results[0][0]} と {name}'))
    if issues:
        return {}, issues, [], None
    _, owner, part, skipped = results[0]
    exp = {pk: ms.cvals(vt, pk) for pk in vt if pk[1] not in ALLOC_KEYS and vt[pk]}     # ほかの項目は現行バニラのまま
    exp.update(part)
    return exp, [], skipped, owner


def check_child(theirs_raw, exp, out_raw):
    """書いた結果 out を，あるべき値と項目ごとに突き合わせる．問題の説明のリストを返す (空なら問題なし)．"""
    (bom_t, theirs), (bom_o, out) = mo.split_bom(theirs_raw), mo.split_bom(out_raw)
    vm = ms.kv_view(mo.parse_tree(out))
    problems = []
    for pk in sorted(set(exp) | set(vm)):
        e, g = exp.get(pk, []), ms.cvals(vm, pk)
        if e != g:
            problems.append(f'{ms.label(pk)}: あるべき値 {ms.fmt(e)} / 結果 {ms.fmt(g)}')
    if mo.brace_balance(out) != mo.brace_balance(theirs):
        problems.append(f'括弧の数が土台と違う (土台 {mo.brace_balance(theirs)} / 結果 {mo.brace_balance(out)})')
    if bool(bom_t) != bool(bom_o):
        problems.append('BOM の有無が土台と違う')
    return problems


def build_child(theirs_raw, parents, **rules):
    """新しいステートの上書きを作る．土台は現行バニラのファイル．out が None なら書けない (issues に理由)．

    結果が現行バニラと同じなら，out は theirs_raw そのもの (上書きは要らない)．
    """
    none = collections.Counter()
    exp, issues, skipped, owner = child_expected(theirs_raw, parents, **rules)
    if issues:
        return Built(None, issues, [], none, (), None, {})
    bom, canvas = mo.split_bom(theirs_raw)
    tree = mo.parse_tree(canvas)
    vt = ms.kv_view(tree)
    todo = sorted(pk for pk in set(exp) | set(vt) if ms.cvals(vt, pk) != exp.get(pk, []))
    root = ms.parse_cst(canvas)
    if ms.cst_as_tree(root) != tree:
        return Built(None, [('unsupported', '土台の解析結果が 2 つの方法で一致しない')], [], none, (), owner, exp)
    donors = []
    for p in parents:                                     # 値の書き方とブロックは，元のステートの MOD のファイルから借りる
        body = mo.split_bom(p.ours)[1]
        t = mo.parse_tree(body)
        donors.append(ms.Donor(body, t, ms.kv_view(t)))
    donors.append(ms.Donor(canvas, tree, vt))
    edits, ops, unsupported = ms.plan_edits(canvas, root, vt, tuple(donors), exp, todo)
    if unsupported:
        return Built(None, [('unsupported', u) for u in unsupported], [], ops, (), owner, exp)
    try:
        out = ms.apply_edits(canvas, edits)
    except ms.EditOverlap as e:
        return Built(None, [('unsupported', str(e))], [], ops, (), owner, exp)
    out = (mo.BOM if bom else b'') + out
    return Built(out, [], check_child(theirs_raw, exp, out), ops, tuple(skipped), owner, exp)


def names(vals):
    """値の並びを，国の名前の並びにする (表示用)．"""
    return b','.join(v.lstrip(b'=') for v in vals).decode('utf-8', 'replace') or '(なし)'


def change(before, after, pk):
    """項目の変わり方 (表示用)．変わっていなければ空．"""
    a, b = ms.cvals(before, pk), ms.cvals(after, pk)
    return '' if a == b else f'{names(a)} -> {names(b)}'


# ---------------------------------------------------------------- 実行

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mod')
    ap.add_argument('base')
    ap.add_argument('theirs')
    ap.add_argument('tsv')
    ap.add_argument('--ours-rev', metavar='REV')
    ms.add_rule_options(ap)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--overwrite', action='store_true')
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--report')
    ap.add_argument('--detail')
    ap.add_argument('--out-dir')
    ap.add_argument('--only')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if a.verify and a.apply:
        ap.error('--verify は --apply と同時に使えない')

    rules = ms.rules_of(a)
    versions = ms.load_old_versions(a.old)
    base_views, theirs_views = {}, {}
    base_files = ms.state_files(a.base, base_views)
    theirs_files = ms.state_files(a.theirs, theirs_views)
    prov_base = {}                                        # 州 -> 基準バニラでその州が入っていたステートの ID
    for sid in sorted(base_files):
        for x in base_views[base_files[sid]].get(ms.PROV_KEY, []):
            prov_base.setdefault(x, sid)

    def key_of(path):
        return os.path.normcase(os.path.abspath(path))

    rows = {}                                             # 基準バニラのファイル -> 仕分けの行 (MOD が元から上書きしているステート)
    with open(a.tsv, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['rel'].startswith('history/states/') and r['kind'] == 'text' and r['base_src']:
                bp = mo.source_path(a.base, r['base_src'], r['rel'])
                if bp:
                    rows[key_of(bp)] = r

    cache = {}

    def parent_of(psid):
        """元のステート．MOD が上書きしていなければ ours は None．"""
        if psid not in cache:
            path = base_files.get(psid)
            r = rows.get(key_of(path)) if path else None
            ours = None
            if r is not None:
                wp = os.path.join(a.mod, r['rel'].replace('/', os.sep))
                if a.ours_rev:
                    ours = mo.git_show(a.mod, a.ours_rev, r['rel'])
                elif os.path.isfile(wp):
                    ours = mo.read(wp)
            if path is None:
                cache[psid] = Parent('(基準バニラに無い州)', None, None)
            elif ours is None:
                cache[psid] = Parent(os.path.basename(path), mo.read(path), None)
            else:
                olds = tuple(ms.olds_for(versions, view_of(ours))) if versions else ()
                cache[psid] = Parent(os.path.basename(path), mo.read(path), ours, olds)
        return cache[psid]

    targets = []
    for sid in sorted(s for s in theirs_files if s not in base_files):
        tp = theirs_files[sid]
        if a.only and not os.path.basename(tp).startswith(a.only):
            continue
        counts = collections.Counter(prov_base.get(x) for x in theirs_views[tp].get(ms.PROV_KEY, []))
        order = sorted(counts.items(), key=lambda kv: (-kv[1], -1 if kv[0] is None else kv[0]))
        parents = [(parent_of(psid), n) for psid, n in order]
        if any(p.ours is not None and mod_owner(p, **rules) is not None for p, _ in parents):
            targets.append((tp, parents))

    stat = collections.Counter()
    kinds = collections.Counter()
    items = collections.Counter()
    ops_total = collections.Counter()
    skipped_total = collections.Counter()
    out_rows, details = [], []
    for tp, parents in targets:
        rel = 'history/states/' + os.path.basename(tp)
        wp = os.path.join(a.mod, rel.replace('/', os.sep))
        theirs_raw = mo.read(tp)
        rec = dict(rel=rel, status='', issues='', parents=', '.join(f'{p.name}:{n}' for p, n in parents),
                   owner='', cores='', skipped='', ops='', note='')
        out_rows.append(rec)
        res = build_child(theirs_raw, [p for p, _ in parents], **rules)
        rec['ops'] = ' '.join(f'{k}:{v}' for k, v in sorted(res.ops.items()))
        if res.out is None:
            ks = collections.Counter(k for k, _ in res.issues)
            rec['status'] = 'held'
            rec['issues'] = ' '.join(f'{k}:{v}' for k, v in sorted(ks.items()))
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
        vt, vr = theirs_views[tp], view_of(res.out)
        rec['owner'] = change(vt, vr, ms.OWNER_KEY)
        rec['cores'] = change(vt, vr, CORE_KEY)
        rec['skipped'] = ', '.join(f'{ms.label(pk)} {ms.fmt(vals)}' for pk, vals in res.skipped)
        if res.skipped:
            skipped_total['files'] += 1
            skipped_total['items'] += len(res.skipped)
        work = mo.read(wp) if os.path.isfile(wp) else None
        asis = res.out == theirs_raw                      # 現行バニラのままで，MOD の配分と同じ
        if a.verify:
            if work is None:
                probs = [] if asis else ['上書きファイルが無い (バニラの所有国のままになっている)']
            else:
                probs = check_child(theirs_raw, res.exp, work)
            if probs:
                rec['status'] = 'ng'
                rec['note'] = f'{len(probs)} 件'
                stat['検査に引っかかった'] += 1
                details.append((rel, probs))
            else:
                rec['status'] = 'ok'
                stat['検査を通った'] += 1
            continue
        if asis:
            rec['status'] = 'asis'
            stat['バニラのままで足りている (上書きを作らない)'] += 1
            if work is not None and work != theirs_raw:
                rec['note'] = 'MOD に，バニラと違う同じ名前のファイルがある'
            continue
        if work == res.out:
            plan = 'unchanged'
        elif work is not None and not a.overwrite:
            plan = 'diverged'                             # 手で直されているかもしれないので，断りなしには上書きしない
        else:
            plan = 'applied' if a.apply else 'ready'
        rec['status'] = plan
        if a.out_dir and plan != 'diverged':
            op = os.path.join(a.out_dir, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(op), exist_ok=True)
            with open(op, 'wb') as f:
                f.write(res.out)
        if plan == 'unchanged':
            stat['いまのファイルと同じ (作成済み)'] += 1
        elif plan == 'diverged':
            stat['いまのファイルが結果と違う (上書きしない)'] += 1
        elif plan == 'applied':
            os.makedirs(os.path.dirname(wp), exist_ok=True)
            with open(wp, 'wb') as f:
                f.write(res.out)
            stat['書き換えた'] += 1
        else:
            stat['書き換えられる'] += 1
        if plan != 'diverged':
            ops_total.update(res.ops)

    if a.report:
        cols = ['rel', 'status', 'issues', 'parents', 'owner', 'cores', 'skipped', 'ops', 'note']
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

    what = ' (検査のみ)' if a.verify else ' (書き換えあり)' if a.apply else ' (試算のみ)'
    src = f'，MOD の元は {a.ours_rev}' if a.ours_rev else ''
    print(f'対象 {len(targets)} 本{what}{src}')
    print(f'規則: stale={a.stale} conflict={a.conflict} multi={a.multi} ownership={a.ownership}'
          f' / 古い版: {", ".join(n for n, _ in versions) or "(なし)"}')
    for k, v in sorted(stat.items()):
        print(f'  {v:5d}  {k}')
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
