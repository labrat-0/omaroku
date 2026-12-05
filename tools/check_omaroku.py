#!/usr/bin/env -S python3 -I
"""Tests for OmaRoku's input checks, parsers and private storage.

  python3 -I tools/check_omaroku.py

Runs without a TV, a network or a running shell: every test works on
literals or on a throwaway HOME / runtime directory.
"""
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Sandbox:
    """A temporary HOME and XDG_RUNTIME_DIR, both owned by us and 0700."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "home"
        self.run = base / "run"
        for d in (self.home, self.run):
            d.mkdir(mode=0o700)
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.run)})
        self.env.start()
        return self

    def __exit__(self, *exc):
        self.env.stop()
        self.tmp.cleanup()


state = load("omaroku_state", "bin/state.py")
with Sandbox():
    miracast = load("omaroku_miracast", "bin/backends/miracast.py")
roku = load("omaroku_roku", "bin/controls/roku.py")


class InputChecks(unittest.TestCase):
    def test_tv_ip_only_private_ipv4(self):
        for ok in ("10.10.10.97", "192.168.1.5", "172.16.0.1", "172.31.255.254"):
            self.assertTrue(state.valid_tv_ip(ok), ok)
            self.assertTrue(roku.private_ipv4(ok), ok)
        for bad in ("8.8.8.8", "172.32.0.1", "1.2.3.4;id", "10.0.0", "10.0.0.256", "::1",
                    "10.0.0.1 ", "$(id)", "", "0x0a.0.0.1"):
            self.assertFalse(state.valid_tv_ip(bad), bad)
            self.assertFalse(roku.private_ipv4(bad), bad)

    def test_names_are_short_printable_text(self):
        self.assertEqual(state.clean_name("Living\x00 Room\x1b[31m"), "Living Room[31m")
        self.assertEqual(state.clean_name("TV‮evil​"), "TVevil")
        self.assertEqual(len(state.clean_name("x" * 500)), 64)

    def test_prefs_only_known_values(self):
        self.assertEqual(state.clean_pref("sound", "both"), "both")
        self.assertIsNone(state.clean_pref("sound", "loud"))
        self.assertIsNone(state.clean_pref("unknown", "x"))
        self.assertEqual(state.clean_pref("camera_device", "/dev/video2"), "/dev/video2")
        for bad in ("/dev/sda", "/dev/video0;id", "/dev/video", "/dev/video0/../sda"):
            self.assertIsNone(state.clean_pref("camera_device", bad), bad)

    def test_rtp_port_bounds(self):
        self.assertEqual(miracast.rtp_port_of("19000"), 19000)
        for bad in ("80", "65535", "-1", "abc", "1e4", ""):
            self.assertEqual(miracast.rtp_port_of(bad, 1028), 1028, bad)


class Discovery(unittest.TestCase):
    def avahi(self, lines):
        out = mock.Mock(stdout="\n".join(lines))
        with mock.patch.object(miracast.subprocess, "run", return_value=out):
            return miracast.discover()

    def test_keeps_valid_entries_only(self):
        good = "=;wlan0;IPv4;Roku\\032TV;_display._tcp;local;roku.local;10.10.10.97;7250;"
        public = "=;wlan0;IPv4;Evil;_display._tcp;local;x.local;8.8.8.8;7250;"
        badport = "=;wlan0;IPv4;Odd;_display._tcp;local;y.local;10.0.0.5;99999;"
        noisy = "=;wlan0;IPv4;\\027Bad\\000Name;_display._tcp;local;z.local;10.0.0.6;7250;"
        sinks = self.avahi([good, public, badport, noisy, good])
        self.assertEqual([s["ip"] for s in sinks], ["10.10.10.97", "10.0.0.6"])
        self.assertEqual(sinks[0]["name"], "Roku TV")
        self.assertEqual(sinks[1]["name"], "BadName")

    def test_caps_number_of_tvs(self):
        lines = [f"=;wlan0;IPv4;TV{i};_display._tcp;local;h.local;10.0.{i // 250}.{i % 250 + 1};7250;"
                 for i in range(100)]
        self.assertEqual(len(self.avahi(lines)), miracast.MAX_SINKS)


class Rtsp(unittest.TestCase):
    def pair(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        return miracast.Rtsp(a), b

    def test_parses_a_request(self):
        r, peer = self.pair()
        peer.sendall(b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nRequire: org.wfa.wfd1.0\r\n\r\n")
        msgs = r.read_messages()
        self.assertEqual(msgs[0]["method"], "OPTIONS")
        self.assertEqual(msgs[0]["headers"]["cseq"], "1")

    def test_body_waits_for_content_length(self):
        r, peer = self.pair()
        peer.sendall(b"RTSP/1.0 200 OK\r\nCSeq: 2\r\nContent-Length: 10\r\n\r\nabc")
        self.assertEqual(r.read_messages(), [])
        peer.sendall(b"defghij")
        self.assertEqual(r.read_messages()[0]["body"], "abcdefghij")

    def test_refuses_hostile_messages(self):
        cases = [
            b"RTSP/1.0 200 OK\r\nContent-Length: 99999999\r\n\r\n",
            b"RTSP/1.0 200 OK\r\nContent-Length: -5\r\n\r\n",
            b"RTSP/1.0 abc OK\r\n\r\n",
            b"GARBAGE\r\n\r\n",
            b"OPTIONS * RTSP/1.0\r\n" + b"X: y\r\n" * 100 + b"\r\n",
        ]
        for raw in cases:
            r, peer = self.pair()
            peer.sendall(raw)
            with self.assertRaises(ConnectionError, msg=raw[:40]):
                r.read_messages()

    def test_refuses_a_message_that_never_ends(self):
        r, peer = self.pair()
        with self.assertRaises(ConnectionError):
            for _ in range(5):
                peer.sendall(b"A" * 20000)
                r.read_messages()


class PrivateStorage(unittest.TestCase):
    def test_runtime_dir_is_private(self):
        with Sandbox() as box:
            path = state.state_dir()
            self.assertEqual(Path(path), box.run / "omaroku")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)

    def test_runtime_dir_refuses_a_symlink(self):
        with Sandbox() as box:
            (box.run / "omaroku").symlink_to(box.home)
            with self.assertRaises(state.Refused):
                state.state_dir()

    def test_runtime_base_must_not_be_shared(self):
        with Sandbox() as box:
            os.chmod(box.run, 0o777)
            with self.assertRaises(state.Refused):
                state.state_dir()

    def test_prefs_round_trip_and_mode(self):
        with Sandbox() as box:
            self.assertEqual(state.load_prefs(), {})
            state.save_prefs({"sound": "both", "sync": {"Roku": -100}})
            self.assertEqual(state.load_prefs(), {"sound": "both", "sync": {"Roku": -100}})
            f = box.home / ".local/state/omaroku/prefs.json"
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)

    def test_prefs_refuse_a_planted_symlink(self):
        with Sandbox() as box:
            d = box.home / ".local/state/omaroku"
            d.mkdir(parents=True, mode=0o700)
            target = box.home / "victim"
            target.write_text("keep me")
            (d / "prefs.json").symlink_to(target)
            with self.assertRaises(state.Refused):
                state.load_prefs()
            self.assertEqual(state.prefs_or_empty(), {})
            self.assertEqual(target.read_text(), "keep me")

    def test_prefs_drop_unknown_and_bad_values(self):
        with Sandbox() as box:
            d = box.home / ".local/state/omaroku"
            d.mkdir(parents=True, mode=0o700)
            (d / "prefs.json").write_text(json.dumps({
                "sound": "loud", "corner": "bl", "camera_device": "/dev/sda",
                "sync": {"TV‮": 5000, "Ok": "x"}, "evil": "$(id)"}))
            self.assertEqual(state.load_prefs(), {"corner": "bl", "sync": {"TV": 1000}})

    def test_setpref_refuses_unknown_values(self):
        with Sandbox():
            self.assertEqual(state.main(["setpref", "sound", "loud"]), 3)
            self.assertEqual(state.main(["setpref", "sound", "laptop"]), 0)
            self.assertEqual(state.load_prefs()["sound"], "laptop")


class Roku(unittest.TestCase):
    def test_refuses_public_and_oversized(self):
        with self.assertRaises(ValueError):
            roku.device_info("8.8.8.8")
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b"x" * (roku.MAX_REPLY + 1)
        with mock.patch.object(roku.urllib.request, "urlopen", return_value=reply):
            with self.assertRaises(ValueError):
                roku.device_info("10.0.0.5")


if __name__ == "__main__":
    unittest.main()
