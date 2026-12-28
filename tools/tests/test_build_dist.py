# -*- coding: utf-8 -*-
"""build_dist.py の検査．実行: python -I tools/tests/test_build_dist.py"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import build_dist as bd  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build_dist.py')


def git(repo, *args):
    subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                    '-c', 'core.autocrlf=false'] + list(args), check=True, capture_output=True)


def write(repo, rel, data=b'x\n'):
    p = os.path.join(repo, rel.replace('/', os.sep))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(data)


class Excluded(unittest.TestCase):
    def test_docs_tools_and_repo_files_are_excluded(self):
        for rel in ('docs/a.md', 'tools/x.py', 'tools/tests/t.py', 'README.md', '.gitignore', '.gitattributes'):
            self.assertTrue(bd.excluded(rel), rel)

    def test_mod_files_are_kept(self):
        for rel in ('descriptor.mod', 'thumbnail.png', 'common/ideas/a.txt', 'music/_songs.txt',
                    'common/docs/a.txt', 'toolsx/a.txt'):
            self.assertFalse(bd.excluded(rel), rel)


class ModFile(unittest.TestCase):
    def test_path_is_appended_and_newline_kept(self):
        out = bd.mod_file_text(b'name="a"\r\nsupported_version="1.20.*"', 'C:/x/y')
        self.assertTrue(out.startswith(b'name="a"\r\nsupported_version="1.20.*"\r\npath="'))
        self.assertTrue(out.endswith(b'"\r\n'))
        self.assertNotIn(b'\\', out)

    def test_existing_path_line_is_replaced(self):
        out = bd.mod_file_text(b'name="a"\npath="old"\n', 'C:/x/y')
        self.assertEqual(out.count(b'path='), 1)
        self.assertNotIn(b'old', out)


class ReleaseDescriptor(unittest.TestCase):
    def test_dev_mark_is_removed_from_name_only(self):
        src = b'version="1"\r\nname="A [1.20] DEV"\r\npicture="DEV.png"'
        self.assertEqual(bd.release_descriptor(src), b'version="1"\r\nname="A [1.20]"\r\npicture="DEV.png"')

    def test_name_without_mark_is_unchanged(self):
        src = b'name="A DEVICE"\nversion="1"\n'
        self.assertEqual(bd.release_descriptor(src), src)


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, 'repo')
        os.makedirs(self.repo)
        git(self.repo, 'init', '-q')
        write(self.repo, 'descriptor.mod', b'name="a DEV"\n')
        write(self.repo, 'common/a.txt')
        write(self.repo, 'docs/a.md')
        write(self.repo, 'tools/a.py')
        write(self.repo, 'README.md')
        write(self.repo, '.gitignore', b'music/**/*.ogg\n')
        write(self.repo, 'music/_songs.txt')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'init')
        write(self.repo, 'music/a.ogg', b'ogg')          # リポジトリには入れていない曲
        write(self.repo, 'music/sub/b.OGG', b'ogg')
        self.dest = os.path.join(self.tmp.name, 'dist')

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args):
        return subprocess.run([sys.executable, '-I', SCRIPT, self.dest, '--repo', self.repo] + list(args),
                              capture_output=True)

    def listing(self):
        res = []
        for d, _, fs in os.walk(self.dest):
            res += [os.path.relpath(os.path.join(d, f), self.dest).replace('\\', '/') for f in fs]
        return sorted(res)

    def test_copies_mod_files_and_music_only(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        self.assertEqual(self.listing(), ['common/a.txt', 'descriptor.mod', 'music/_songs.txt',
                                          'music/a.ogg', 'music/sub/b.OGG'])

    def test_descriptor_in_dist_has_no_dev_mark(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        with open(os.path.join(self.dest, 'descriptor.mod'), 'rb') as f:
            self.assertEqual(f.read(), b'name="a"\n')
        with open(os.path.join(self.repo, 'descriptor.mod'), 'rb') as f:
            self.assertEqual(f.read(), b'name="a DEV"\n')   # リポジトリの側は変えない

    def test_refuses_non_empty_destination(self):
        write(self.tmp.name, 'dist/keep.txt')
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.listing(), ['keep.txt'])

    def test_refuses_uncommitted_change(self):
        write(self.repo, 'common/a.txt', b'changed\n')
        r = self.run_script()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.dest))

    def test_refuses_destination_inside_repo(self):
        r = subprocess.run([sys.executable, '-I', SCRIPT, os.path.join(self.repo, 'out'), '--repo', self.repo],
                           capture_output=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.repo, 'out')))

    def test_writes_mod_file(self):
        mod = os.path.join(self.tmp.name, 'a.mod')
        r = self.run_script('--mod-file', mod)
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        with open(mod, 'rb') as f:
            text = f.read()
        self.assertIn(b'name="a"\n', text)
        self.assertIn(('path="%s"' % self.dest.replace('\\', '/')).encode('utf-8'), text)


if __name__ == '__main__':
    unittest.main()
