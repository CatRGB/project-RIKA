from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rika_core.tutor_config import TutorPreference, load_custom_projects

SOURCE = Path(__file__).resolve().parents[1] / "experiments/rika_dialog/demo_projects.json"


class TutorConfigTests(unittest.TestCase):
    def test_only_basename_is_allowed(self):
        for name in ("../private.json", "/tmp/private.json", "x.txt", "", ".private.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                TutorPreference("custom", name)
        with self.assertRaises(ValueError):
            TutorPreference("demo", "notes.json")

    def test_regular_local_file_only(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            note = root / "notes.json"
            note.write_bytes(SOURCE.read_bytes())
            self.assertEqual(load_custom_projects("notes.json", root)[0].name, "Drive-Sync")
            link = root / "link.json"
            link.symlink_to(note)
            with self.assertRaises(OSError):
                load_custom_projects("link.json", root)
            broken = root / "broken.json"
            broken.write_text("{}")
            with self.assertRaises(KeyError):
                load_custom_projects("broken.json", root)
