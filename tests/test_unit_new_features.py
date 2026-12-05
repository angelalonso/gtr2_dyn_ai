import json
import tempfile
import unittest
from pathlib import Path

from core_database import CurveDatabase, connect_database
from core_track_scanner import get_available_tracks, find_aiw_file_for_track
from core_track_utils import get_track_display_name
from gui_datamgmt_vehicle import VehicleClassesManager


class TestTrackDisplayNames(unittest.TestCase):
    def test_gdb_track_name_is_used(self):
        base = Path(__file__).resolve().parent.parent / "test_mocks"
        self.assertEqual(
            get_track_display_name("Estoril/3Estoril", base),
            "Estoril, 2003 FIA GT Championship Round 9",
        )

    def test_unknown_track_falls_back_to_canonical_id(self):
        base = Path(__file__).resolve().parent.parent / "test_mocks"
        self.assertEqual(get_track_display_name("Missing/Track", base), "Missing/Track")

    def test_filesystem_tracks_are_listed_and_backups_are_ignored(self):
        base = Path(__file__).resolve().parent.parent / "test_mocks"
        tracks = get_available_tracks(base, None)
        self.assertIn("Monza/3Monza", tracks)
        self.assertFalse(any("_ORIGINAL" in track.upper() for track in tracks))

    def test_nested_track_names_and_aiw_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "gtr2"
            track_dir = base / "GameData" / "Locations" / "WatkinsGlen" / "Long"
            track_dir.mkdir(parents=True)
            aiw = track_dir / "GlenLong.AIW"
            aiw.write_text("[Waypoint]\nQualRatio=1\nRaceRatio=1\n", encoding="utf-8")
            (track_dir / "GlenLong.gdb").write_text(
                'GlenLong\n{\n TrackName = Watkins Glen Long\n}\n',
                encoding="utf-8",
            )

            self.assertEqual(
                get_track_display_name("WatkinsGlen/Long/GlenLong", base),
                "Watkins Glen Long",
            )
            self.assertIn("WatkinsGlen/Long/GlenLong", get_available_tracks(base, None))
            self.assertNotIn("Long/GlenLong", get_available_tracks(base, None))
            # Legacy two-part id still resolves via the recursive fallback.
            self.assertEqual(
                get_track_display_name("Long/GlenLong", base),
                "Watkins Glen Long",
            )
            self.assertEqual(
                find_aiw_file_for_track("WatkinsGlen/Long/GlenLong", base),
                aiw,
            )
            self.assertEqual(find_aiw_file_for_track("Long/GlenLong", base), aiw)


class TestFavouriteRatios(unittest.TestCase):
    def test_set_get_replace_and_clear(self):
        with tempfile.TemporaryDirectory() as directory:
            db = CurveDatabase(str(Path(directory) / "data.db"))
            self.assertTrue(db.set_favourite_ratio("T/C", "GT", "qual", 1.25))
            self.assertEqual(db.get_favourite_ratio("T/C", "GT", "qual"), 1.25)
            self.assertTrue(db.set_favourite_ratio("T/C", "GT", "qual", 0.95))
            self.assertEqual(db.get_favourite_ratios("T/C", "GT"), {"qual": 0.95})
            self.assertTrue(db.clear_favourite_ratio("T/C", "GT", "qual"))
            self.assertIsNone(db.get_favourite_ratio("T/C", "GT", "qual"))


class TestVehicleClassMove(unittest.TestCase):
    def test_move_removes_affected_formulas(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            db_path = directory / "data.db"
            db = CurveDatabase(str(db_path))
            db.add_data_point("T/C", "A", 1.0, 100.0, "race", vehicle_name="Car")

            conn = connect_database(str(db_path))
            conn.execute(
                "INSERT INTO formulas(track, vehicle_class, a, b, session_type) "
                "VALUES ('T/C', 'A', 32, 70, 'race')"
            )
            conn.commit()
            conn.close()

            classes_file = directory / "vehicle_classes.json"
            classes_file.write_text(
                json.dumps({"A": {"classes": ["A"], "vehicles": ["Car"]}}),
                encoding="utf-8",
            )
            manager = VehicleClassesManager(classes_file)
            manager.db_path = str(db_path)
            manager.data["A"]["vehicles"] = []
            manager.data["B"] = {"classes": ["B"], "vehicles": ["Car"]}
            self.assertTrue(manager.save())

            conn = connect_database(str(db_path))
            point = conn.execute(
                "SELECT vehicle_class, vehicle_name FROM data_points"
            ).fetchone()
            formulas = conn.execute("SELECT COUNT(*) FROM formulas").fetchone()[0]
            conn.close()
            self.assertEqual(tuple(point), ("B", "Car"))
            self.assertEqual(formulas, 0)

    def test_vehicle_rename_updates_stored_name(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            db_path = directory / "data.db"
            db = CurveDatabase(str(db_path))
            db.add_data_point("T/C", "A", 1.0, 100.0, "race", vehicle_name="Old Car")

            classes_file = directory / "vehicle_classes.json"
            classes_file.write_text(
                json.dumps({"A": {"classes": ["A"], "vehicles": ["Old Car"]}}),
                encoding="utf-8",
            )
            manager = VehicleClassesManager(classes_file)
            manager.db_path = str(db_path)
            self.assertTrue(manager.update_vehicle("A", "Old Car", "New Car"))

            conn = connect_database(str(db_path))
            point = conn.execute(
                "SELECT vehicle_class, vehicle_name FROM data_points"
            ).fetchone()
            conn.close()
            self.assertEqual(tuple(point), ("A", "New Car"))


if __name__ == "__main__":
    unittest.main()
