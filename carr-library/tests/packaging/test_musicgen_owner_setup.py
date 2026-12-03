"""Synthetic transactional setup contracts; no native engine/model is executed."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("_owner_musicgen_setup_tests",
                                             ROOT / "packaging/setup_musicgen.py")
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class OwnerMusicGenSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-owner-musicgen-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.kit = self.root / "kit"
        self.kit.mkdir()
        self.source = self.root / "source-assets"
        self.source.mkdir()
        self.output = self.root / "new-installation"
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.object(setup, "host", lambda kit: None))
        payload = b'{"synthetic_runtime":"never executed"}\n'
        self.patches.enter_context(patch.object(setup, "RUNTIME_LOCK_SHA", hashlib.sha256(payload).hexdigest()))
        rows = []
        self.asset_payloads = {}
        for index, old in enumerate(setup.ASSETS):
            data = ("Synthetic pinned asset %d; no inference." % index).encode()
            row = (*old[:4], len(data), hashlib.sha256(data).hexdigest())
            rows.append(row)
            self.asset_payloads[setup.asset_record(row)["path"]] = data
        self.patches.enter_context(patch.object(setup, "ASSETS", tuple(rows)))
        data = {
            "runtime/python.exe": b"synthetic interpreter; never executed",
            "runtime/python311.dll": b"synthetic library; never loaded",
            "runtime/LICENSE.txt": b"synthetic fixture notice",
            "notices/owner.txt": b"synthetic fixture provenance",
            "tools/setup_musicgen.py": Path(setup.__file__).read_bytes(),
            "source-lock.json": payload,
            "SetupMusicGen.cmd": b"synthetic command; never executed",
        }
        for name, value in data.items():
            path = self.kit / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        for name, value in self.asset_payloads.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        files = {name: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                 for name, value in data.items()}
        self.record = {
            "schema": setup.SCHEMA, "runtime_python": "runtime/python.exe",
            "runtime_python_version": "3.11.9", "audiocraft_revision": setup.AUDIOCRAFT_REVISION,
            "model_revision": setup.MODEL_REVISION, "text_encoder_revision": setup.T5_REVISION,
            "assets": [setup.asset_record(row) for row in setup.ASSETS], "files": files,
            "install_files": sorted(name for name in files if name.startswith(("runtime/", "notices/"))),
        }
        setup.write_json(self.kit / "musicgen-kit.json", self.record)
        self.before = self.snapshot(self.kit)

    @staticmethod
    def snapshot(root):
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in root.rglob("*") if path.is_file()}

    def run_setup(self, *arguments):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = setup.main(["--kit", str(self.kit), "--output", str(self.output), *arguments])
        return status, output.getvalue()

    def test_existing_assets_create_a_complete_separate_manifest_without_execution_or_network(self):
        source_before = self.snapshot(self.source)
        with patch("subprocess.Popen", side_effect=AssertionError("No native execution")), \
                patch.object(setup, "opener", side_effect=AssertionError("No network")), \
                redirect_stdout(io.StringIO()):
            report = setup.prepare(self.kit, self.output, model_source=self.source)
        self.assertEqual(report["status"], "PREPARED")
        self.assertEqual(report["inference"], "NOT_RUN")
        self.assertFalse(report["registration_changed"])
        manifest, checksum = setup.read_json(self.output / "local-model.json")
        self.assertEqual(checksum, report["manifest_sha256"])
        actual = setup.inventory(self.output, excluded=("local-model.json",))
        self.assertEqual(set(actual), set(manifest["files"]))
        for name, path in actual.items():
            self.assertEqual(setup.digest(path)[0], manifest["files"][name])
        self.assertEqual(manifest["settings"]["python"], "runtime/python.exe")
        self.assertEqual(manifest["settings"]["timeout_seconds"], 600)
        self.assertEqual(manifest["license"], "CC-BY-NC-4.0")
        self.assertTrue(manifest["license_accepted"] and manifest["trusted_weights"]
                        and manifest["personal_noncommercial"])
        self.assertEqual(self.snapshot(self.kit), self.before)
        self.assertEqual(self.snapshot(self.source), source_before)
        self.assertFalse(list(self.root.glob(".musicgen-setup-*")))

    def test_both_language_plans_never_create_outputs_or_acquire_assets(self):
        for language, phrase in (("uk", "Це лише план"), ("en", "Plan only")):
            with self.subTest(language=language), \
                    patch.object(setup, "prepare", side_effect=AssertionError("Plan must not act")), \
                    patch.object(setup, "opener", side_effect=AssertionError("Plan must not use network")):
                status, output = self.run_setup("--ui-language", language)
                self.assertEqual(status, 0)
                self.assertIn(phrase, output)
                self.assertFalse(self.output.exists())
                self.assertEqual(self.snapshot(self.kit), self.before)

    def test_interactive_blank_and_negative_responses_never_prepare(self):
        for answer in ("", "yes", "NO"):
            with self.subTest(answer=answer), patch("builtins.input", return_value=answer), \
                    patch.object(setup, "prepare", side_effect=AssertionError("Consent absent")):
                status, _ = self.run_setup("--interactive")
                self.assertEqual(status, 0)
                self.assertFalse(self.output.exists())

    def test_unattended_download_or_local_source_requires_explicit_acceptance(self):
        for arguments in (("--download",), ("--model-source", str(self.source))):
            with self.subTest(arguments=arguments), \
                    patch.object(setup, "prepare", side_effect=AssertionError("Consent absent")):
                status, output = self.run_setup(*arguments)
                self.assertEqual(status, 1)
                self.assertIn("acceptance", output)
                self.assertFalse(self.output.exists())

    def test_existing_output_is_never_modified(self):
        self.output.mkdir()
        marker = self.output / "user-data.txt"
        marker.write_bytes(b"existing owner data")
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            setup.prepare(self.kit, self.output, model_source=self.source)
        self.assertEqual(marker.read_bytes(), b"existing owner data")
        self.assertEqual(self.snapshot(self.kit), self.before)

    def test_incomplete_extra_or_modified_kit_fails_before_output_creation(self):
        selected = self.kit / "runtime/python311.dll"
        for change in ("modified", "missing", "extra"):
            with self.subTest(change=change):
                if change == "modified":
                    selected.write_bytes(b"x" * len(self.before["runtime/python311.dll"]))
                elif change == "missing":
                    selected.unlink()
                else:
                    (self.kit / "runtime/unreviewed.py").write_bytes(b"never imported")
                with self.assertRaises(ValueError), redirect_stdout(io.StringIO()):
                    setup.prepare(self.kit, self.output, model_source=self.source)
                self.assertFalse(self.output.exists())
                selected.write_bytes(self.before["runtime/python311.dll"])
                (self.kit / "runtime/unreviewed.py").unlink(missing_ok=True)

    def test_same_size_model_tampering_is_rejected_and_owned_stage_is_removed(self):
        name, data = next(iter(self.asset_payloads.items()))
        path = self.source / name
        original = path.stat()
        path.write_bytes(b"x" * len(data))
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, "Copied source changed"), redirect_stdout(io.StringIO()):
            setup.prepare(self.kit, self.output, model_source=self.source)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".musicgen-setup-*")))
        self.assertEqual(self.snapshot(self.kit), self.before)

    def test_keyboard_interrupt_during_copy_does_not_publish_partial_installation(self):
        real_copy, count = setup.copy_file, 0
        def cancelled(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise KeyboardInterrupt()
            return real_copy(*args, **kwargs)
        with patch.object(setup, "copy_file", cancelled), \
                self.assertRaises(KeyboardInterrupt), redirect_stdout(io.StringIO()):
            setup.prepare(self.kit, self.output, model_source=self.source)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".musicgen-setup-*")))
        self.assertEqual(self.snapshot(self.kit), self.before)

    def test_a_competing_destination_is_retained_and_not_overwritten(self):
        real_copy = setup.copy_file
        def changed(*args, **kwargs):
            result = real_copy(*args, **kwargs)
            if not self.output.exists():
                self.output.mkdir()
                (self.output / "user-data").write_bytes(b"concurrent owner data")
            return result
        with patch.object(setup, "copy_file", changed), \
                self.assertRaisesRegex(ValueError, "appeared"), redirect_stdout(io.StringIO()):
            setup.prepare(self.kit, self.output, model_source=self.source)
        self.assertEqual((self.output / "user-data").read_bytes(), b"concurrent owner data")
        self.assertFalse((self.output / "local-model.json").exists())
        self.assertFalse(list(self.root.glob(".musicgen-setup-*")))

    def test_kit_manifest_requires_the_exact_asset_authority_and_helper(self):
        for field in ("asset", "helper", "runtime"):
            with self.subTest(field=field):
                value = json.loads((self.kit / "musicgen-kit.json").read_bytes())
                if field == "asset":
                    value["assets"][0]["sha256"] = "0" * 64
                elif field == "helper":
                    value["files"]["tools/setup_musicgen.py"]["sha256"] = "0" * 64
                else:
                    value["runtime_python_version"] = "3.11.18"
                (self.kit / "musicgen-kit.json").write_text(json.dumps(value), encoding="utf-8")
                with self.assertRaises(ValueError):
                    setup.kit_record(self.kit)
                (self.kit / "musicgen-kit.json").write_bytes(self.before["musicgen-kit.json"])

    def test_archive_paths_and_redirect_hosts_keep_the_fixed_local_and_https_boundaries(self):
        for path in ("../escape", "/absolute", "runtime/../escape", "runtime/a:b", "runtime/NUL",
                     "runtime/name.", "runtime//missing", "runtime\\escape", "runtime/a?b"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                setup.relative(path)
        for url in ("http://huggingface.co/model", "https://example.invalid/model",
                    "https://huggingface.co@evil.invalid/model", "https://huggingface.co:8443/model"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                setup.remote_url(url)

    def test_http_size_hash_status_and_deadline_errors_never_publish_a_model(self):
        row = setup.asset_record(setup.ASSETS[0])
        original = self.asset_payloads[row["path"]]
        for error in ("short", "long", "digest", "status", "deadline"):
            with self.subTest(error=error):
                target = self.root / ("asset-" + error)
                body = original[:-1] if error == "short" else (
                    original + b"x" if error == "long" else b"x" * len(original) if error == "digest" else original)
                class Response(io.BytesIO):
                    status = 206 if error == "status" else 200
                    def geturl(self):
                        return row["url"]
                open_request = Mock(return_value=Response(body))
                with patch.object(setup, "opener", return_value=Mock(open=open_request)), \
                        patch.object(setup.shutil, "disk_usage", return_value=type("Space", (), {"free": 10**12})()), \
                        self.assertRaises(ValueError):
                    setup.download_asset(row, target, deadline=0 if error == "deadline" else float("inf"))
                self.assertFalse(target.exists())
                self.assertFalse(target.with_name(target.name + ".partial").exists())

    def test_successful_exact_public_asset_response_is_published_with_its_original_bytes(self):
        row = setup.asset_record(setup.ASSETS[0])
        original = self.asset_payloads[row["path"]]
        class Response(io.BytesIO):
            status = 200
            def geturl(self):
                return row["url"]
        target = self.root / "verified-asset"
        with patch.object(setup, "opener", return_value=Mock(open=Mock(return_value=Response(original)))), \
                patch.object(setup.shutil, "disk_usage", return_value=type("Space", (), {"free": 10**12})()):
            setup.download_asset(row, target, deadline=float("inf"))
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse(target.with_name(target.name + ".partial").exists())



class OwnerMusicGenMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-musicgen-notices-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        specification = importlib.util.spec_from_file_location(
            "_owner_musicgen_builder_metadata_tests",
            ROOT / "packaging/build_musicgen_owner_kit.py")
        self.builder = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(self.builder)

    def metadata_file(self, runtime, name, value):
        path = runtime / "Lib/site-packages" / (name + "-1.0.dist-info") / "METADATA"
        path.parent.mkdir(parents=True)
        path.write_bytes(value)
        return path

    def test_utf8_folded_license_and_repeated_license_files_round_trip_without_changing_metadata(self):
        for index, newline in enumerate(("\n", "\r\n")):
            with self.subTest(newline=repr(newline)):
                runtime = self.root / str(index) / "runtime"
                license_text = "Copyright © 2026 Автор" + newline + "  Licensed — retained verbatim."
                raw = (newline.join((
                    "Metadata-Version: 2.4", "Name: Synthetic_Notice", "Version: 1.0",
                    "License-Expression: BSD-3-Clause", "License: " + license_text,
                    "License-File: LICENSE.txt", "License-File: ліцензії/NOTICE.txt",
                    "", "Synthetic package only; never imported.", ""))).encode("utf-8")
                path = self.metadata_file(runtime, "synthetic_notice", raw)
                notices = self.builder.metadata_notices(runtime, {"synthetic-notice": "1.0"})
                destination = self.root / ("notices-" + str(index) + ".json")
                self.builder.write(destination, notices)
                actual = json.loads(destination.read_bytes())
                self.assertEqual(actual, {"synthetic-notice": {
                    "version": "1.0", "license_expression": "BSD-3-Clause",
                    "license": license_text,
                    "metadata_path": "runtime/Lib/site-packages/synthetic_notice-1.0.dist-info/METADATA",
                    "metadata_sha256": hashlib.sha256(raw).hexdigest(),
                    "declared_license_files": ["LICENSE.txt", "ліцензії/NOTICE.txt"],
                }})
                self.assertEqual(path.read_bytes(), raw)

    def test_absent_optional_notices_remain_null_and_wrong_version_still_fails(self):
        runtime = self.root / "runtime"
        raw = b"Metadata-Version: 2.1\nName: plain\nVersion: 1.0\n\n"
        path = self.metadata_file(runtime, "plain", raw)
        notices = self.builder.metadata_notices(runtime, {"plain": "1.0"})
        self.assertIsNone(notices["plain"]["license_expression"])
        self.assertIsNone(notices["plain"]["license"])
        self.assertEqual(notices["plain"]["declared_license_files"], [])
        json.dumps(notices)
        with self.assertRaisesRegex(ValueError, "Unexpected installed runtime metadata"):
            self.builder.metadata_notices(runtime, {"plain": "2.0"})
        self.assertEqual(path.read_bytes(), raw)

    def test_invalid_utf8_metadata_fails_without_replacing_the_original_notice(self):
        runtime = self.root / "runtime"
        raw = b"Metadata-Version: 2.1\nName: invalid\nVersion: 1.0\nLicense: \xff\n\n"
        path = self.metadata_file(runtime, "invalid", raw)
        with self.assertRaises(UnicodeDecodeError):
            self.builder.metadata_notices(runtime, {"invalid": "1.0"})
        self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
