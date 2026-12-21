"""Launcher dùng lại server và không khởi tạo/chấm lại DB khi cổng đã có giao diện."""
from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import Mock, patch

from fb_scraper.web import server, startup


class WebStartupTests(unittest.TestCase):
    def test_stale_server_is_recognized_and_restart_is_explained(self):
        running = {**startup.identity(), 'revision': 'previous-source'}
        with patch.object(startup, '_json', return_value=(200, running)), \
             redirect_stdout(io.StringIO()) as output:
            self.assertTrue(startup.reuse_ui(8765, False, Mock()))
        self.assertIn('mã cũ', output.getvalue())
        self.assertIn('Ctrl+C', output.getvalue())

    def test_matching_health_is_reused_and_open_runs_in_foreground(self):
        with patch.object(startup, "_json", return_value=(200, startup.identity())), \
             patch.object(server, "AppServer") as create, \
             patch("fb_scraper.storage.database.init_db") as init, \
             patch.object(server, "open_startup_tabs") as open_tabs, redirect_stdout(io.StringIO()) as output:
            server.run_cli(["--open"])
        create.assert_not_called()
        init.assert_not_called()
        open_tabs.assert_called_once_with("http://127.0.0.1:8765")
        self.assertIn("đã chạy", output.getvalue())

    def test_running_without_open_only_prints_url_and_returns(self):
        with patch.object(startup, "_json", return_value=(200, startup.identity())), \
             patch.object(server, "AppServer") as create, \
             patch.object(server, "open_startup_tabs") as open_tabs, redirect_stdout(io.StringIO()) as output:
            server.run_cli(["--port", "8766"])
        create.assert_not_called()
        open_tabs.assert_not_called()
        self.assertIn("8766", output.getvalue())

    def test_old_server_is_recognized_without_exposing_token(self):
        old = {"stats": {"posts": 94, "comments": 78, "images": 109}, "current": None,
               "history": [], "browser_ready": True, "token": "local-token-must-not-print"}
        with patch.object(startup, "_json", side_effect=[(404, {}), (200, old)]), \
             redirect_stdout(io.StringIO()) as output:
            self.assertTrue(startup.reuse_ui(8765, False, Mock()))
        self.assertNotIn(old["token"], output.getvalue())

    def test_different_app_or_workspace_is_not_reused(self):
        for result in ((200, {"app": "other"}), (200, {**startup.identity(), "workspace": "other"}),
                       (200, None), (None, None), (302, None)):
            with self.subTest(result=result), patch.object(startup, "_json", return_value=result):
                opener = Mock()
                self.assertFalse(startup.reuse_ui(8765, True, opener))
                opener.assert_not_called()
        with patch.object(startup, "_json", side_effect=[(404, None), (200, {"stats": {}})]):
            opener = Mock()
            self.assertFalse(startup.reuse_ui(8765, True, opener))
            opener.assert_not_called()

    def test_bind_race_rechecks_existing_server_without_opening_database(self):
        with patch.object(startup, "reuse_ui", side_effect=[False, True]) as reuse, \
             patch.object(server, "AppServer", side_effect=OSError(10048, "Port in use")), \
             patch("fb_scraper.storage.database.init_db") as init:
            server.run_cli(["--open"])
        self.assertEqual(reuse.call_count, 2)
        init.assert_not_called()

    def test_foreign_port_conflict_does_not_touch_database(self):
        with patch.object(startup, "reuse_ui", return_value=False), \
             patch.object(server, "AppServer", side_effect=OSError(10048, "Port in use")), \
             patch("fb_scraper.storage.database.init_db") as init, \
             patch.object(server.argparse.ArgumentParser, "exit", side_effect=SystemExit(1)) as exit_parser:
            with self.assertRaises(SystemExit):
                server.run_cli([])
        init.assert_not_called()
        self.assertIn("8765", exit_parser.call_args.args[1])

    def test_failed_database_initialization_releases_new_listener(self):
        instance = Mock(server_port=8765)
        with patch.object(startup, "reuse_ui", return_value=False), \
             patch.object(server, "AppServer", return_value=instance), \
             patch("fb_scraper.storage.database.init_db", side_effect=OSError("DB not writable")):
            with self.assertRaises(OSError):
                server.run_cli([])
        instance.server_close.assert_called_once()
        instance.manager.close.assert_called_once()
