"""Проверить раздельное хранение полётов и совместимость со старыми ссылками на записи."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from run_storage import create_run_prefix, resolve_run_file, finalize_run_prefix


class RunStorageTests(unittest.TestCase):
    def test_folder_name_and_unique_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            one = create_run_prefix("validation", 125, runs_dir=runs, stamp="20261222-140000")
            two = create_run_prefix("validation", 125, runs_dir=runs, stamp="20261222-140000")
            self.assertEqual(one.parent.name, "validation-20261222-140000-cutoff-125s")
            self.assertNotEqual(one.parent, two.parent)
            self.assertTrue(one.parent.is_dir())
            self.assertTrue(two.parent.is_dir())

    def test_resolves_folder_and_legacy_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            prefix = create_run_prefix("validation", 100, runs_dir=runs, stamp="20261210-163716")
            source = Path(str(prefix) + "-telemetry.csv")
            source.write_text("test", encoding="utf-8")
            for key in (prefix.parent, prefix.name, prefix.parent.name, "runs/" + source.name, source):
                self.assertEqual(resolve_run_file(key, runs_dir=runs), source.resolve())

    def test_completion_removes_marker_and_preserves_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            prefix = create_run_prefix("validation", 125, runs_dir=runs, pending=True)
            self.assertTrue(prefix.parent.name.endswith("-incomplete"))
            events = Path(str(prefix) + "-events.csv")
            data = "event,detail\ntouchdown,landed\n"
            events.write_text(data, encoding="utf-8")
            complete = finalize_run_prefix(prefix, events, successful=True)
            self.assertFalse(complete.parent.name.endswith("-incomplete"))
            self.assertFalse(prefix.parent.exists())
            self.assertEqual(Path(str(complete) + "-events.csv").read_text(encoding="utf-8"), data)

    def test_abort_or_missing_touchdown_retains_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            for csv_data in ("event,detail\nabort,operator\n", "event,detail\n", "event,detail\ntouchdown,landed\nabort,error\n"):
                prefix = create_run_prefix("flight", 125, runs_dir=runs, pending=True)
                events = Path(str(prefix) + "-events.csv")
                events.write_text(csv_data, encoding="utf-8")
                self.assertEqual(finalize_run_prefix(prefix, events, successful=True), prefix)
                self.assertTrue(prefix.parent.name.endswith("-incomplete"))

    def test_unknown_recording_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = create_run_prefix("recording", None, runs_dir=Path(tmp))
            self.assertTrue(prefix.parent.name.endswith("-cutoff-unknown"))


if __name__ == "__main__":
    unittest.main()
