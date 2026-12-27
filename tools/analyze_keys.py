# -*- coding: utf-8 -*-
"""MOD とバニラのスクリプトを粗く字句解析し，版ずれの規模を数える（調査用・読み取り専用）．

使い方: python -I tools/analyze_keys.py <MODルート> <バニラルート> <出力フォルダ>

出すもの:
  A. MOD の左辺キーのうち，バニラ現行版にも documentation にも一度も現れないもの（廃止キー候補）
  B. MOD が同名で上書きするせいで消える，バニラ現行版の定義（ID）と，それを参照するバニラ未上書きファイルの箇所数
  C. MOD の単純参照（has_tech など）で，適用後の世界に定義が無いもの
  D. MOD 内の has_dlc の値

厳密な構文解析ではない．規模（桁）をつかむための近似．
"""
import collections
import os
import re
import sys

mod_root, van_root, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
sys.stdout.reconfigure(encoding="utf-8")

TOK = re.compile(r'"[^"\n]*"|[{}]|[<>=!]+|[^\s{}=<>!"]+')
OPS = {"=", "<", ">", "<=", ">=", "!=", "=="}
SCRIPT_DIRS = ("common", "events", "history")
REF_KEYS = {
    "has_tech", "add_ideas", "remove_ideas", "has_idea", "has_completed_focus",
    "has_decision", "activate_decision", "activate_mission", "remove_decision",
    "remove_mission", "unlock_decision_tooltip", "complete_national_focus",
    "unlock_national_focus", "add_trait", "remove_trait", "has_trait",
    "add_unit_leader_trait", "remove_unit_leader_trait", "add_country_leader_trait",
    "has_country_leader_with_trait", "has_government", "ruling_party",
}


def read_tokens(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return [], False
    bom = data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    toks = []
    for line in text.splitlines():
        cut = len(line)
        inq = False
        for j, ch in enumerate(line):
            if ch == '"':
                inq = not inq
            elif ch == "#" and not inq:
                cut = j
                break
        toks.extend(TOK.findall(line[:cut]))
    return toks, bom


def walk(root):
    for d in SCRIPT_DIRS:
        base = os.path.join(root, d)
        for dp, _dn, fn in os.walk(base):
            for n in fn:
                if n.lower().endswith(".txt"):
                    full = os.path.join(dp, n)
                    yield os.path.relpath(full, root).replace("\\", "/"), full


def category(rel):
    p = rel.split("/")
    if p[0] in ("common", "history") and len(p) >= 3:
        return p[0] + "/" + p[1]
    return p[0]


class Info:
    __slots__ = ("lhs", "defs", "idvals", "alltok", "refs", "dlc", "bom")


def analyze(path):
    toks, bom = read_tokens(path)
    info = Info()
    info.lhs = collections.Counter()
    info.defs = set()
    info.idvals = set()
    info.alltok = collections.Counter()
    info.refs = []  # (参照キー, 値)
    info.dlc = collections.Counter()
    info.bom = bom
    depth = 0
    n = len(toks)
    for i, t in enumerate(toks):
        if t == "{":
            depth += 1
            continue
        if t == "}":
            depth = max(0, depth - 1)
            continue
        if t in OPS:
            continue
        tl = t.strip('"').casefold()
        info.alltok[tl] += 1
        if i + 1 < n and toks[i + 1] in OPS:
            info.lhs[tl] += 1
            nxt = toks[i + 2] if i + 2 < n else ""
            if nxt == "{" and depth <= 2:
                info.defs.add(tl)
            if tl == "id" and nxt and nxt not in "{}":
                info.idvals.add(nxt.strip('"').casefold())
            if tl == "has_dlc" and nxt:
                info.dlc[nxt.strip('"')] += 1
            if tl in REF_KEYS and nxt:
                if nxt == "{":
                    j = i + 3
                    while j < n and toks[j] != "}":
                        if toks[j] not in OPS and toks[j] != "{":
                            info.refs.append((tl, toks[j].strip('"').casefold()))
                        j += 1
                elif nxt != "}":
                    info.refs.append((tl, nxt.strip('"').casefold()))
    return info


def doc_names(name):
    p = os.path.join(van_root, "documentation", name)
    out = set()
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"^\* \[([A-Za-z0-9_@]+)\]\(#", line)
                if m:
                    out.add(m.group(1).casefold())
    except OSError:
        pass
    return out


def looks_like_noise(k):
    if not k or k[0].isdigit() or k[0] in "@-+.":
        return True
    if len(k) <= 3:
        return True  # 国タグなど
    return any(c in k for c in "?:^[]|%$")


print("読み込み中 ...", flush=True)
van = {rel.casefold(): (rel, analyze(full)) for rel, full in walk(van_root)}
mod = {rel.casefold(): (rel, analyze(full)) for rel, full in walk(mod_root)}
overridden = set(mod) & set(van)
print(f"バニラ script: {len(van)} 本 / MOD script: {len(mod)} 本 / 同名上書き: {len(overridden)} 本 / MOD独自: {len(mod) - len(overridden)} 本")

doc = doc_names("effects_documentation.md") | doc_names("triggers_documentation.md") | doc_names("modifiers_documentation.md")
print(f"documentation の effect/trigger/modifier 名: {len(doc)} 個")

van_lhs_all = set()
van_tok_all = set()
for _k, (_rel, inf) in van.items():
    van_lhs_all.update(inf.lhs)
    van_tok_all.update(inf.alltok)

# ---------- A ----------
ov_cnt = collections.Counter()
own_cnt = collections.Counter()
files_of = collections.defaultdict(set)
mod_defs_all = set()
for k, (rel, inf) in mod.items():
    mod_defs_all.update(inf.defs)
    mod_defs_all.update(inf.idvals)
    tgt = ov_cnt if k in overridden else own_cnt
    for key, c in inf.lhs.items():
        if key in van_lhs_all or key in doc or looks_like_noise(key):
            continue
        tgt[key] += c
        files_of[key].add(category(rel))

unknown = set(ov_cnt) | set(own_cnt)
# MOD 内で「定義」されている ID は廃止キーではないので分ける
unknown_syntax = {k for k in unknown if k not in mod_defs_all}
print("\n===== A. バニラ1.20.2 にも documentation にも無い左辺キー =====")
print(f"種類数: 全体 {len(unknown)} / うち MOD 内で定義されている ID らしきもの {len(unknown) - len(unknown_syntax)} / 残り（廃止キー候補） {len(unknown_syntax)}")
rows = sorted(unknown_syntax, key=lambda k: -(ov_cnt[k] + own_cnt[k]))
print(f"廃止キー候補の延べ出現数: 上書きファイル内 {sum(ov_cnt[k] for k in unknown_syntax)} / 独自ファイル内 {sum(own_cnt[k] for k in unknown_syntax)}")
print("上位 70（上書き内 / 独自内 / キー / 出現フォルダ）:")
for k in rows[:70]:
    print(f"  {ov_cnt[k]:6d} {own_cnt[k]:6d}  {k}   [{', '.join(sorted(files_of[k]))[:90]}]")
with open(os.path.join(out_dir, "A_unknown_keys.tsv"), "w", encoding="utf-8") as f:
    f.write("key\tin_overriding_files\tin_mod_only_files\tdefined_in_mod\tfolders\n")
    for k in sorted(unknown, key=lambda k: -(ov_cnt[k] + own_cnt[k])):
        f.write(f"{k}\t{ov_cnt[k]}\t{own_cnt[k]}\t{int(k in mod_defs_all)}\t{','.join(sorted(files_of[k]))}\n")

# ---------- B ----------
world_defs = set(mod_defs_all)
world_lhs = set()
for k, (_rel, inf) in mod.items():
    world_lhs.update(inf.lhs)
for k, (_rel, inf) in van.items():
    if k in overridden:
        continue
    world_defs.update(inf.defs)
    world_defs.update(inf.idvals)
    world_lhs.update(inf.lhs)

lost_loose = collections.defaultdict(set)  # カテゴリ -> 失われる定義
for k in overridden:
    rel, vinf = van[k]
    cat = category(rel)
    for d in (vinf.defs | vinf.idvals):
        if d in world_defs or looks_like_noise(d):
            continue
        lost_loose[cat].add(d)
lost_all = set().union(*lost_loose.values()) if lost_loose else set()
lost_strict = {d for d in lost_all if d not in world_lhs}
lost_cat = {}
for cat, s in lost_loose.items():
    for d in s:
        lost_cat[d] = cat

ref_by_src = collections.Counter()
ref_by_lostcat = collections.Counter()
ref_by_src_strict = collections.Counter()
ref_files = set()
top_lost = collections.Counter()
for k, (rel, inf) in van.items():
    if k in overridden:
        continue
    src = category(rel)
    hit = False
    for tok, c in inf.alltok.items():
        if tok in lost_all:
            ref_by_src[src] += c
            ref_by_lostcat[lost_cat[tok]] += c
            top_lost[tok] += c
            hit = True
            if tok in lost_strict:
                ref_by_src_strict[src] += c
    if hit:
        ref_files.add(rel)

print("\n===== B. MOD の同名上書きで消える，バニラ1.20.2 の定義 =====")
print(f"消える定義（ID）: {len(lost_all)} 個（厳しめの数え方では {len(lost_strict)} 個）")
print("カテゴリ別（消える定義の数）:")
for cat, s in sorted(lost_loose.items(), key=lambda x: -len(x[1]))[:25]:
    print(f"  {len(s):6d}  {cat}")
print(f"それを参照している『MOD が上書きしていないバニラのファイル』: {len(ref_files)} 本，延べ {sum(ref_by_src.values())} 箇所（厳しめ {sum(ref_by_src_strict.values())} 箇所）")
print("参照元フォルダ別（延べ箇所）:")
for src, c in ref_by_src.most_common(20):
    print(f"  {c:6d}  {src}")
print("消えた定義の元カテゴリ別（延べ参照箇所）:")
for cat, c in ref_by_lostcat.most_common(15):
    print(f"  {c:6d}  {cat}")
print("よく参照される『消える定義』上位 40:")
for tok, c in top_lost.most_common(40):
    print(f"  {c:5d}  {tok}   <- {lost_cat[tok]}")
with open(os.path.join(out_dir, "B_lost_definitions.tsv"), "w", encoding="utf-8") as f:
    f.write("id\tlost_from\trefs_in_untouched_vanilla\tstrict\n")
    for d in sorted(lost_all, key=lambda d: -top_lost[d]):
        f.write(f"{d}\t{lost_cat[d]}\t{top_lost[d]}\t{int(d in lost_strict)}\n")

# ---------- C ----------
world_known = world_defs | world_lhs
bad = collections.Counter()
bad_by_key = collections.Counter()
bad_by_cat = collections.Counter()
total_refs = 0
for k, (rel, inf) in mod.items():
    for rk, val in inf.refs:
        total_refs += 1
        if looks_like_noise(val) or val in world_known:
            continue
        bad[(rk, val)] += 1
        bad_by_key[rk] += 1
        bad_by_cat[category(rel)] += 1
print("\n===== C. MOD の単純参照で，適用後の世界に定義が見つからないもの =====")
print(f"調べた参照: {total_refs} 箇所 / 定義が見つからない: {sum(bad.values())} 箇所（{len(bad)} 種類）")
print("参照の種類別:", ", ".join(f"{k}={c}" for k, c in bad_by_key.most_common(12)))
print("フォルダ別:", ", ".join(f"{k}={c}" for k, c in bad_by_cat.most_common(10)))
print("上位 40:")
for (rk, val), c in bad.most_common(40):
    print(f"  {c:5d}  {rk} = {val}")
with open(os.path.join(out_dir, "C_unresolved_refs.tsv"), "w", encoding="utf-8") as f:
    f.write("ref_key\tvalue\tcount\n")
    for (rk, val), c in bad.most_common():
        f.write(f"{rk}\t{val}\t{c}\n")

# ---------- D ----------
dlc = collections.Counter()
for k, (_rel, inf) in mod.items():
    dlc.update(inf.dlc)
vdlc = collections.Counter()
for k, (_rel, inf) in van.items():
    vdlc.update(inf.dlc)
print("\n===== D. has_dlc の値（MOD 内の出現数 / バニラ1.20.2 での出現数） =====")
for name, c in dlc.most_common():
    print(f"  {c:5d} / {vdlc.get(name, 0):5d}  {name}")

boms = [rel for k, (rel, inf) in mod.items() if inf.bom]
print(f"\n===== E. UTF-8 BOM つきの MOD スクリプト（common/events/history の .txt）: {len(boms)} 本 =====")
for rel in boms[:30]:
    print("  " + rel)
