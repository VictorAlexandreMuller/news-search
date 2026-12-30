"""Preferências do aplicativo desktop: tema, largura do widget e posição na tela."""
import queue
import types
import unittest
from unittest import mock

from desktop import prefs, winapi
from desktop.host import Host


class PrefsTest(unittest.TestCase):
    def test_theme(self):
        self.assertEqual(prefs.clean({})["theme"], "light")  # arquivo de versão anterior
        self.assertEqual(prefs.clean({"theme": "dark"})["theme"], "dark")
        self.assertEqual(prefs.clean({"theme": "x"})["theme"], "light")

    def test_widget_width_up_to_2000(self):
        self.assertEqual(prefs.clean({"widget": {"width": 2000}})["widget"]["width"], 2000)
        self.assertEqual(prefs.clean({"widget": {"width": 5000}})["widget"]["width"], 2000)

    def test_wide_widget_stays_on_screen(self):
        mon = {"index": 0, "work": (0, 0, 2560, 1400)}
        with mock.patch.object(winapi, "monitors", lambda: [mon]), mock.patch.object(winapi, "dpi_at", lambda x, y: 96):
            g = winapi.widget_geometry({"width": 2000, "height": 620, "x": 2100, "y": 50})
            self.assertEqual((g["x"], g["width"]), (560, 2000))
            self.assertEqual(winapi.widget_geometry({"width": 380, "x": 100, "y": 50})["x"], 100)
        mon["work"] = (0, 0, 1366, 728)
        with mock.patch.object(winapi, "monitors", lambda: [mon]), mock.patch.object(winapi, "dpi_at", lambda x, y: 96):
            g = winapi.widget_geometry({"width": 2000})
            self.assertEqual((g["x"], g["width"]), (0, 1366))

    def test_theme_change_reaches_open_widget(self):
        host = types.SimpleNamespace(sync_autostart=lambda: None, tray=None, queues={"widget": queue.Queue()})
        old, new = prefs.clean({"widget_enabled": True}), prefs.clean({"widget_enabled": True, "theme": "dark"})
        Host.apply_settings(host, old, new)
        self.assertEqual(host.queues["widget"].get_nowait(), {"cmd": "settings"})


if __name__ == "__main__":
    unittest.main()
