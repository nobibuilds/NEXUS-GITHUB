"""Release regressions. No live account, input, game launch or power operation."""
from pathlib import Path
from types import SimpleNamespace
import unittest
import sys
from unittest.mock import patch

from actions import game_updater as games, video_player, youtube_video as yt
from gui import metrics


class Release(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows launcher")
    def test_launcher_stamp(self):
        import hashlib
        import subprocess
        root = Path(__file__).resolve().parents[1]
        ps = (root / "tools/launcher/nexus_launcher.ps1").read_text(encoding="utf-8-sig")
        function = ps[ps.index("function Get-NexusRequirementsHash"):ps.index("function Ensure-Dependencies")]
        output = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive",
            "-Command", function + "Get-NexusRequirementsHash (Join-Path $pwd 'requirements.txt')"],
            cwd=root, text=True, timeout=12)
        self.assertEqual(output.strip(), hashlib.sha256((root / "requirements.txt").read_bytes()).hexdigest().upper())

    @unittest.skipUnless(sys.platform == "win32", "Windows launcher")
    def test_running_instance_without_stamp(self):
        import subprocess
        ps = Path("tools/launcher/nexus_launcher.ps1").read_text(encoding="utf-8-sig")
        check = ps[ps.index("function Get-RunningNexus"):ps.index("function Show-Popup")]
        check += r"""
$ErrorActionPreference='Stop'
$Root='C:\Test App'
$PidFile=Join-Path $pwd 'missing-test-stamp'
$VenvPyw='C:\Test App\pythonw.exe'
$VenvPy='C:\Test App\python.exe'
function Get-CimInstance {
  [pscustomobject]@{ProcessId=$PID;ExecutablePath=$VenvPyw;CommandLine=$line}
}
$line='pythonw.exe tools\main.py'
if (Get-RunningNexus) {exit 1}
$line='"C:\Test App\pythonw.exe" -X utf8 main.py'
if ((Get-RunningNexus).Id -ne $PID) {exit 2}
"""
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",check],
                       check=True, timeout=12)

    def test_transcript_contract(self):
        # Autospec checks the API installed by the locked build.
        from youtube_transcript_api._transcripts import FetchedTranscriptSnippet
        with patch.object(yt.YouTubeTranscriptApi, "list", autospec=True) as listing:
            track = listing.return_value.find_manually_created_transcript.return_value
            track.fetch.return_value = [FetchedTranscriptSnippet("Caption", 0, 1)]
            self.assertEqual(yt._get_transcript("abcdefghijk"), "Caption")

    def test_no_false_summary(self):
        with patch.object(yt, "_get_transcript", return_value="sample") as get, patch(
                "core.gemini.call", return_value=None), patch.object(yt, "_save_summary") as save:
            result = yt.youtube_video(dict(action="summarize", url="https://youtu.be/abcdefghijk", save=True))
            get.assert_called_once_with("abcdefghijk")
            self.assertIn("failed", result)
            save.assert_not_called()
        self.assertFalse(yt._is_valid_youtube_url("https://youtube.com.example.org/"))

    def test_rejected_browser(self):
        url = "https://youtu.be/abcdefghijk"
        with patch("webbrowser.open", return_value=False), patch.object(yt,"_scrape_first_video_url",return_value=url):
            self.assertIn("failed", yt.youtube_video(dict(query="sample")))
            self.assertIn("failed", video_player._open_youtube_in_browser(url))

    def test_epic_no_game_launch(self):
        with patch.object(games, "_get_epic_games", return_value=[dict(name="game", id="abc")]), patch.object(
                games.subprocess, "Popen") as launch, patch.object(games, "is_mac", return_value=False):
            self.assertIn("manually", games._update_epic_games(Path("epic.exe"), "game"))
            launch.assert_called_once_with(["epic.exe"])

    def test_shutdown_guard(self):
        active = [dict(id="1", state=1026, name="sample")]
        for final in ([], [dict(id="1", state=4)]):
            with patch.object(games, "_get_steam_games", side_effect=[active, final, final]), patch(
                    "core.confirm.request") as ask, patch.object(games, "_system_shutdown") as power, patch(
                    "actions.game_updater.time.sleep"):
                games._watch_and_shutdown(Path("."))
                self.assertEqual(ask.call_count, int(bool(final)))
                power.assert_not_called()

    def test_missing_network(self):
        with patch.object(metrics.threading.Thread, "start"), patch.object(
                metrics.psutil, "net_io_counters", return_value=None):
            m = metrics._SysMetrics()
            self.assertEqual(m.snapshot()["cpu"], -1)
            m._slow_tick = 1
            m._update()
            self.assertGreater(m.mem, 0)
            self.assertEqual(m.net, -1)

    def test_failed_gpu_probe(self):
        lib = SimpleNamespace(nvmlDeviceGetHandleByIndex_v2=lambda *args: 1)
        with patch.object(metrics, "_nvml_lib", lib), patch.object(metrics, "_nvml_ok", True):
            self.assertEqual(metrics._nvml_gpu_windows(), -1)


if __name__ == "__main__":
    unittest.main()
