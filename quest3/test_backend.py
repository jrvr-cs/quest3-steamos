import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backend


class BackendTest(unittest.TestCase):
    def invoke(self, arguments, load=None, answers=""):
        output = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = backend.main(arguments, output, io.StringIO(answers), load or mock.Mock())
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertTrue(all(event["protocol"] == 1 for event in events))
        return code, events

    def setup_module(self):
        setup = types.SimpleNamespace()
        setup.valve = types.SimpleNamespace(Stopped=type("Stopped", (Exception,), {}))
        setup.headset = mock.Mock(return_value=({"device": "eureka"}, ""))
        setup.STEPS = []
        setup.backup = types.SimpleNamespace(FOLDER=pathlib.Path("original"))
        setup.back_up = mock.Mock()
        setup.start = mock.Mock()
        setup.missing = mock.Mock(return_value=[])
        return setup

    def test_capabilities_has_no_backend_or_device_imports(self):
        load = mock.Mock(side_effect=AssertionError("must not import"))
        code, events = self.invoke(["capabilities"], load)
        self.assertEqual(code, 0)
        self.assertNotIn("boot", events[1]["models"]["Quest3S"]["commands"])
        self.assertEqual(events[1]["models"]["Quest3S"]["experimental"], ["backup"])
        load.assert_not_called()

    def test_cli_runs_from_an_unrelated_directory_without_tkinter(self):
        with tempfile.TemporaryDirectory() as folder:
            script = ("import runpy, sys; "
                      "sys.modules['tkinter'] = None; "
                      f"sys.argv = [{str(HERE / 'backend.py')!r}, 'capabilities']; "
                      "runpy.run_path(sys.argv[0], run_name='__main__')")
            result = subprocess.run([sys.executable, "-I", "-c", script], cwd=folder,
                                    capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1])["event"], "complete")

    def test_bad_arguments_and_unsupported_models_never_load_backend(self):
        for arguments in (["prepare"], ["boot", "--model", "Quest2"],
                          ["boot", "--model", "Quest3S"],
                          ["prepare", "--model", "Quest3S"],
                          ["download-parts", "--model", "Quest3", "--release", "../bad",
                           "--destination", "unused"]):
            with self.subTest(arguments=arguments):
                load = mock.Mock()
                code, events = self.invoke(arguments, load)
                self.assertEqual(code, 1)
                self.assertEqual(events[-1]["event"], "error")
                load.assert_not_called()

    def test_download_delegates_model_release_destination_and_progress(self):
        downloads = types.SimpleNamespace(valve=types.SimpleNamespace(save=mock.Mock()))

        def download(model, release, folder, save):
            self.assertEqual((model, release), ("Quest3S", "v1.2"))
            self.assertTrue(folder.is_absolute())
            save("https://example.invalid/kernel", folder / "kernel", checksum="digest")
            print("legacy diagnostic")

        downloads.download = download
        code, events = self.invoke(["download-parts", "--model", "Quest3S", "--release", "v1.2",
                                    "--destination", "artifacts"], lambda name: downloads)
        self.assertEqual(code, 0)
        call = downloads.valve.save.call_args
        self.assertEqual(call.kwargs["checksum"], "digest")
        self.assertIsInstance(call.kwargs["stop"], threading.Event)
        self.assertEqual(events[-1]["event"], "complete")

    def test_prepare_skips_ready_steps_and_verifies_new_outputs(self):
        setup = self.setup_module()
        ready = mock.Mock(side_effect=[False, True])
        work = mock.Mock(side_effect=lambda phone: phone.progress(1, 2))
        skip = mock.Mock()
        setup.STEPS = [("existing", "", lambda: True, skip), ("new", "", ready, work)]
        code, events = self.invoke(["prepare", "--model", "Quest3"], lambda name: setup)
        self.assertEqual(code, 0)
        skip.assert_not_called()
        work.assert_called_once()
        self.assertIn({"protocol": 1, "event": "progress", "step": "new",
                       "completed": 1, "total": 2}, events)
        setup.STEPS = [("missing", "", lambda: False, lambda phone: None)]
        code, events = self.invoke(["prepare", "--model", "Quest3"], lambda name: setup)
        self.assertEqual(code, 1)
        self.assertNotEqual(events[-1]["event"], "complete")

    def test_app_download_targets_the_setup_directory_for_each_model(self):
        import download_parts
        import setup_steps
        for model, folder in (("Quest3", setup_steps.PARTS), ("Quest3S", setup_steps.PARTS_3S)):
            with self.subTest(model=model), mock.patch.object(download_parts, "download") as download:
                code, _ = self.invoke(["download-parts", "--model", model, "--release", "v1"],
                                      lambda name: download_parts)
                self.assertEqual(code, 0)
                self.assertEqual(download.call_args.args, (model, "v1", folder))

    def test_selection_is_pinned_across_adb_and_fastboot(self):
        import probe
        with mock.patch.dict(os.environ, Q3S_SELECTED_SERIAL="chosen"):
            for state in ("device", "fastboot"):
                with mock.patch.object(probe, "ask", return_value=f"chosen {state}\n"):
                    self.assertEqual(probe.attached("tool", state), ["chosen"])
                for devices in (f"other {state}\n", f"chosen {state}\nother {state}\n"):
                    with mock.patch.object(probe, "ask", return_value=devices), self.assertRaises(ValueError):
                        probe.attached("tool", state)

    def test_stop_before_disk_connection_does_not_start_a_server(self):
        import steamos
        with mock.patch.object(steamos.serve.socket, "if_nameindex", side_effect=AssertionError):
            self.assertIsNone(steamos.serve.find(stopped=lambda: True))

    def test_confirmation_requires_matching_id_and_explicit_boolean(self):
        for response, expected in [(' {"event":"confirm","id":1,"accepted":true}\n', True),
                                   (' {"event":"confirm","id":1,"accepted":false}\n', False)]:
            protocol = backend.Protocol(io.StringIO(), io.StringIO(response))
            self.assertEqual(protocol.confirm("Restart?"), expected)
        for response in ("", "{}\n", "[]\n", "not-json\n",
                         '{"event":"confirm","id":2,"accepted":true}\n',
                         '{"event":"confirm","id":1,"accepted":"yes"}\n'):
            with self.subTest(response=response), self.assertRaises(ValueError):
                backend.Protocol(io.StringIO(), io.StringIO(response)).confirm("Restart?")

    def test_backup_narrows_model_and_restores_legacy_state(self):
        setup = self.setup_module()
        original = setup.headset
        setup.headset.return_value = ({"device": "panther"}, "")

        def backup(phone, *, destination):
            self.assertEqual(destination, pathlib.Path("destination").resolve())
            self.assertEqual(setup.headset(("eureka", "panther"))[0]["device"], "panther")
            self.assertFalse(phone.confirm("Untested 3S backup. Continue?"))

        setup.back_up.side_effect = backup
        code, events = self.invoke(["backup", "--model", "Quest3S", "--destination", "destination"],
                                   lambda name: setup,
                                   '{"event":"confirm","id":1,"accepted":false}\n')
        self.assertEqual(code, 0)
        original.assert_called_once_with(("panther",))
        self.assertIs(setup.headset, original)
        self.assertEqual(setup.backup.FOLDER, pathlib.Path("original"))
        self.assertEqual(events[-2]["event"], "confirmation")

    def test_wrong_model_is_rejected_and_state_restored_after_failure(self):
        setup = self.setup_module()
        original = setup.headset
        setup.back_up.side_effect = lambda phone, destination: setup.headset(("eureka", "panther"))
        code, events = self.invoke(["backup", "--model", "Quest3S", "--destination", "destination"],
                                   lambda name: setup)
        self.assertEqual(code, 1)
        self.assertIn("does not match", events[-1]["message"])
        self.assertIs(setup.headset, original)
        self.assertEqual(setup.backup.FOLDER, pathlib.Path("original"))

    def test_boot_preserves_confirmation_and_running_session(self):
        setup = self.setup_module()
        link = mock.Mock()

        def start(phone):
            self.assertTrue(phone.confirm("RAM boot?"))
            phone.running(link)
            raise KeyboardInterrupt

        setup.start.side_effect = start
        code, events = self.invoke(["boot", "--model", "Quest3"], lambda name: setup,
                                   '{"event":"confirm","id":1,"accepted":true}\n')
        self.assertEqual(code, 130)
        self.assertEqual(events[-1]["event"], "cancelled")
        link.shutdown.assert_called_once()

    def test_boot_does_not_start_with_missing_preparation(self):
        setup = self.setup_module()
        setup.missing.return_value = ["kernel"]
        code, events = self.invoke(["boot", "--model", "Quest3"], lambda name: setup)
        self.assertEqual(code, 1)
        setup.start.assert_not_called()

    def test_declining_legacy_confirmation_cancels_without_success(self):
        setup = self.setup_module()

        def start(phone):
            if not phone.confirm("Restart into the bootloader?"):
                raise setup.valve.Stopped
            self.fail("must not proceed after refusal")

        setup.start.side_effect = start
        code, events = self.invoke(["boot", "--model", "Quest3"], lambda name: setup,
                                   '{"event":"confirm","id":1,"accepted":false}\n')
        self.assertEqual(code, 130)
        self.assertEqual(events[-1]["event"], "cancelled")
        self.assertNotIn("complete", [event["event"] for event in events])

    def test_backend_failure_has_one_terminal_error_and_stderr_diagnostics(self):
        setup = self.setup_module()

        def start(phone):
            print("legacy diagnostic")
            raise OSError("USB connection lost")

        setup.start.side_effect = start
        code, events = self.invoke(["boot", "--model", "Quest3"], lambda name: setup)
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["message"], "USB connection lost")
        self.assertEqual([event["event"] for event in events], ["started", "error"])


if __name__ == "__main__":
    unittest.main()
