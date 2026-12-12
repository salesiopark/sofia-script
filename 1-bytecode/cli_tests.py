"""Regression checks for compilation, the launcher, and overlapping Python runs."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import run as compiler
from sofia import run_big_stack

ROOT = Path(__file__).resolve().parents[1]


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='sofia cli ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.main = self.root / 'main.sf'
        self.main.write_text('import util\nprint(util.x)\n', encoding='utf-8')
        self.util = self.root / 'util.sf'
        self.util.write_text('let x = 42\n', encoding='utf-8')

    def launch(self, *args):
        return subprocess.run([sys.executable, ROOT / 'sofia.py', *args], cwd=self.root,
                              capture_output=True, encoding='utf-8', timeout=20)

    def test_source_and_import_alias(self):
        for source in (self.main, self.util):
            before = source.read_bytes()
            result = self.launch('--save', source, self.main)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(source.read_bytes(), before)
        alias = self.root / 'alias.sfc'
        try:
            os.link(self.util, alias)
        except OSError as e:
            self.skipTest(str(e))
        result = self.launch('--save', alias, self.main)
        self.assertIn('cannot overwrite source file util.sf', result.stderr)
        self.assertTrue(os.path.samefile(alias, self.util))

    def test_failed_replace_keeps_previous_file(self):
        output = self.root / 'out.sfc'
        output.write_bytes(b'previous')
        before = set(self.root.iterdir())
        with patch.object(os, 'replace', side_effect=PermissionError('busy')):
            with self.assertRaises(PermissionError):
                compiler.write_program(output, b'new', [])
        self.assertEqual(output.read_bytes(), b'previous')
        self.assertEqual(set(self.root.iterdir()), before)

    def test_save_and_reload(self):
        output = self.root / 'out.sfc'
        output.write_bytes(b'previous')
        result = self.launch('--save', output, self.main)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.launch('--bytecode', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '42')

    def test_missing_source(self):
        for options in ([], ['--ast'], ['--bytecode'], ['--save', 'out.sfc']):
            result = self.launch(*options, 'missing.sf')
            self.assertEqual(result.returncode, 2)
            self.assertIn('no such file: missing.sf', result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_output_names(self):
        import runpy
        sfc_path = runpy.run_path(str(ROOT / 'sofia.py'))['sfc_path']
        files = ['game/battle.sf', 'game.battle.sf', 'game%2Ebattle.sf']
        paths = [sfc_path(self.root / name, self.root) for name in files]
        self.assertEqual(len(set(paths)), 3)
        self.assertEqual(Path(paths[0]).name, 'game.battle.sfc')


class StackTests(unittest.TestCase):
    def test_overlapping_runs_restore_settings(self):
        limit, size = sys.getrecursionlimit(), threading.stack_size()
        first, second, release = threading.Event(), threading.Event(), threading.Event()

        def one():
            first.set()
            second.wait(10)

        def two():
            second.set()
            release.wait(10)

        a = threading.Thread(target=run_big_stack, args=(one,))
        b = threading.Thread(target=run_big_stack, args=(two,))
        a.start()
        self.assertTrue(first.wait(10))
        b.start()
        try:
            self.assertTrue(second.wait(10))
            a.join(10)
            self.assertFalse(a.is_alive())
            self.assertGreaterEqual(sys.getrecursionlimit(), 200000)
        finally:
            release.set()
            b.join(10)
        self.assertFalse(b.is_alive())
        self.assertEqual(sys.getrecursionlimit(), limit)
        self.assertEqual(threading.stack_size(), size)


if __name__ == '__main__':
    unittest.main()
