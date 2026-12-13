import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "projects/waveshare-2-8-dsi/screen_orientation.py"
spec = importlib.util.spec_from_file_location("screen_orientation", script)
orientation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orientation)


class ScreenOrientationTests(unittest.TestCase):
    def test_saved_angle_survives_xfce_reverting_and_login_applies_it(self):
        state = {"xfce": "90", "live": "0", "touch": "0"}
        writes = []
        def command(program, *args):
            if program == "busctl":
                return "b true"
            if program == "xfconf-query":
                if args[-1] == "/ActiveProfile":
                    return "Default"
                if "-s" in args:
                    writes.append("xfce")
                    state["xfce"] = args[-1]
                return state["xfce"]
            if program == "xrandr":
                if args == ("--query",):
                    geom = "480x640+0+0" + (" inverted" if state["live"] == "180" else "")
                    return f"DSI-1 connected {geom} (normal left inverted right x axis y axis)"
                self.assertEqual(args, ("--output", "DSI-1", "--rotate", "inverted"))
                writes.append("screen")
                state["live"] = "180"
            elif args[0] == "list-props":
                values = ", ".join(map(str, orientation.MATRICES[state["touch"]]))
                return f"\t{orientation.CTM} (134):\t{values}"
            else:
                self.assertEqual(args, ("set-prop", "--type=float", orientation.TOUCH_DEVICE,
                                        orientation.CTM, *map(str, orientation.MATRICES["180"])))
                writes.append("touch")
                state["touch"] = "180"

        with tempfile.TemporaryDirectory() as config, \
                patch.dict(orientation.os.environ, XDG_CONFIG_HOME=config), \
                patch.object(orientation, "command", side_effect=command):
            self.assertEqual(orientation.saved_angle(), "90")  # existing installation
            orientation.save_angle("180")
            self.assertEqual(orientation.preference_file().read_text(), "180\n")
            self.assertEqual(writes, [])  # Save alone does not rotate the current session
            state["xfce"] = "0"
            self.assertEqual(orientation.saved_angle(), "180")
            orientation.apply_startup()
            orientation.apply_startup()
            self.assertEqual(writes, ["xfce", "screen", "touch"])

    def test_failed_save_preserves_the_last_complete_preference(self):
        with tempfile.TemporaryDirectory() as config, \
                patch.dict(orientation.os.environ, XDG_CONFIG_HOME=config), \
                patch.object(orientation, "command", return_value="Default"):
            orientation.save_angle("270")
            with patch.object(orientation.os, "fsync", side_effect=OSError("disk error")), \
                    self.assertRaises(OSError):
                orientation.save_angle("180")
            self.assertEqual(orientation.saved_angle(), "270")
            self.assertEqual(list(Path(config).iterdir()), [orientation.preference_file()])

    def test_apply_and_save_verifies_touch_before_writing_preference(self):
        writes = []

        def command(*args):
            if args[0] == "xfconf-query":
                return "Default"
            writes.append(args)

        def sync_touch(angle):
            self.assertFalse(orientation.preference_file().exists())
            writes.append(("touch", angle))

        with tempfile.TemporaryDirectory() as config, \
                patch.dict(orientation.os.environ, XDG_CONFIG_HOME=config), \
                patch.object(orientation, "current_angle", return_value="180"), \
                patch.object(orientation, "command", side_effect=command), \
                patch.object(orientation, "sync_touch", side_effect=sync_touch):
            orientation.apply_and_save("90")
            self.assertEqual(orientation.saved_angle(), "90")
        self.assertEqual(writes, [
            ("xrandr", "--output", "DSI-1", "--rotate", "left"),
            ("touch", "90"),
        ])

    def test_apply_and_save_restores_previous_rotation_if_touch_fails(self):
        with tempfile.TemporaryDirectory() as config, \
                patch.dict(orientation.os.environ, XDG_CONFIG_HOME=config), \
                patch.object(orientation, "current_angle", side_effect=["180", "90"]), \
                patch.object(orientation, "command", return_value="Default") as command, \
                patch.object(orientation, "sync_touch",
                             side_effect=[RuntimeError("touch unavailable"), None]) as touch:
            orientation.save_angle("270")
            with self.assertRaisesRegex(RuntimeError, "touch unavailable"):
                orientation.apply_and_save("90")
            self.assertEqual(orientation.saved_angle(), "270")
            self.assertEqual([c.args for c in command.call_args_list if c.args[0] == "xrandr"], [
                ("xrandr", "--output", "DSI-1", "--rotate", "left"),
                ("xrandr", "--output", "DSI-1", "--rotate", "inverted"),
            ])
            self.assertEqual([c.args for c in touch.call_args_list], [("90",), ("180",)])

    def test_apply_and_save_restores_preference_after_late_disk_error(self):
        with tempfile.TemporaryDirectory() as config, \
                patch.dict(orientation.os.environ, XDG_CONFIG_HOME=config), \
                patch.object(orientation, "current_angle", side_effect=["180", "90"]), \
                patch.object(orientation, "command", return_value="Default"), \
                patch.object(orientation, "apply_session_angle") as apply:
            orientation.save_angle("270")
            with patch.object(orientation.os, "fsync",
                              side_effect=[None, OSError("directory flush"), None, None]), \
                    self.assertRaisesRegex(OSError, "directory flush"):
                orientation.apply_and_save("90")
            self.assertEqual(orientation.saved_angle(), "270")
            self.assertEqual([c.args for c in apply.call_args_list], [("90", "180"), ("180", "90")])

    def test_xrandr_current_orientation_and_touch_mapping(self):
        # Expected desktop positions of the 90°-calibrated top-left and
        # top-right touch points, for the four physical panel orientations.
        layouts = {
            "0": ("480x640+0+0", ((0, 1), (0, 0))),
            "90": ("640x480+0+0 left", ((0, 0), (1, 0))),
            "180": ("480x640+0+0 inverted", ((1, 0), (1, 1))),
            "270": ("640x480+0+0 right", ((1, 1), (0, 1))),
        }
        for angle, (geometry, expected) in layouts.items():
            with self.subTest(angle=angle):
                outputs = f"DSI-1 connected primary {geometry} (normal left inverted right x axis y axis)"
                self.assertTrue(orientation.panel_ready(outputs, angle))
                for other in layouts.keys() - {angle}:
                    self.assertFalse(orientation.panel_ready(outputs, other))
                self.assertFalse(orientation.panel_ready(outputs + "\nHDMI-1 connected 640x480+640+0", angle))
                a, b, c, d, e, f, *_ = orientation.MATRICES[angle]
                self.assertEqual(((c, f), (a + c, d + f)), expected)
                self.assertEqual((a * .5 + b * .5 + c, d * .5 + e * .5 + f), (.5, .5))

    def test_login_waits_for_rotation_then_sets_and_reads_only_touch_device(self):
        state = {"angle": "90"}
        outputs = iter(["480x640+0+0", "640x480+0+0 right"])
        def command(program, action, *args):
            if action == "--query":
                return f"DSI-1 connected {next(outputs)} (normal left inverted right)"
            if action == "list-props":
                self.assertEqual(args, (orientation.TOUCH_DEVICE,))
                values = ", ".join(map(str, orientation.MATRICES[state["angle"]]))
                return f"\t{orientation.CTM} (134):\t{values}"
            self.assertEqual(action, "set-prop")
            self.assertEqual(args[:3], ("--type=float", orientation.TOUCH_DEVICE, orientation.CTM))
            self.assertEqual(tuple(map(int, args[3:])), orientation.MATRICES["270"])
            state["angle"] = "270"

        with patch.object(orientation, "command", side_effect=command) as calls, \
                patch.object(orientation.time, "sleep"):
            orientation.sync_touch("270")
        self.assertEqual([call.args[1] for call in calls.call_args_list],
                         ["--query", "--query", "list-props", "set-prop", "list-props"])
