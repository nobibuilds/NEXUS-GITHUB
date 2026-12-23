"""Temporary filesystem plus registry and simulated save error regression cases."""
import errno
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from actions import notepad_document as note, operator_output
from core import saving, command_scope, outcome, save_dialog
from core.operator_plan import compile_plan
from tools import test_operator

GOAL = "Open Notepad, type 'NEXUS Operator is working' and save it as NexusTest.txt on my desktop."


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.case = test_operator.OperatorTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.desktop = self.case.path/"OneDrive - Test ü"/"Desktop"
        self.desktop.mkdir(parents=True)
        self.dest = self.desktop/"NexusTest.txt"
        self.enterContext(patch.object(saving,"known_folder",side_effect=lambda k: self.desktop if k=="desktop" else self.case.path/k))
        self.launch = self.enterContext(patch.object(note,"_launch",return_value=(("notepad.exe","fixture",31,32),42)))
        self.enterContext(patch.object(note,"editor",return_value=42))
        self.enterContext(patch.object(note,"_read",return_value="NEXUS Operator is working"))

    def run_goal(self, goal=GOAL):
        with command_scope.bind(command_scope.issue(goal,"operator")):
            tid = self.case.queue(goal)
        return self.case.finish(tid)

    def test_exact_through_registry(self):
        task = self.run_goal()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual(self.dest.read_bytes(),b"NEXUS Operator is working")
        self.launch.assert_called_once_with(self.dest)
        self.assertEqual(task["op_state"]["attempts"][0]["path"], str(self.dest))

    def test_identical_copy_reopened_without_rewrite(self):
        self.dest.write_bytes(b"NEXUS Operator is working")
        before = self.dest.stat().st_mtime_ns
        with patch.object(saving,"create_new") as create:
            result = self.run_goal()
            self.assertEqual(result["status"],"done",result)
            create.assert_not_called()
        self.assertEqual(before,self.dest.stat().st_mtime_ns)

    def test_conflict(self):
        self.dest.write_bytes(b"important")
        task = self.run_goal()
        self.assertEqual(task["status"], "failed")
        self.assertEqual(task["op_state"]["attempts"][0]["category"], "conflict")
        self.assertEqual(self.dest.read_bytes(), b"important")
        self.assertEqual(len(list(self.desktop.iterdir())),1)
        self.launch.assert_not_called()

    def test_permission_never_becomes_conflict(self):
        with patch.object(saving,"create_new",side_effect=PermissionError(errno.EACCES,"Access denied")):
            task = self.run_goal()
        row, = task["op_state"]["attempts"]
        self.assertEqual(row["category"], "permission")
        self.assertEqual(row["app"],"Notepad")
        self.assertEqual(row["failed_action"],"create_file")
        self.assertIn("Access denied",row["error"])
        self.assertFalse(row["retryable"])
        self.assertNotIn("another filename", task["error"])
        self.launch.assert_not_called()

    def test_invalid_path(self):
        for name in ["NUL.txt","invalid?.txt","../outside.txt","test.exe","test.txt:stream"]:
            result = note.execute({"objective":GOAL.replace("NexusTest.txt",name)})
            self.assertEqual(outcome.fields(result)["category"],"invalid_path",result)
        self.launch.assert_not_called()

    def test_location_before_name(self):
        raw = command_scope.note_request("Open Notepad and type Hello then save it on my desktop as Name.txt")[1]
        self.assertEqual(note.destination(raw),self.desktop/"Name.txt")
        self.assertEqual(note.destination("my desktop").parent,self.desktop)

    def test_quoted_unicode_and_extensions(self):
        for raw, expected in [('“hello there.TXT” on my desktop','hello there.TXT'),
                              ("میرے نوٹس on the Desktop","میرے نوٹس.txt"),
                              ('my desktop as report.txt','report.txt')]:
            self.assertEqual(note.destination(raw),self.desktop/expected)

    def test_gui_only_and_preferred(self):
        for raw in ["GUI only: " + GOAL,GOAL[:-1] + " using GUI only."]:
            self.assertEqual(command_scope.save_mode(raw)[1],"gui_only")
            self.assertEqual(command_scope.note_request(raw),command_scope.note_request(GOAL))
        gui = Mock(side_effect=saving.SaveError("unsupported_ui","unavailable"))
        native = Mock(return_value=1)
        with self.assertRaises(saving.SaveError):
            saving.choose_strategy("gui_only",gui,native)
        native.assert_not_called()
        self.assertEqual(saving.choose_strategy("prefer_gui",gui,native),1)
        native.assert_called_once()
        gui.side_effect = saving.SaveError("dialog","unknown popup")
        with self.assertRaises(saving.SaveError):
            saving.choose_strategy("prefer_gui",gui,native)
        native.assert_called_once()

    def test_non_notepad_redirect(self):
        goal = "create Summary.docx on my desktop: Project notes"
        self.assertEqual(compile_plan(goal)[0]["op"],"document")
        task = self.run_goal(goal)
        self.assertEqual(task["status"],"done",task)
        self.assertTrue((self.desktop/"Summary.docx").is_file())

    def test_failure_after_creation_no_retry(self):
        self.launch.side_effect = FileNotFoundError("editor not installed")
        row, = self.run_goal()["op_state"]["attempts"]
        self.assertEqual(row["status"],"unverified")
        self.assertEqual(row["category"],"launch")
        self.assertEqual(self.dest.read_bytes(),b"NEXUS Operator is working")
        self.launch.assert_called_once()

    def test_bounded_sharing_retry(self):
        exc = PermissionError("sharing violation")
        exc.winerror = 32
        with patch.object(Path,"open",side_effect=exc) as create, self.assertRaises(PermissionError):
            saving.create_new(self.dest,b"x")
        self.assertEqual(create.call_count,2)

    @unittest.skipUnless(os.name=="nt","Windows Save As transition")
    def test_transient_foreground_gap(self):
        with patch("core.screenview._foreground",return_value=("","",0,None)):
            self.assertIsNone(save_dialog._owned_dialog(("notepad.exe","",12,14)))

    def test_stale_focus_stops_before_dialog(self):
        opener = Mock()
        with self.assertRaises(saving.SaveError):
            save_dialog.save_as(("Notepad","doc",1,2),self.dest,opener,Mock())
        opener.assert_not_called()

    @unittest.skipUnless(os.name=="nt","Uses native sharing violations")
    def test_real_windows_lock(self):
        import win32file, win32con
        self.dest.write_bytes(b"NEXUS Operator is working")
        handle = win32file.CreateFile(str(self.dest),win32con.GENERIC_READ,0,None,
                                      win32con.OPEN_EXISTING,0,None)
        try:
            row, = self.run_goal()["op_state"]["attempts"]
            self.assertEqual(row["category"],"busy",row)
            self.assertEqual(row["winerror"],"32")
        finally:
            handle.Close()
