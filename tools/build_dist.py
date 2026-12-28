# -*- coding: utf-8 -*-
"""Steam Workshop に上げるための，配布用のフォルダを作る．

リポジトリのフォルダをそのままランチャーから上げると，.git や docs まで上がってしまう．
このスクリプトは，MOD の本体だけを別のフォルダに写す．リポジトリの側は読むだけで，書くのは出力先だけ．

写すもの:
  - git が追跡しているファイルのうち，下の EXCLUDE に当たらないもの
  - music の下の曲のファイル (.ogg)．リポジトリには入れていないので，作業フォルダから写す
写さないもの (EXCLUDE):
  - docs/，tools/，README.md，.gitignore，.gitattributes
書き換えるもの:
  - descriptor.mod の name の末尾の「 DEV」(作業版の印) を外す．配布物の名前には付けない

使い方 (リポジトリのルートで):
  python -I tools/build_dist.py <出力先のフォルダ> [--mod-file <ランチャー用の .mod の出力先>]

  <出力先のフォルダ> は，無いか，空であること (中身のあるフォルダには書かない．作り直すときは，先に自分で消す)．
  --mod-file を付けると，descriptor.mod の中身に path の行を足した .mod を書く
  (HoI4 のユーザーフォルダの mod フォルダに置くと，ランチャーに出る)．

追跡しているファイルに未コミットの変更があるときは，止まる (配布物がどのコミットの中身かを言えるようにするため)．
"""
import argparse
import collections
import os
import re
import shutil
import subprocess
import sys

EXCLUDE_DIRS = ('docs/', 'tools/')
EXCLUDE_FILES = ('README.md', '.gitignore', '.gitattributes')
# リポジトリの descriptor.mod の name の末尾に付けている，作業版の印．配布物では外す．
# (ランチャーは，外側の .mod の名前を内側の descriptor.mod の名前で書き直す．
#  作業版と配布用を一覧で見分けるには，リポジトリの側の名前に印を入れておくしかない)
DEV_MARK = ' DEV'


def git(repo, *args):
    r = subprocess.run(['git', '-C', repo] + list(args), capture_output=True)
    if r.returncode != 0:
        raise SystemExit('git %s: %s' % (' '.join(args), r.stderr.decode('utf-8', 'replace').strip()))
    return r.stdout


def excluded(rel):
    """配布物に入れないパスなら True．rel は「/」区切りの相対パス．"""
    return rel in EXCLUDE_FILES or rel.startswith(EXCLUDE_DIRS)


def tracked_files(repo):
    """git が追跡しているファイルのうち，配布物に入れるもの．"""
    out = git(repo, '-c', 'core.quotepath=false', 'ls-files', '-z').decode('utf-8')
    return [p for p in out.split('\0') if p and not excluded(p)]


def music_files(repo):
    """作業フォルダの music の下の .ogg (リポジトリには入れていない)．"""
    res = []
    for d, _, fs in os.walk(os.path.join(repo, 'music')):
        for f in fs:
            if f.lower().endswith('.ogg'):
                res.append(os.path.relpath(os.path.join(d, f), repo).replace('\\', '/'))
    return sorted(res)


def release_descriptor(descriptor_bytes):
    """name の値の末尾にある作業版の印 (DEV_MARK) を外す．ほかの行と改行コードは変えない．"""
    pat = rb'(?m)^(name="[^"\r\n]*?)' + re.escape(DEV_MARK).encode('utf-8') + rb'(")'
    return re.sub(pat, rb'\1\2', descriptor_bytes, count=1)


def mod_file_text(descriptor_bytes, dest):
    """descriptor.mod の中身に，path の行を足したもの (bytes)．改行コードは descriptor.mod に合わせる．"""
    nl = b'\r\n' if b'\r\n' in descriptor_bytes else b'\n'
    lines = [x for x in descriptor_bytes.split(nl) if x.strip() and not x.startswith(b'path=')]
    lines.append(('path="%s"' % os.path.abspath(dest).replace('\\', '/')).encode('utf-8'))
    return nl.join(lines) + nl


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='配布用のフォルダを作る')
    ap.add_argument('dest')
    ap.add_argument('--mod-file')
    ap.add_argument('--repo', default='.')
    a = ap.parse_args()
    repo, dest = os.path.abspath(a.repo), os.path.abspath(a.dest)

    if os.path.commonpath([repo, dest]) == repo:
        raise SystemExit('出力先がリポジトリの中にある: ' + dest)
    if os.path.exists(dest) and os.listdir(dest):
        raise SystemExit('出力先に中身がある (書かずに止まる): ' + dest)
    dirty = git(repo, 'status', '--porcelain', '--untracked-files=no').decode('utf-8').strip()
    if dirty:
        raise SystemExit('追跡しているファイルに未コミットの変更がある:\n' + dirty)

    files = tracked_files(repo)
    music = [p for p in music_files(repo) if p not in set(files)]
    count = collections.Counter()
    size = 0
    for rel in files + music:
        src = os.path.join(repo, rel.replace('/', os.sep))
        dst = os.path.join(dest, rel.replace('/', os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if rel == 'descriptor.mod':
            with open(src, 'rb') as f, open(dst, 'wb') as g:
                g.write(release_descriptor(f.read()))
        else:
            shutil.copyfile(src, dst)
        count[rel.split('/')[0] if '/' in rel else '(ルートのファイル)'] += 1
        size += os.path.getsize(dst)

    head = git(repo, 'rev-parse', '--short', 'HEAD').decode().strip()
    print('写した: %d 本 (追跡しているファイル %d，曲のファイル %d) / %.1f MB / コミット %s'
          % (len(files) + len(music), len(files), len(music), size / 1048576, head))
    for k in sorted(count):
        print('  %6d  %s' % (count[k], k))
    print('出力先: ' + dest.replace('\\', '/'))

    if a.mod_file:
        with open(os.path.join(repo, 'descriptor.mod'), 'rb') as f:
            text = mod_file_text(release_descriptor(f.read()), dest)
        with open(a.mod_file, 'wb') as f:
            f.write(text)
        print('ランチャー用の .mod: ' + os.path.abspath(a.mod_file).replace('\\', '/'))


if __name__ == '__main__':
    main()
