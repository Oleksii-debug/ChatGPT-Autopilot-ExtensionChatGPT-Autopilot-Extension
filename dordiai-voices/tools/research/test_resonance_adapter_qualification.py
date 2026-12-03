"""Bounded source contracts, not native/model acceptance."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

PATH = Path(__file__).resolve().with_name("resonance_adapter_qualification.py")
spec = importlib.util.spec_from_file_location("resonance_owned_adapter_contract", PATH)
q = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = q
spec.loader.exec_module(q)


def released():
    pin = dict(binary_source_commit=q.BINARY_SOURCE, repository=q.REPOSITORY,
               core=dict(name=q.ASSET_NAME, sha256=q.ASSET_SHA256, size_bytes=q.ASSET_BYTES))
    return dict(id=q.RELEASE, draft=True, published_at=None,
                body="<!-- dordiai-engineering-backup-v1 -->\n" + json.dumps(pin),
                assets=[dict(id=q.ASSET, name=q.ASSET_NAME, state="uploaded",
                             size=q.ASSET_BYTES, digest="sha256:" + q.ASSET_SHA256)])


class SourceContracts(unittest.TestCase):
    def test_exact_existing_draft_input_is_admitted(self):
        self.assertEqual(q.admit_release(released())["id"], q.ASSET)

    def test_published_or_changed_asset_is_refused(self):
        for field, value in (("draft", False), ("published_at", "unreviewed")):
            document = released()
            document[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                q.admit_release(document)
        document = released()
        document["assets"][0]["digest"] = "sha256:" + "0" * 64
        with self.assertRaises(ValueError):
            q.admit_release(document)

    def test_other_binary_source_is_refused(self):
        document = released()
        document["body"] = document["body"].replace(q.BINARY_SOURCE, "0" * 40)
        with self.assertRaises(ValueError):
            q.admit_release(document)

    def test_download_location_cannot_receive_arbitrary_token_redirects(self):
        self.assertEqual(q.signed_location("https://release-assets.githubusercontent.com/owned?sig=short").hostname,
                         "release-assets.githubusercontent.com")
        for value in ("http://release-assets.githubusercontent.com/x",
                      "https://api.github.com/x", "https://example.invalid/x",
                      "https://name:token@release-assets.githubusercontent.com/x",
                      "https://release-assets.githubusercontent.com:444/x"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                q.signed_location(value)

    def test_signed_asset_request_does_not_inherit_api_credentials(self):
        payload = b"synthetic transport contract"
        requests = []
        class Response:
            def __init__(self, status):
                self.status = status
                self.body = io.BytesIO(payload if status == 200 else b"")
            def getheader(self, name, default=None):
                return {"Location": "https://release-assets.githubusercontent.com/owned?sig=short",
                        "Content-Length": str(len(payload))}.get(name, default)
            def close(self):
                pass
            def read(self, amount):
                return self.body.read(amount)
        class Connection:
            def __init__(self, host, timeout):
                self.host = host
            def request(self, method, path, headers):
                requests.append((self.host, method, path, headers))
            def getresponse(self):
                return Response(302 if self.host == "api.github.com" else 200)
            def close(self):
                pass
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "input"
            with patch.object(q.http.client, "HTTPSConnection", Connection), \
                 patch.object(q, "ASSET_BYTES", len(payload)), \
                 patch.object(q, "ASSET_SHA256", hashlib.sha256(payload).hexdigest()):
                q.download(destination, "synthetic-private-token")
            self.assertEqual(destination.read_bytes(), payload)
        self.assertEqual(requests[0][3]["Authorization"], "Bearer synthetic-private-token")
        self.assertNotIn("Authorization", requests[1][3])
        self.assertNotIn("synthetic-private-token", repr(requests[1]))

    def test_input_http_diagnostic_has_only_finite_allowlisted_fields(self):
        diagnostic = q.public_http_diagnostic(q.InputHTTPError("release_metadata", 404))
        self.assertEqual(diagnostic, dict(schema=1, scope="OWNED_INPUT_HTTP_STATUS",
                                         stage="release_metadata", http_status=404))
        for change in ({"message": "private synthetic diagnostic"},
                       {"stage": "https://private.invalid/token"},
                       {"http_status": True}, {"http_status": 600}, {"schema": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                q.validate_http_diagnostic(dict(diagnostic, **change))
        self.assertNotIn("404", str(q.InputHTTPError("release_metadata", 404)))

    def test_release_metadata_http_failure_never_reads_or_reports_response_body(self):
        requests = []
        class Response:
            status = 404
            def read(self, amount):
                raise AssertionError("An unsuccessful private response must not be read.")
        class Connection:
            def __init__(self, host, timeout):
                self.host = host
            def request(self, method, path, headers):
                requests.append((method, path))
            def getresponse(self):
                return Response()
            def close(self):
                pass
        with patch.object(q.http.client, "HTTPSConnection", Connection):
            with self.assertRaises(q.InputHTTPError) as raised:
                q.api("/repos/" + q.REPOSITORY + "/releases/" + str(q.RELEASE),
                      "synthetic-private-token")
        self.assertEqual(q.public_http_diagnostic(raised.exception)["http_status"], 404)
        self.assertEqual(raised.exception.stage, "release_metadata")
        self.assertEqual(requests, [("GET", "/repos/" + q.REPOSITORY + "/releases/" + str(q.RELEASE))])

    def test_failed_asset_http_retains_stage_without_token_forwarding_or_file_creation(self):
        for redirect in (False, True):
            requests = []
            class Response:
                def __init__(self, status):
                    self.status = status
                def getheader(self, name, default=None):
                    return {"Location": "https://release-assets.githubusercontent.com/owned?sig=short"}.get(name, default)
                def read(self, amount):
                    raise AssertionError("An unsuccessful private response must not be read.")
                def close(self):
                    pass
            class Connection:
                def __init__(self, host, timeout):
                    self.host = host
                def request(self, method, path, headers):
                    requests.append((self.host, method, headers))
                def getresponse(self):
                    return Response(302 if redirect and self.host == "api.github.com" else 403)
                def close(self):
                    pass
            with self.subTest(redirect=redirect), tempfile.TemporaryDirectory() as temporary:
                destination = Path(temporary) / "never-created"
                with patch.object(q.http.client, "HTTPSConnection", Connection):
                    with self.assertRaises(q.InputHTTPError) as raised:
                        q.download(destination, "synthetic-private-token")
                self.assertFalse(destination.exists())
                self.assertEqual(raised.exception.stage, "asset_storage" if redirect else "asset_api")
                self.assertEqual(raised.exception.status, 403)
                self.assertTrue(all(row[1] == "GET" for row in requests))
                if redirect:
                    self.assertNotIn("Authorization", requests[1][2])
                    self.assertNotIn("synthetic-private-token", repr(requests[1]))

    def test_failed_summary_emits_only_valid_bounded_http_diagnostic(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            result = q.initial_result("a" * 40)
            result.update(status="FAIL", phase="acquisition", error="ADMISSION")
            q.write_new(work / "aggregate.json", result)
            diagnostic = q.public_http_diagnostic(q.InputHTTPError("release_metadata", 404))
            q.write_new(work / "admission-http.json", diagnostic)
            captured = io.StringIO()
            with patch.object(sys, "stdout", captured):
                self.assertEqual(q.summarize(work), 1)
            rows = captured.getvalue().splitlines()
            self.assertEqual(len(rows), 2)
            self.assertEqual(json.loads(rows[1].split(" ", 1)[1]), diagnostic)
            (work / "admission-http.json").write_bytes(
                json.dumps(dict(diagnostic, private_message="DO_NOT_DISCLOSE")).encode("ascii"))
            captured = io.StringIO()
            with patch.object(sys, "stdout", captured):
                self.assertEqual(q.summarize(work), 1)
            self.assertNotIn("DO_NOT_DISCLOSE", captured.getvalue())
            self.assertNotIn("RESONANCE_INPUT_HTTP_STATUS", captured.getvalue())
            self.assertEqual(json.loads(captured.getvalue().split(" ", 1)[1])["error"], "INTERNAL")

    def test_public_summary_refuses_catalogue_or_diagnostic_extras(self):
        value = q.initial_result("a" * 40)
        value["catalogue"] = ["private synthetic marker"]
        with self.assertRaises(ValueError):
            q.validate_public_result(value)

    def test_public_summary_refuses_uncontrolled_error_strings(self):
        value = q.initial_result("a" * 40)
        value["error"] = "private synthetic marker"
        with self.assertRaises(ValueError):
            q.validate_public_result(value)

    def test_pass_requires_all_actual_milestones(self):
        value = q.initial_result("a" * 40)
        value.update(status="PASS", phase="complete", completed_cases=10,
                     selected_profiles=3, observed_chunks=11, installed_python_files=1,
                     runtime_files=1, worker_processes=11, minimum_frames=2400, maximum_frames=2400)
        with self.assertRaises(ValueError):
            q.validate_public_result(value)
        value.update({name: True for name in q.FLAGS})
        self.assertEqual(q.validate_public_result(value)["status"], "PASS")
        value["recovery"] = False
        with self.assertRaises(ValueError):
            q.validate_public_result(value)

    def test_numeric_counts_and_no_manual_claim_are_strict(self):
        for key, replacement in (("completed_cases", True), ("runtime_files", "private marker"),
                                 ("manual_nvda", "PASS"), ("source_commit", "0" * 40)):
            value = q.initial_result("a" * 40)
            value[key] = replacement
            with self.subTest(key=key), self.assertRaises(ValueError):
                q.validate_public_result(value)

    def test_unknown_runtime_error_is_redacted(self):
        error = RuntimeError("private synthetic voice label and path")
        self.assertEqual(q.classify(error), "RUNTIME")
        self.assertNotIn("private", q.classify(error))
        self.assertEqual(q.public_locations(error), [])

    def test_importable_first_party_binary_extra_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary)
            (package / "__init__.py").write_text("", encoding="ascii")
            q.checked_package(package)
            (package / "model_manifest.cp311-win_amd64.pyd").write_bytes(b"not executed")
            with self.assertRaises(ValueError):
                q.checked_package(package)

    def test_pcm_is_measured_without_claiming_speech_quality(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic.wav"
            with wave.open(str(path), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(24000)
                stream.writeframes(b"\1\0" * 2400)
            self.assertEqual(q.pcm_measure(path), 2400)
            with wave.open(str(path), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(24000)
                stream.writeframes(b"\0\0" * 2400)
            with self.assertRaises(ValueError):
                q.pcm_measure(path)

    def test_incomplete_process_result_cannot_be_printed_as_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            q.write_new(work / "aggregate.json", q.initial_result("a" * 40))
            captured = io.StringIO()
            with patch.object(sys, "stdout", captured):
                self.assertEqual(q.summarize(work), 1)
            value = json.loads(captured.getvalue().split(" ", 1)[1])
            self.assertEqual((value["status"], value["error"]), ("FAIL", "PROCESS_EXIT"))


    def test_negative_network_control_refuses_a_successful_connect(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "host.exe"
            image.write_bytes(b"source contract marker; never executed")
            control = dict(hostname="api.github.com", address="1.1.1.1", port=443,
                           baseline_connected=True, host_image=str(image))
            with patch.object(q.socket, "create_connection") as connect:
                with self.assertRaisesRegex(RuntimeError, "outbound connectivity"):
                    q.negative_egress(control, image)
                connect.return_value.close.assert_called_once()
            with patch.object(q.socket, "create_connection", side_effect=TimeoutError):
                q.negative_egress(control, image)
            control["address"] = "127.0.0.1"
            with patch.object(q.socket, "create_connection") as connect:
                with self.assertRaises(ValueError):
                    q.negative_egress(control, image)
                connect.assert_not_called()

    def test_cleanup_exit_failure_cannot_leave_a_pass_summary(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            result = q.initial_result("a" * 40)
            result.update(status="PASS", phase="complete", completed_cases=10,
                          selected_profiles=3, observed_chunks=11, installed_python_files=1,
                          runtime_files=1, worker_processes=11, minimum_frames=2400, maximum_frames=2400)
            result.update({name: True for name in q.FLAGS})
            q.write_new(work / "aggregate.json", result)
            q.write_new(work / "native-step-exit.json", {"exit_code": 1})
            captured = io.StringIO()
            with patch.object(sys, "stdout", captured):
                self.assertEqual(q.summarize(work), 1)
            value = json.loads(captured.getvalue().split(" ", 1)[1])
            self.assertEqual(value["status"], "FAIL")
            self.assertEqual(value["completed_cases"], 10)



class _AudioCapture(io.BytesIO):
    writeframesraw = io.BytesIO.write


def _public_pcm_stream(row, request, audio):
    pcm = q.base64.b64decode(row["pcm"], validate=True)
    if not pcm or len(pcm) % 2:
        raise ValueError("Invalid public PCM")
    if len(pcm) > 16:
        raise ValueError("Public PCM budget exceeded")
    audio.writeframesraw(pcm)
    return len(pcm)


def _different_public_stream(row, request, audio):
    pcm = q.base64.b64decode(row["pcm"], validate=True)
    audio.writeframesraw(pcm)


def _without_pcm_checkpoint():
    return None


def _duplicate_pcm_checkpoints(row, request, audio):
    pcm = q.base64.b64decode(row["pcm"], validate=True)
    audio.writeframesraw(pcm)
    audio.writeframesraw(pcm)


class PCMObservationContracts(unittest.TestCase):
    def test_counts_only_validated_pcm_before_the_unchanged_write(self):
        audio, observed = _AudioCapture(), []
        row = {"pcm": "AQACAA==", "engine": "profile", "profile": "public-profile"}
        request = {"mode": "reference", "profile": "public-profile", "language": "ru",
                   "nativeProfile": True}
        def observe(actual_row, actual_request, pcm):
            q.selected_renderer(actual_row, actual_request)
            self.assertEqual(audio.getvalue(), b"")
            self.assertIsNotNone(sys.gettrace())
            observed.append((actual_row, actual_request, pcm))
        previous = sys.gettrace()
        restore = q.install_pcm_observer(_public_pcm_stream, observe)
        try:
            self.assertEqual(_public_pcm_stream(row, request, audio), 4)
        finally:
            restore()
        self.assertIs(sys.gettrace(), previous)
        self.assertEqual(observed, [(row, request, b"\x01\x00\x02\x00")])
        self.assertEqual(audio.getvalue(), b"\x01\x00\x02\x00")

    def test_invalid_pcm_never_counts_as_an_observed_chunk(self):
        observed = []
        previous = sys.gettrace()
        restore = q.install_pcm_observer(_public_pcm_stream, lambda *args: observed.append(args))
        try:
            for raw in (b"", b"\x01", b"\x01\x00" * 9):
                with self.subTest(bytes=len(raw)), self.assertRaises(ValueError):
                    _public_pcm_stream({"pcm": q.base64.b64encode(raw).decode("ascii")},
                                       {}, _AudioCapture())
        finally:
            restore()
        self.assertFalse(observed)
        self.assertIs(sys.gettrace(), previous)

    def test_same_source_line_in_another_code_object_is_not_claimed(self):
        observed = []
        restore = q.install_pcm_observer(_public_pcm_stream, lambda *args: observed.append(args))
        try:
            audio = _AudioCapture()
            _different_public_stream({"pcm": "AQA="}, {}, audio)
            self.assertEqual(audio.getvalue(), b"\x01\x00")
        finally:
            restore()
        self.assertFalse(observed)

    def test_an_unobserved_foreign_thread_is_not_claimed(self):
        observed, written, errors = [], [], []
        restore = q.install_pcm_observer(_public_pcm_stream, lambda *args: observed.append(args))
        def run():
            try:
                audio = _AudioCapture()
                _public_pcm_stream({"pcm": "AQA="}, {}, audio)
                written.append(audio.getvalue())
            except BaseException as error:
                errors.append(error)
        thread = q.threading.Thread(target=run)
        try:
            thread.start()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
        finally:
            restore()
        self.assertFalse(errors)
        self.assertEqual(written, [b"\x01\x00"])
        self.assertFalse(observed)

    def test_missing_or_ambiguous_prewrite_checkpoint_is_refused(self):
        previous = sys.gettrace()
        for stream in (_without_pcm_checkpoint, _duplicate_pcm_checkpoints):
            with self.subTest(stream=stream.__name__), self.assertRaisesRegex(ValueError, "checkpoint"):
                q.install_pcm_observer(stream, lambda *args: None)
            self.assertIs(sys.gettrace(), previous)

    def test_existing_thread_observer_is_not_overwritten(self):
        sentinel = object()
        with patch.object(q.sys, "gettrace", return_value=sentinel), \
                patch.object(q.sys, "settrace") as settrace:
            with self.assertRaisesRegex(ValueError, "own calling-thread observer"):
                q.install_pcm_observer(_public_pcm_stream, lambda *args: None)
            settrace.assert_not_called()

    def test_observer_failure_still_restores_the_original_trace(self):
        previous = sys.gettrace()
        def fail(*args):
            raise RuntimeError("Public observer refusal")
        restore = q.install_pcm_observer(_public_pcm_stream, fail)
        try:
            with self.assertRaisesRegex(RuntimeError, "Public observer refusal"):
                _public_pcm_stream({"pcm": "AQA="}, {}, _AudioCapture())
        finally:
            restore()
        self.assertIs(sys.gettrace(), previous)

    def test_original_renderer_profile_and_route_predicate_is_retained(self):
        for language, engine in (("uk", "baseline"), ("en", "profile"), ("ru", "profile")):
            request = dict(mode="reference", profile="public-profile", language=language,
                           nativeProfile=language in {"en", "ru"})
            with self.subTest(language=language):
                q.selected_renderer(dict(profile="public-profile", engine=engine), request)
                with self.assertRaisesRegex(RuntimeError, "different voice profile"):
                    q.selected_renderer(dict(profile="other-profile", engine=engine), request)
                wrong = "profile" if engine == "baseline" else "baseline"
                with self.assertRaisesRegex(RuntimeError, "another route"):
                    q.selected_renderer(dict(profile="public-profile", engine=wrong), request)
        native_failure = RuntimeError(
            "The selected native voice route did not produce this audio; fallback output was not accepted.")
        self.assertEqual(q.classify(native_failure), "RENDERER_ROUTE")



class WorkerDiagnosticContracts(unittest.TestCase):
    def _process(self, *, settled=True, code=1):
        from types import SimpleNamespace
        return SimpleNamespace(_carr_family_quiescent=settled, returncode=code, poll=lambda: code)

    def test_bounded_settled_tail_keeps_only_fixed_fields_and_restores_offset(self):
        private = b"PRIVATE voice, path and credential marker\n"
        suffix = (b'  File "D:\\PRIVATE\\dordiai_worker.py", line 185, in reviewed_popen\n'
                  b"PermissionError: The reviewed voice worker denied an undeclared native child operation.\n")
        payload = private * 1000 + suffix
        with tempfile.TemporaryFile("w+b") as stream:
            stream.write(payload)
            stream.seek(7)
            value = q.worker_diagnostic(self._process(), stream, "synthesis", "EXITED", 1)
            self.assertEqual(stream.tell(), 7)
        self.assertEqual(value["status"], "OBSERVED")
        self.assertEqual(value["stderr_bytes"], len(payload))
        self.assertEqual(value["tail_bytes"], q.DIAGNOSTIC_TAIL_BYTES)
        self.assertEqual(value["tail_sha256"], hashlib.sha256(payload[-q.DIAGNOSTIC_TAIL_BYTES:]).hexdigest())
        self.assertEqual(value["terminal_exception"], "PermissionError")
        self.assertEqual(value["reason"], "NATIVE_CHILD_DENIED")
        self.assertEqual(value["locations"], [dict(file="dordiai_worker.py", line=185)])
        self.assertNotIn("PRIVATE", json.dumps(value))
        self.assertEqual(q.validate_worker_diagnostic(value), value)

    def test_unsettled_family_never_reads_even_an_admitted_spool(self):
        class Unreadable:
            def fileno(self):
                raise AssertionError("The live shared stream must not be inspected")
        value = q.worker_diagnostic(self._process(settled=False, code=None), Unreadable(),
                                    "synthesis", "RUNNING", None)
        self.assertEqual(value["status"], "UNSETTLED")
        self.assertIsNone(value["stderr_bytes"])
        self.assertEqual(value["terminal_exception"], "UNOBSERVED")

    def test_unavailable_spool_is_explicit_without_leaking_the_read_error(self):
        with tempfile.TemporaryFile("w+b") as stream:
            stream.write(b"PRIVATE diagnostic")
        value = q.worker_diagnostic(self._process(), stream, "discovery", "EXITED", 1)
        self.assertEqual(value["status"], "UNAVAILABLE")
        self.assertIsNone(value["tail_sha256"])
        self.assertNotIn("PRIVATE", json.dumps(value))

    def test_exception_module_and_winerror_fields_are_closed_enumerations(self):
        cases = [
            (b"ModuleNotFoundError: No module named 'onnxruntime.backend'\n",
             "ModuleNotFoundError", "onnxruntime", None),
            (b"ModuleNotFoundError: No module named 'PRIVATE_voice_identity'\n",
             "ModuleNotFoundError", "UNRECOGNIZED", None),
            (b"OSError: [WinError 126] PRIVATE file path and message\n",
             "OSError", "NOT_FOUND_IN_TAIL", 126),
            (b"PRIVATE_Exception: PRIVATE message\n", "NOT_FOUND_IN_TAIL", "NOT_FOUND_IN_TAIL", None),
        ]
        for payload, exception, module, winerror in cases:
            with self.subTest(exception=exception, module=module), tempfile.TemporaryFile("w+b") as stream:
                stream.write(payload)
                stream.flush()
                value = q.worker_diagnostic(self._process(), stream, "synthesis", "EXITED", 1)
                self.assertEqual(value["terminal_exception"], exception)
                self.assertEqual(value["missing_module_root"], module)
                self.assertEqual(value["winerror"], winerror)
                self.assertNotIn("PRIVATE", json.dumps(value))

    def test_diagnostic_schema_refuses_arbitrary_text_types_and_unbounded_rows(self):
        with tempfile.TemporaryFile("w+b") as stream:
            value = q.worker_diagnostic(self._process(), stream, "synthesis", "EXITED", 1)
        changes = [
            {"message": "PRIVATE text"}, {"phase": "PRIVATE path"}, {"status": "PASS"},
            {"before_stop_exit": True}, {"after_stop_exit": False}, {"stderr_bytes": True},
            {"tail_bytes": q.DIAGNOSTIC_TAIL_BYTES + 1}, {"tail_sha256": "PRIVATE text"},
            {"terminal_exception": "PRIVATE_Exception"}, {"missing_module_root": "PRIVATE"},
            {"winerror": True}, {"reason": "PRIVATE message"},
            {"locations": [dict(file="PRIVATE.py", line=1)]},
            {"locations": [dict(file="dordiai_worker.py", line=True)]},
            {"before_stop_state": "RUNNING"},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                q.validate_worker_diagnostic(dict(value, **change))
        result = q.initial_result("a" * 40)
        result["worker_diagnostics"] = [value] * 33
        with self.assertRaises(ValueError):
            q.validate_public_result(result)

    def test_observer_delegates_exact_calls_and_reads_only_after_owned_stop(self):
        from types import SimpleNamespace
        process = self._process(settled=False, code=None)
        events, processes = [], []
        result = q.initial_result("a" * 40)
        result["phase"] = "synthesis"
        returned = object()
        def original_start(*args, **kwargs):
            events.append(("start", args, kwargs))
            return process
        def original_stop(item):
            events.append(("stop", item))
            item.returncode = 1
            item._carr_family_quiescent = True
            return returned
        module = SimpleNamespace(start_owned_process=original_start, _stop=original_stop)
        with tempfile.TemporaryFile("w+b") as actual:
            actual.write(b"RuntimeError: PRIVATE runtime detail\n")
            actual.flush()
            class Guarded:
                def fileno(self):
                    return actual.fileno()
                def tell(self):
                    return actual.tell()
                def seek(self, position):
                    return actual.seek(position)
                def read(self, amount):
                    self_outer.assertTrue(process._carr_family_quiescent)
                    self_outer.assertEqual(events[-1], ("stop", process))
                    return actual.read(amount)
            self_outer = self
            stream = Guarded()
            restore = q.install_worker_observer(module, result, processes)
            try:
                argv = ["public-fixture.exe", "public-argument"]
                self.assertIs(module.start_owned_process(argv, stderr=stream, cwd="public-cwd"), process)
                self.assertEqual(events[0], ("start", (argv,), dict(stderr=stream, cwd="public-cwd")))
                self.assertIs(module._stop(process), returned)
                self.assertIs(module._stop(process), returned)
                foreign = self._process(settled=False, code=None)
                foreign.poll = lambda: (_ for _ in ()).throw(AssertionError("Unregistered process inspected"))
                self.assertIs(module._stop(foreign), returned)
            finally:
                restore()
        self.assertIs(module.start_owned_process, original_start)
        self.assertIs(module._stop, original_stop)
        self.assertEqual(processes, [process])
        self.assertEqual(len(result["worker_diagnostics"]), 1)
        row = result["worker_diagnostics"][0]
        self.assertEqual(row["before_stop_state"], "RUNNING")
        self.assertIsNone(row["before_stop_exit"])
        self.assertEqual(row["after_stop_exit"], 1)
        self.assertEqual(row["status"], "OBSERVED")
        self.assertNotIn("PRIVATE", json.dumps(row))

    def test_failed_original_cleanup_is_preserved_and_live_spool_stays_unread(self):
        from types import SimpleNamespace
        process = self._process(settled=False, code=None)
        failure = RuntimeError("PRIVATE original cleanup failure")
        calls, processes = [], []
        result = q.initial_result("a" * 40)
        result["phase"] = "synthesis"
        class Unreadable:
            def fileno(self):
                raise AssertionError("The live spool was inspected")
        def original_start(*args, **kwargs):
            return process
        def original_stop(item):
            calls.append(item)
            raise failure
        module = SimpleNamespace(start_owned_process=original_start, _stop=original_stop)
        restore = q.install_worker_observer(module, result, processes)
        try:
            module.start_owned_process(["public-fixture.exe"], stderr=Unreadable())
            with self.assertRaises(RuntimeError) as caught:
                module._stop(process)
            self.assertIs(caught.exception, failure)
        finally:
            restore()
        self.assertEqual(calls, [process])
        self.assertIs(module._stop, original_stop)
        self.assertEqual(result["worker_diagnostics"][0]["status"], "UNSETTLED")
        self.assertNotIn("PRIVATE", json.dumps(result["worker_diagnostics"]))

    def test_stream_failures_have_fixed_distinct_codes_without_runtime_details(self):
        self.assertEqual(q.classify(RuntimeError("dordiai-voices closed its response stream.")),
                         "WORKER_STREAM_CLOSED")
        self.assertEqual(q.classify(RuntimeError("dordiai-voices response stream failed.")),
                         "WORKER_STREAM_FAILED")
        self.assertEqual(q.classify(RuntimeError("PRIVATE runtime detail")), "RUNTIME")

if __name__ == "__main__":
    unittest.main()
