"""Tests for export_playlists.py, using stand-ins for the Plex objects."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone

import export_playlists


def fake_playlist(title, item_titles=(), with_timestamps=False, with_filenames=False):
    items = []
    for t in item_titles:
        item = SimpleNamespace(
            title=t,
            year=2000,
            type="movie",
            guid=f"plex://{t}",
            guids=[],
            duration=1
        )
        if with_filenames:
            # Simulate Plex's media/parts/file structure
            part = SimpleNamespace(file=f"/media/videos/{t}.mp4")
            media = SimpleNamespace(parts=[part])
            item.media = [media]
        items.append(item)
    
    playlist = SimpleNamespace(title=title, summary="", items=lambda: items)
    
    if with_timestamps:
        # Add datetime objects like the real Plex API returns
        now = datetime.now(timezone.utc)
        playlist.addedAt = now
        playlist.updatedAt = now
        playlist.lastViewedAt = now
        playlist.key = "/playlists/12345"
        playlist.ratingKey = "12345"
        playlist.playlistType = "video"
        playlist.composite = "/composite"
        playlist.duration = 3600000
        playlist.leafCount = 5
        playlist.userRating = 8
        playlist.thumb = "/thumb"
        playlist.smart = False
        playlist.icon = "list"
        playlist.sortAsc = True
        playlist.sortField = "duration"
    
    return playlist


class SeparateFileNameTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def export(self, *playlists):
        server = SimpleNamespace(friendlyName="Test server")
        with contextlib.redirect_stdout(io.StringIO()):
            return export_playlists.export_separate_files(playlists, server, self.folder)

    def titles_on_disk(self):
        return sorted(
            json.loads(path.read_text(encoding="utf-8"))["playlist_title"]
            for path in self.folder.iterdir()
        )

    def test_titles_that_sanitise_to_one_name_get_separate_files(self):
        written = self.export(fake_playlist("Sci/Fi", "abc"), fake_playlist("Sci:Fi", "d"))

        self.assertEqual([p.name for p in written], ["Sci_Fi.json", "Sci_Fi (2).json"])
        self.assertEqual(self.titles_on_disk(), ["Sci/Fi", "Sci:Fi"])

    def test_titles_differing_only_in_case_get_separate_files(self):
        written = self.export(fake_playlist("Kids"), fake_playlist("kids"))

        self.assertEqual(len({p.name.casefold() for p in written}), 2)
        self.assertEqual(self.titles_on_disk(), ["Kids", "kids"])

    def test_identical_titles_get_separate_files(self):
        self.export(fake_playlist("Movies"), fake_playlist("Movies"), fake_playlist("Movies"))

        self.assertEqual(
            sorted(p.name for p in self.folder.iterdir()),
            ["Movies (2).json", "Movies (3).json", "Movies.json"],
        )

    def test_blank_title_still_gets_a_name(self):
        written = self.export(fake_playlist("   "))

        self.assertEqual(written[0].name, "playlist.json")

    def test_exporting_again_overwrites_rather_than_piling_up(self):
        self.export(fake_playlist("Kids"))
        self.export(fake_playlist("Kids"))

        self.assertEqual([p.name for p in self.folder.iterdir()], ["Kids.json"])


class AllFieldsExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def export_all_fields(self, *playlists):
        server = SimpleNamespace(friendlyName="Test server")
        with contextlib.redirect_stdout(io.StringIO()):
            return export_playlists.export_separate_files(playlists, server, self.folder, all_fields=True)

    def test_all_fields_export_with_datetime_objects(self):
        """Verify that datetime objects are converted to Unix timestamps."""
        playlist = fake_playlist("Test", ("Movie1", "Movie2"), with_timestamps=True)
        written = self.export_all_fields(playlist)

        self.assertEqual(len(written), 1)
        
        # Load and verify the JSON is valid and contains expected fields
        with open(written[0], "r", encoding="utf-8") as f:
            doc = json.load(f)
        
        self.assertIn("playlist", doc)
        self.assertEqual(doc["playlist"]["title"], "Test")
        
        # Verify timestamps are now integers (Unix timestamps)
        self.assertIsInstance(doc["playlist"]["addedAt"], int)
        self.assertIsInstance(doc["playlist"]["updatedAt"], int)
        self.assertIsInstance(doc["playlist"]["lastViewedAt"], int)
        
        # Verify other all-fields attributes are present
        self.assertEqual(doc["playlist"]["key"], "/playlists/12345")
        self.assertEqual(doc["playlist"]["ratingKey"], "12345")
        self.assertEqual(doc["playlist"]["playlistType"], "video")
        self.assertEqual(doc["item_count"], 2)


class ItemFilenameExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def export(self, *playlists):
        server = SimpleNamespace(friendlyName="Test server")
        with contextlib.redirect_stdout(io.StringIO()):
            return export_playlists.export_separate_files(playlists, server, self.folder)

    def test_item_file_path_extraction(self):
        """Verify that file paths are extracted from media objects."""
        playlist = fake_playlist("Movies", ("Movie1", "Movie2"), with_filenames=True)
        written = self.export(playlist)

        self.assertEqual(len(written), 1)
        
        with open(written[0], "r", encoding="utf-8") as f:
            doc = json.load(f)
        
        # Verify file_path is extracted from the full path
        self.assertEqual(doc["items"][0]["file_path"], "/media/videos/Movie1.mp4")
        self.assertEqual(doc["items"][1]["file_path"], "/media/videos/Movie2.mp4")

    def test_item_file_path_none_when_no_media(self):
        """Verify that file_path is None when media info is not available."""
        playlist = fake_playlist("Movies", ("Movie1",), with_filenames=False)
        written = self.export(playlist)

        self.assertEqual(len(written), 1)
        
        with open(written[0], "r", encoding="utf-8") as f:
            doc = json.load(f)
        
        # Verify file_path is None when not available
        self.assertIsNone(doc["items"][0]["file_path"])


if __name__ == "__main__":
    unittest.main()
