"""Regression tests for publishing migrated configuration files."""

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ruamel.yaml import YAML

from frigate.util import config

ORIGINAL = """version: 0.15-1
mqtt:
  enabled: false
genai:
  provider: ollama
  model: llava
  prompt: describe it
cameras: {}
"""


class TestConfigMigrationWrites(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        patcher = patch.object(config, "CONFIG_DIR", directory.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = self.directory / "config.yaml"
        self.path.write_text(ORIGINAL)
        self.path.chmod(0o640)

    def test_regular_config_keeps_metadata_and_migration_steps(self):
        before = self.path.stat()
        config.migrate_frigate_config(str(self.path))

        after = self.path.stat()
        self.assertNotEqual(before.st_ino, after.st_ino)
        self.assertEqual(stat.S_IMODE(after.st_mode), 0o640)
        self.assertEqual((after.st_uid, after.st_gid), (before.st_uid, before.st_gid))
        result = YAML().load(self.path)
        self.assertEqual(result["version"], config.CURRENT_CONFIG_VERSION)
        self.assertTrue(result["detect"]["enabled"])
        self.assertEqual(result["objects"]["genai"]["prompt"], "describe it")
        self.assertEqual((self.directory / "backup_config.yaml").read_text(), ORIGINAL)

    def test_partial_serialization_failure_keeps_original(self):
        def fail_dump(yaml, data, stream):
            stream.write("partial")
            raise RuntimeError("serialization failed")

        with patch.object(YAML, "dump", fail_dump), self.assertRaises(RuntimeError):
            config.migrate_frigate_config(str(self.path))

        self.assertEqual(self.path.read_text(), ORIGINAL)
        self.assertCountEqual(
            self.directory.iterdir(), [self.path, self.directory / "backup_config.yaml"]
        )

    @unittest.skipUnless(os.environ.get("HC_BIND_CONFIG"), "requires a file bind mount")
    def test_file_bind_mount_keeps_inode_and_data(self):
        path = Path(os.environ["HC_BIND_CONFIG"])
        before = path.stat()
        config.migrate_frigate_config(str(path))

        after = path.stat()
        self.assertEqual(before.st_ino, after.st_ino)
        self.assertEqual(before.st_mode, after.st_mode)
        self.assertEqual((before.st_uid, before.st_gid), (after.st_uid, after.st_gid))
        result = YAML().load(path)
        self.assertEqual(result["version"], config.CURRENT_CONFIG_VERSION)
        self.assertEqual(result["objects"]["genai"]["prompt"], "describe it")
        self.assertEqual((self.directory / "backup_config.yaml").read_text(), ORIGINAL)
