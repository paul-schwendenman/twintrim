"""Exercise checksum reuse with real files and a private cache."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from twintrimmer import main, walk_path


class TestChecksumCache(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        self.cache = os.path.join(self.root, 'checksums.json')
        self.first = os.path.join(self.root, 'file')
        self.second = os.path.join(self.root, 'copy')
        for path in (self.first, self.second):
            with open(path, 'wb') as file:
                file.write(b'first')

    def scan(self, **kwargs):
        options = dict(cache=self.cache, hash_function='sha256',
                       skip_regex=True, recursive=False, no_action=True,
                       remove_links=False)
        options.update(kwargs)
        walk_path(self.root, **options)

    def test_omitted_action_keeps_both_files(self):
        walk_path(self.root, cache=self.cache, hash_function='sha256',
                  skip_regex=True, recursive=False)
        self.assertTrue(os.path.isfile(self.first))
        self.assertTrue(os.path.isfile(self.second))

    @unittest.skipUnless(os.name == 'posix', 'POSIX permissions')
    def test_cache_is_private(self):
        old = os.umask(0o022)
        try:
            self.scan()
            self.assertEqual(os.stat(self.cache).st_mode & 0o777, 0o600)
        finally:
            os.umask(old)

    def test_reuses_only_unchanged_files(self):
        self.scan()
        with open(self.cache) as file:
            entries = json.load(file)['twintrim']
        self.assertEqual(set(entries), {self.first, self.second})
        with patch('builtins.open', wraps=open) as opened:
            self.scan()
            self.assertFalse(any(call[0][1:] == ('rb',)
                                 for call in opened.call_args_list))
        with open(self.second, 'wb') as file:
            file.write(b'other data')
        with patch('builtins.open', wraps=open) as opened:
            self.scan()
            opened.assert_any_call(self.second, 'rb')
        with open(self.cache) as file:
            changed = json.load(file)['twintrim']
        self.assertNotEqual(entries[self.second], changed[self.second])
        os.remove(self.first)
        self.scan(hash_function='sha1')
        with open(self.cache) as file:
            saved = json.load(file)
        self.assertEqual(set(saved['twintrim']), {self.second})
        self.assertEqual(saved['algorithm'], 'sha1')

    def test_never_deletes_on_a_cached_match_alone(self):
        with open(self.second, 'wb') as file:
            file.write(b'other')
        self.scan()
        with open(self.cache) as file:
            saved = json.load(file)
        entries = saved['twintrim']
        entries[self.second][-1] = entries[self.first][-1]
        with open(self.cache, 'w') as file:
            json.dump(saved, file)
        self.scan(no_action=False)
        self.assertTrue(os.path.isfile(self.first))
        self.assertTrue(os.path.isfile(self.second))

    def test_cli_and_unrelated_file(self):
        main(['-n', '-c', '--cache', self.cache, self.root])
        self.assertTrue(os.path.isfile(self.cache))
        with open(self.cache, 'w') as file:
            file.write('{}')
        with self.assertRaises(ValueError):
            self.scan()
        with open(self.cache) as file:
            self.assertEqual(file.read(), '{}')
