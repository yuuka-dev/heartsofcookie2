# -*- coding: utf-8 -*-
"""国家方針ツリーごとの対象国 (country ブロックの tag / original_tag) を一覧する．読み取り専用．

コメントは外してから読む．MOD のツリーと，基準より後に増えたバニラのツリーとで，同じ国に重なるものを出す．
使い方: python -I tools/focus_tree_tags.py <MOD> <BASE> <THEIRS>
"""
import os
import re
import sys

mod, base, theirs = sys.argv[1:4]
TOK = re.compile(r'"[^"\n]*"|[{}]|[<>=!]+|[^\s{}=<>!"]+')


def strip_comment(line):
    inq = False
    for i, ch in enumerate(line):
        if ch == '"':
            inq = not inq
        elif ch == '#' and not inq:
            return line[:i]
    return line


def toks(path):
    with open(path, 'rb') as f:
        text = f.read().decode('utf-8', 'replace').lstrip('\ufeff')
    out = []
    for ln in text.splitlines():
        out.extend(TOK.findall(strip_comment(ln)))
    return out


def block_end(t, i):
    """t[i] が '{' のとき，対応する '}' の位置を返す．"""
    depth = 0
    while i < len(t):
        if t[i] == '{':
            depth += 1
        elif t[i] == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(t) - 1


def trees(path):
    """[(ツリー ID, 対象国の集合, default かどうか)]"""
    t = toks(path)
    res = []
    i = 0
    while i < len(t) - 2:
        if t[i] == 'focus_tree' and t[i + 1] == '=' and t[i + 2] == '{':
            end = block_end(t, i + 2)
            tid, tags, default = '', set(), False
            j = i + 3
            depth = 1
            while j < end:
                if t[j] == '{':
                    depth += 1
                elif t[j] == '}':
                    depth -= 1
                elif depth == 1 and t[j] == 'id' and t[j + 1] == '=':
                    tid = t[j + 2]
                elif depth == 1 and t[j] == 'default' and t[j + 1] == '=' and t[j + 2] == 'yes':
                    default = True
                elif depth == 1 and t[j] == 'country' and t[j + 1] == '=' and t[j + 2] == '{':
                    cend = block_end(t, j + 2)
                    for k in range(j + 3, cend):
                        if t[k] in ('tag', 'original_tag') and t[k + 1] == '=':
                            tags.add(t[k + 2].strip('"'))
                    j = cend + 1
                    continue
                j += 1
            res.append((tid, tags, default))
            i = end
        i += 1
    return res


def folder(root):
    d = os.path.join(root, 'common', 'national_focus')
    return {fn.lower(): os.path.join(d, fn) for fn in os.listdir(d) if fn.lower().endswith('.txt')}


m, b, th = folder(mod), folder(base), folder(theirs)
print('== MOD のツリー (バニラに同名ファイルが無いもの) ==')
mod_tags = {}
for fn in sorted(m):
    if fn in b or fn in th:
        continue
    for tid, tags, default in trees(m[fn]):
        print(f"  {fn:22s} {tid:28s} {'(default) ' if default else ''}{' '.join(sorted(tags))}")
        for tg in tags:
            mod_tags.setdefault(tg, []).append(f'{fn}:{tid}')
print('\n== 基準より後に増えたバニラのツリー ==')
new_tags = {}
for fn in sorted(th):
    if fn in b:
        continue
    for tid, tags, default in trees(th[fn]):
        print(f"  {fn:40s} {tid:34s} {'(default) ' if default else ''}{' '.join(sorted(tags))}")
        for tg in tags:
            new_tags.setdefault(tg, []).append(f'{fn}:{tid}')
print('\n== 同じ国に MOD のツリーと新しいバニラのツリーがある ==')
for tg in sorted(set(mod_tags) & set(new_tags)):
    print(f"  {tg}: MOD [{', '.join(mod_tags[tg])}] / バニラ [{', '.join(new_tags[tg])}]")
print('\n== MOD が上書きしているバニラのツリーファイルの対象国 (空にしたものは除く) ==')
for fn in sorted(m):
    if fn not in b:
        continue
    for tid, tags, default in trees(m[fn]):
        print(f"  {fn:22s} {tid:28s} {'(default) ' if default else ''}{' '.join(sorted(tags))}")
