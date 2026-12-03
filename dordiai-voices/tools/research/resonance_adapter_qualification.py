"""Read one unchanged owner draft input and exercise the actual installed adapter.

Only allowlisted aggregate results may leave this disposable runner. The input,
catalogue, audio, raw diagnostics and generated local manifest are never uploaded.
This is an owned-input integration check, not redistribution or acoustic review.
"""
from __future__ import annotations
import argparse
import base64
from contextlib import redirect_stderr, redirect_stdout
import ctypes
import hashlib
import http.client
import importlib.util
import inspect
import ipaddress
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from urllib.parse import urlsplit
import wave

REPOSITORY = "Oleksii-debug/ChatGPT-Autopilot-ExtensionChatGPT-Autopilot-Extension"
SOURCE = "79a7a49197f9400184aceb567b2a54c003c2b473"
BINARY_SOURCE = "2d70515a4c49413efcb23198491bbc675a55db0a"
RELEASE = 454633971
ASSET = 779924768
ASSET_NAME = "dordiai-voices-0.13.1-dev.13.nvda-addon"
ASSET_BYTES = 1992990314
ASSET_SHA256 = "4aed1ba48e8600dcd5f80bac9b85e5a3d7ce09b209c76a4a2873fe7b9960876d"
EXTRACTOR_BLOB = "92f0937a79e613efef087bb68ad5530ee01c70cd"
MANIFEST_NAME = "resonance-owned-input.json"
MARKER = "resonance-owned-dev13-qualification"
MAX_TEXT = 65536
PHASES = {"startup", "acquisition", "extraction", "installed_identity", "registration",
          "discovery", "synthesis", "cancellation", "recovery", "final_identity", "network_control", "complete"}
ERRORS = {"NONE", "ADMISSION", "RUNTIME", "TIMEOUT", "CANCELLED", "PROCESS_EXIT",
          "RENDERER_PROFILE", "RENDERER_ROUTE", "RENDERER_SPEAKER", "INTERNAL",
          "WORKER_STREAM_CLOSED", "WORKER_STREAM_FAILED"}
STATES = {"RUNNING", "PASS", "FAIL"}
REASONS = {
    "dordiai-voices closed its response stream.": "WORKER_STREAM_CLOSED",
    "dordiai-voices response stream failed.": "WORKER_STREAM_FAILED",
    "dordiai-voices returned an unbound or different voice profile.": "RENDERER_PROFILE",
    "dordiai-voices changed the selected renderer or fell back to another route.": "RENDERER_ROUTE",
    "The selected native voice route did not produce this audio; fallback output was not accepted.": "RENDERER_ROUTE",
    "dordiai-voices returned a different or unbound speaker profile.": "RENDERER_SPEAKER",
}
PUBLIC_FILES = {"engines.py", "dordiai_discovery.py", "dordiai_process.py",
                "model_manifest.py", "runtime_settings.py", "capture_process.py"}
COUNTS = ("completed_cases", "observed_chunks", "installed_python_files", "runtime_files",
          "selected_profiles", "minimum_frames", "maximum_frames", "worker_processes")
FLAGS = ("installed_identity", "registered_profile_reopened", "complete_runtime_identity",
         "cancellation_after_pcm", "cancelled_output_absent", "recovery", "owned_processes_settled",
         "outbound_negative_control")
TEXT = {
    "uk": "Цей локальний тест зберігає вибраний голос. Книжка залишається доступною для читання.",
    "en": "This local reading test preserves the selected voice. The book remains ready to read.",
    "ru": "Этот локальный тест сохраняет выбранный голос. Книга остаётся доступной для чтения.",
}


def require(condition, message="The exact qualification contract was not satisfied."):
    if not condition:
        raise ValueError(message)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def sha_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ordinary(path):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        info = parent.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400)
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def read_json(path, limit=MAX_TEXT):
    info = ordinary(path)
    require(info.st_size <= limit)
    raw = Path(path).read_bytes()
    require(len(raw) == info.st_size)
    def unique(rows):
        value = {}
        for key, item in rows:
            require(key not in value)
            value[key] = item
        return value
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True) + "\n").encode("ascii")
    with path.open("xb") as stream:
        stream.write(raw)


def valid_commit(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) is not None


def initial_result(workflow):
    require(valid_commit(workflow))
    return dict(schema=1, scope="ACTUAL_INSTALLED_ADAPTER_OWNED_DEV13_CORE",
                source_commit=SOURCE, workflow_commit=workflow, binary_source_commit=BINARY_SOURCE,
                input_release_id=RELEASE, input_asset_id=ASSET, input_sha256=ASSET_SHA256,
                status="RUNNING", phase="startup", error="NONE", locations=[],
                **{name: 0 for name in COUNTS}, **{name: False for name in FLAGS},
                pcm_observer="verified-installed-prewrite-trace/1", worker_diagnostics=[],
                manual_nvda="NOT_RUN", physical_audio="NOT_RUN", pronunciation="NOT_RUN",
                full_catalogue="NOT_RUN", redistribution="NOT_AUTHORIZED")


def validate_public_result(value):
    baseline = initial_result(value.get("workflow_commit") if type(value) is dict else None)
    require(type(value) is dict and set(value) == set(baseline))
    for key, expected in baseline.items():
        if key in COUNTS:
            require(type(value[key]) is int and 0 <= value[key] <= 10**10)
        elif key in FLAGS:
            require(type(value[key]) is bool)
        elif key == "status":
            require(value[key] in STATES)
        elif key == "phase":
            require(value[key] in PHASES)
        elif key == "error":
            require(value[key] in ERRORS)
        elif key == "worker_diagnostics":
            require(type(value[key]) is list and len(value[key]) <= 32)
            for row in value[key]:
                validate_worker_diagnostic(row)
        elif key == "locations":
            require(type(value[key]) is list and len(value[key]) <= 8)
            for row in value[key]:
                require(type(row) is dict and set(row) == {"file", "line"}
                        and row["file"] in PUBLIC_FILES and type(row["line"]) is int
                        and 0 < row["line"] < 100000)
        else:
            require(type(value[key]) is type(expected) and value[key] == expected)
    if value["status"] == "PASS":
        require(value["phase"] == "complete" and value["error"] == "NONE"
                and value["completed_cases"] == 10 and value["selected_profiles"] == 3
                and value["observed_chunks"] >= 11 and all(value[key] for key in FLAGS)
                and value["installed_python_files"] > 0 and value["runtime_files"] > 0
                and value["worker_processes"] >= 11
                and 2400 <= value["minimum_frames"] <= value["maximum_frames"] <= 24000 * 120)
    return value


def save_result(work, value):
    validate_public_result(value)
    temporary = work / "aggregate.new"
    write_new(temporary, value)
    os.replace(temporary, work / "aggregate.json")


def phase(work, result, name):
    require(name in PHASES)
    result["phase"] = name
    save_result(work, result)


def classify(error):
    known = REASONS.get(str(error))
    if known:
        return known
    if isinstance(error, TimeoutError):
        return "TIMEOUT"
    if isinstance(error, InterruptedError):
        return "CANCELLED"
    if isinstance(error, (ValueError, FileNotFoundError)):
        return "ADMISSION"
    if isinstance(error, (RuntimeError, OSError)):
        return "RUNTIME"
    return "INTERNAL"


def public_locations(error):
    rows = []
    for frame in traceback.extract_tb(error.__traceback__):
        path = Path(frame.filename)
        if path.name in PUBLIC_FILES and "carr_library" in path.parts:
            rows.append(dict(file=path.name, line=frame.lineno))
    return rows[-8:]


def signed_location(value):
    require(type(value) is str and len(value) <= 16384)
    parsed = urlsplit(value)
    require(parsed.scheme == "https" and parsed.hostname in {
                "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
            and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and not parsed.fragment)
    return parsed


HTTP_STAGES = frozenset({"release_metadata", "asset_api", "asset_storage",
                         "asset_redirect", "asset_length"})


class InputHTTPError(ValueError):
    def __init__(self, stage, status):
        require(stage in HTTP_STAGES and type(status) is int and 100 <= status <= 599)
        self.stage, self.status = stage, status
        super().__init__("The fixed owned-input HTTP request was not admitted.")


def require_http(status, expected, stage):
    if status != expected:
        raise InputHTTPError(stage, status)


def validate_http_diagnostic(value):
    require(type(value) is dict and set(value) == {"schema", "scope", "stage", "http_status"})
    require(type(value["schema"]) is int and value["schema"] == 1
            and value["scope"] == "OWNED_INPUT_HTTP_STATUS"
            and type(value["stage"]) is str and value["stage"] in HTTP_STAGES
            and type(value["http_status"]) is int and 100 <= value["http_status"] <= 599)
    return value


def public_http_diagnostic(error):
    require(isinstance(error, InputHTTPError))
    return validate_http_diagnostic(dict(schema=1, scope="OWNED_INPUT_HTTP_STATUS",
                                         stage=error.stage, http_status=error.status))


def api(path, token):
    require(path.startswith("/repos/" + REPOSITORY + "/") and type(token) is str and token)
    connection = http.client.HTTPSConnection("api.github.com", timeout=60)
    try:
        connection.request("GET", path, headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": MARKER})
        response = connection.getresponse()
        require_http(response.status, 200, "release_metadata")
        raw = response.read(2 * 1024**2 + 1)
        require(len(raw) <= 2 * 1024**2)
        return json.loads(raw)
    finally:
        connection.close()


def admit_release(document):
    require(type(document) is dict and document.get("id") == RELEASE
            and document.get("draft") is True and document.get("published_at") is None)
    assets = [row for row in document.get("assets", []) if row.get("id") == ASSET]
    require(len(assets) == 1)
    row = assets[0]
    require(row.get("name") == ASSET_NAME and row.get("state") == "uploaded"
            and row.get("size") == ASSET_BYTES and row.get("digest") == "sha256:" + ASSET_SHA256)
    marker = "<!-- dordiai-engineering-backup-v1 -->"
    body = document.get("body")
    require(type(body) is str and body.count(marker) == 1)
    source = json.loads(body.split(marker, 1)[1].strip())
    require(source.get("binary_source_commit") == BINARY_SOURCE
            and source.get("repository") == REPOSITORY
            and source.get("core") == dict(name=ASSET_NAME, sha256=ASSET_SHA256, size_bytes=ASSET_BYTES))
    return row


def download(destination, token):
    connection = http.client.HTTPSConnection("api.github.com", timeout=90)
    try:
        connection.request("GET", "/repos/" + REPOSITORY + "/releases/assets/" + str(ASSET),
            headers={"Authorization": "Bearer " + token, "Accept": "application/octet-stream",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": MARKER})
        response = connection.getresponse()
        stage = "asset_api"
        if response.status == 302:
            try:
                location = signed_location(response.getheader("Location", ""))
            except ValueError:
                raise InputHTTPError("asset_redirect", 302) from None
            response.close()
            connection.close()
            connection = http.client.HTTPSConnection(location.hostname, timeout=90)
            connection.request("GET", location.path + ("?" + location.query if location.query else ""),
                               headers={"User-Agent": MARKER})
            response = connection.getresponse()
            stage = "asset_storage"
        require_http(response.status, 200, stage)
        length = response.getheader("Content-Length")
        if length is not None and length != str(ASSET_BYTES):
            raise InputHTTPError("asset_length", response.status)
        count, digest, deadline = 0, hashlib.sha256(), time.monotonic() + 1200
        with destination.open("xb") as stream:
            while True:
                require(time.monotonic() < deadline)
                block = response.read(min(1024**2, ASSET_BYTES - count + 1))
                if not block:
                    break
                count += len(block)
                require(count <= ASSET_BYTES)
                digest.update(block)
                stream.write(block)
        require(count == ASSET_BYTES and digest.hexdigest() == ASSET_SHA256)
    finally:
        connection.close()


def owner_identity(owner):
    require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY)
    current = subprocess.check_output(["git", "-C", str(owner), "rev-parse", "HEAD"],
                                      text=True, timeout=20).strip()
    require(valid_commit(current) and current == os.environ.get("GITHUB_SHA"))
    return current


def owned_work(path):
    path = Path(path).absolute()
    root = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(path.parent.resolve(strict=True) == root
            and re.fullmatch("resonance-dev13-[0-9]+-[0-9]+", path.name) is not None)
    return path


def prepare(owner, work, reviewed):
    require(reviewed == ASSET_SHA256)
    workflow = owner_identity(owner)
    work = owned_work(work)
    require(not os.path.lexists(work))
    work.mkdir()
    result = initial_result(workflow)
    write_new(work / "owner.json", dict(marker=MARKER, source_commit=SOURCE, workflow_commit=workflow))
    save_result(work, result)
    try:
        phase(work, result, "acquisition")
        token = os.environ.get("GITHUB_TOKEN")
        release_path = "/repos/" + REPOSITORY + "/releases/" + str(RELEASE)
        admit_release(api(release_path, token))
        archive = work / "owned-input.nvda-addon"
        download(archive, token)
        admit_release(api(release_path, token))
        phase(work, result, "extraction")
        extractor_path = owner / "dordiai-voices/tools/research/source13_integration.py"
        raw = extractor_path.read_bytes()
        require(git_blob(raw) == EXTRACTOR_BLOB)
        namespace = {"__name__": "_exact_owned_dev13_extractor", "__file__": str(extractor_path)}
        exec(compile(raw, str(extractor_path), "exec"), namespace)
        # The unchanged upstream extractor checks every exact ZIP/manifest byte.
        private = work / "private-runtime"
        manifest = namespace["extract_release"](archive, private)
        archive.unlink()
        files = {name: row["sha256"] for name, row in manifest["files"].items()}
        files["dordiai-release.json"] = sha_file(private / "dordiai-release.json")
        require(1 <= len(files) <= 40960)
        for name in ("kx47Runtime/python/python.exe", "kx47Runtime/nvda_worker.py",
                     "kx47Runtime/models/voices/catalog.json",
                     "kx47Runtime/models/PocketTTS/ru/pocket-ru.exe",
                     "kx47Runtime/models/PocketTTS/ru/config.yaml"):
            require(name in files)
        reviewed_manifest = dict(
            schema_version=1, engine="dordiai-voices", model_id="owned-dev13-local-qualification",
            revision=ASSET_SHA256,
            license="Owner-reviewed existing private noncommercial input; no redistribution authorization",
            license_accepted=True, trusted_weights=True, personal_noncommercial=True,
            files=files, settings=dict(protocol="nvda-worker-jsonl-pcm24k-v1",
                python="kx47Runtime/python/python.exe", worker="kx47Runtime/nvda_worker.py",
                catalog="kx47Runtime/models/voices/catalog.json",
                native_russian_process=dict(protocol="pockettts-serve-pipe/1",
                    executable="kx47Runtime/models/PocketTTS/ru/pocket-ru.exe",
                    config="kx47Runtime/models/PocketTTS/ru/config.yaml",
                    profiles="kx47Runtime/models/voices/native_profiles")))
        write_new(private / MANIFEST_NAME, reviewed_manifest)
        result["runtime_files"] = len(files)
        save_result(work, result)
        write_new(work / "private-admission.json", dict(
            input_sha256=ASSET_SHA256, manifest_sha256=sha_file(private / MANIFEST_NAME),
            workflow_commit=workflow, source_commit=SOURCE))
        return 0
    except BaseException as error:
        result.update(status="FAIL", error=classify(error), locations=public_locations(error))
        if isinstance(error, InputHTTPError):
            write_new(work / "admission-http.json", public_http_diagnostic(error))
        save_result(work, result)
        return 1


def checked_package(package):
    for path in package.rglob("*"):
        if path.is_file():
            ordinary(path)
            require(path.suffix.lower() not in {".pyd", ".so"})


def installed_identity(product, application):
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 11)
            and Path(sys.executable).samefile(application / ".venv/Scripts/python.exe")
            and Path(sys.prefix).samefile(application / ".venv"))
    require(subprocess.check_output(["git", "-C", str(product.parent), "rev-parse", "HEAD"],
                                   text=True, timeout=20).strip() == SOURCE)
    subprocess.run(["git", "-C", str(product.parent), "diff", "--exit-code", "--",
                    "carr-library/src", "carr-library/bootstrap", "carr-library/pyproject.toml",
                    "carr-library/scripts/ci_check.py"], check=True, timeout=30, capture_output=True)
    selected = {}
    for name in ("carr_library", "bootstrap"):
        spec = importlib.util.find_spec(name)
        require(spec is not None and spec.origin is not None)
        location = Path(spec.origin).resolve(strict=True)
        require(location == application.resolve() / ".venv/Lib/site-packages" / name / "__init__.py")
        package = location.parent
        checked_package(package)
        selected[name] = package
    namespace = runpy.run_path(str(product / "scripts/ci_check.py"))
    verification = {}
    exec(namespace["INSTALLED_IDENTITY"], verification)
    return verification["verify_packaged_python"](product, selected)


def pcm_measure(path):
    ordinary(path)
    with wave.open(str(path), "rb") as stream:
        require((stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) == (1, 2, 24000))
        frames = stream.getnframes()
        require(2400 <= frames <= 24000 * 120)
        raw = stream.readframes(frames + 1)
        require(len(raw) == frames * 2 and any(raw))
    return frames



def host_image():
    require(sys.platform == "win32")
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))
    require(0 < length < len(buffer))
    return Path(buffer.value).resolve(strict=True)


def network_control(image):
    candidates = sorted({row[4][0] for row in socket.getaddrinfo(
        "api.github.com", 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
        if ipaddress.ip_address(row[4][0]).is_global})
    require(bool(candidates))
    address = candidates[0]
    with socket.create_connection((address, 443), timeout=5):
        pass
    return dict(hostname="api.github.com", address=address, port=443,
                baseline_connected=True, host_image=str(image))


def negative_egress(control, image):
    require(type(control) is dict and set(control) == {
        "hostname", "address", "port", "baseline_connected", "host_image"})
    require(control["hostname"] == "api.github.com" and control["port"] == 443
            and type(control["port"]) is int and control["baseline_connected"] is True
            and type(control["address"]) is str and ipaddress.ip_address(control["address"]).is_global
            and Path(control["host_image"]).samefile(image))
    try:
        connection = socket.create_connection((control["address"], 443), timeout=5)
    except OSError:
        return
    else:
        connection.close()
        raise RuntimeError("The actual application image still has outbound connectivity.")


def native_processes_absent(work):
    # Return only a count. The queried process paths never enter the public log.
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    prefix = str(work.resolve(strict=True)).replace("'", "''") + "\\"
    command = ("$ErrorActionPreference='Stop';$prefix='" + prefix + "';"
               "$n=@(Get-CimInstance Win32_Process -ErrorAction Stop | "
               "Where-Object {$_.ExecutablePath -and "
               "$_.ExecutablePath.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)}).Count;"
               "[Console]::Out.Write($n)")
    result = subprocess.run([str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, timeout=30, check=True)
    require(len(result.stdout) <= 100 and result.stdout.strip() == b"0")



# Diagnostics observe only registered owned spools after family settlement.
# No raw text, path, command, profile or imported exception message is emitted.
DIAGNOSTIC_TAIL_BYTES = 16 * 1024
DIAGNOSTIC_EXCEPTIONS = frozenset((
    "AssertionError", "AttributeError", "EOFError", "FileNotFoundError",
    "ImportError", "IndexError", "KeyError", "MemoryError", "ModuleNotFoundError",
    "NameError", "OSError", "PermissionError", "RuntimeError", "SyntaxError",
    "SystemExit", "TimeoutError", "TypeError", "UnicodeError", "ValueError",
))
DIAGNOSTIC_MODULES = frozenset((
    "__future__", "_ctypes", "_hashlib", "_sha2", "argparse", "base64", "ctypes",
    "hashlib", "json", "msvcrt", "numpy", "onnxruntime", "pathlib", "pkgutil",
    "runpy", "subprocess", "windows_runtime", "session_control", "voice_policy",
    "error_diagnostics", "ukrainian_voices", "converted_voices", "speech_text",
    "ukrainian_stress", "voice_assets",
))
DIAGNOSTIC_REASONS = {
    "The reviewed voice worker denied an undeclared native child operation.": "NATIVE_CHILD_DENIED",
    "Native child paths must be absolute and local.": "NATIVE_PATH_REFUSED",
    "Linked native child paths are unavailable.": "NATIVE_PATH_REFUSED",
    "Invalid native child asset type.": "NATIVE_PATH_REFUSED",
    "The native child paths do not belong to this reviewed worker.": "NATIVE_LAYOUT_REFUSED",
    "The native child asset differs from its reviewed snapshot.": "NATIVE_ASSET_CHANGED",
    "The native child asset size changed.": "NATIVE_ASSET_CHANGED",
    "The native child asset changed before reading.": "NATIVE_ASSET_CHANGED",
    "The native child asset changed during reading.": "NATIVE_ASSET_CHANGED",
    "The native child asset exceeded its snapshot.": "NATIVE_ASSET_CHANGED",
    "Unsupported native child admission.": "NATIVE_ADMISSION_REFUSED",
    "Invalid native child asset snapshot.": "NATIVE_ADMISSION_REFUSED",
}
DIAGNOSTIC_FILES = frozenset(("dordiai_worker.py", "dordiai_discovery.py"))


def _native_exit(value):
    return value if type(value) is int and -(2**31) <= value <= 2**32 - 1 else None


def validate_worker_diagnostic(value):
    keys = {"phase", "status", "family_settled", "before_stop_state", "before_stop_exit",
            "after_stop_exit", "stderr_bytes", "tail_bytes", "tail_sha256",
            "terminal_exception", "missing_module_root", "winerror", "reason", "locations"}
    require(type(value) is dict and set(value) == keys)
    require(value["phase"] in PHASES and value["status"] in {"OBSERVED", "UNSETTLED", "UNAVAILABLE"})
    require(type(value["family_settled"]) is bool)
    require(value["before_stop_state"] in {"RUNNING", "EXITED", "UNAVAILABLE"})
    for key in ("before_stop_exit", "after_stop_exit"):
        require(value[key] is None or _native_exit(value[key]) is not None)
    require((value["before_stop_state"] == "EXITED") == (value["before_stop_exit"] is not None))
    for key, maximum in (("stderr_bytes", 10**10), ("tail_bytes", DIAGNOSTIC_TAIL_BYTES)):
        require(value[key] is None or type(value[key]) is int and 0 <= value[key] <= maximum)
    require(value["tail_sha256"] is None or type(value["tail_sha256"]) is str
            and re.fullmatch("[0-9a-f]{64}", value["tail_sha256"]) is not None)
    require(value["terminal_exception"] in DIAGNOSTIC_EXCEPTIONS | {"UNOBSERVED", "NOT_FOUND_IN_TAIL"})
    require(value["missing_module_root"] in DIAGNOSTIC_MODULES | {"UNOBSERVED", "NOT_FOUND_IN_TAIL", "UNRECOGNIZED"})
    require(value["winerror"] is None or type(value["winerror"]) is int and 0 <= value["winerror"] <= 2**32 - 1)
    require(value["reason"] in set(DIAGNOSTIC_REASONS.values()) | {"UNOBSERVED", "UNCLASSIFIED"})
    require(type(value["locations"]) is list and len(value["locations"]) <= 8)
    for row in value["locations"]:
        require(type(row) is dict and set(row) == {"file", "line"}
                and row["file"] in DIAGNOSTIC_FILES and type(row["line"]) is int and 0 < row["line"] < 100000)
    if value["status"] == "OBSERVED":
        require(value["family_settled"] and value["after_stop_exit"] is not None
                and type(value["stderr_bytes"]) is int
                and value["tail_bytes"] == min(value["stderr_bytes"], DIAGNOSTIC_TAIL_BYTES)
                and type(value["tail_sha256"]) is str)
    else:
        require(all(value[key] is None for key in ("stderr_bytes", "tail_bytes", "tail_sha256", "winerror"))
                and value["terminal_exception"] == value["missing_module_root"] == value["reason"] == "UNOBSERVED"
                and value["locations"] == [])
    return value


def worker_diagnostic(process, stream, phase_name, before_state, before_exit):
    settled = getattr(process, "_carr_family_quiescent", False) is True
    value = dict(phase=phase_name, status="UNAVAILABLE" if settled else "UNSETTLED",
                 family_settled=settled, before_stop_state=before_state, before_stop_exit=before_exit,
                 after_stop_exit=_native_exit(getattr(process, "returncode", None)),
                 stderr_bytes=None, tail_bytes=None, tail_sha256=None, terminal_exception="UNOBSERVED",
                 missing_module_root="UNOBSERVED", winerror=None, reason="UNOBSERVED", locations=[])
    if not settled or value["after_stop_exit"] is None:
        return validate_worker_diagnostic(value)
    try:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 <= info.st_size <= 10**10)
        position = stream.tell()
        try:
            stream.seek(max(0, info.st_size - DIAGNOSTIC_TAIL_BYTES))
            tail = stream.read(DIAGNOSTIC_TAIL_BYTES)
        finally:
            stream.seek(position)
        require(type(tail) is bytes and len(tail) == min(info.st_size, DIAGNOSTIC_TAIL_BYTES)
                and os.fstat(stream.fileno()).st_size == info.st_size)
        text = tail.decode("utf-8", errors="replace")
        observed = dict(value, status="OBSERVED", stderr_bytes=info.st_size, tail_bytes=len(tail),
                        tail_sha256=hashlib.sha256(tail).hexdigest(), terminal_exception="NOT_FOUND_IN_TAIL",
                        missing_module_root="NOT_FOUND_IN_TAIL", reason="UNCLASSIFIED")
        for line in text.splitlines():
            stripped = line.strip()
            kind, separator, message = stripped.partition(":")
            if kind in DIAGNOSTIC_EXCEPTIONS and (separator or stripped == kind):
                observed["terminal_exception"] = kind
                if message.strip() in DIAGNOSTIC_REASONS:
                    observed["reason"] = DIAGNOSTIC_REASONS[message.strip()]
            missing = re.fullmatch(r"ModuleNotFoundError: No module named '([A-Za-z_][A-Za-z0-9_.]*)'", stripped)
            if missing:
                root = missing[1].partition(".")[0]
                observed["missing_module_root"] = root if root in DIAGNOSTIC_MODULES else "UNRECOGNIZED"
            winerror = re.search(r"\[WinError ([0-9]{1,10})\]", stripped)
            if winerror and int(winerror[1]) <= 2**32 - 1:
                observed["winerror"] = int(winerror[1])
            location = re.fullmatch(r'File "([^"\r\n]+)", line ([0-9]{1,5}), in [A-Za-z0-9_<>]+', stripped)
            if location:
                name = location[1].replace("\\", "/").rsplit("/", 1)[-1]
                if name in DIAGNOSTIC_FILES and 0 < int(location[2]) < 100000:
                    observed["locations"].append(dict(file=name, line=int(location[2])))
        observed["locations"] = observed["locations"][-8:]
        return validate_worker_diagnostic(observed)
    except Exception:
        # Diagnostic failure does not replace the original synthesis/cleanup verdict.
        return validate_worker_diagnostic(value)


def install_worker_observer(module, result, processes):
    original_start, original_stop = module.start_owned_process, module._stop
    registrations, recorded = [], set()
    def start(*args, **kwargs):
        process = original_start(*args, **kwargs)
        try:
            processes.append(process)
            registrations.append((process, kwargs.get("stderr"), result["phase"]))
        except BaseException:
            original_stop(process)
            raise
        return process
    def stop(process):
        registration = next((row for row in registrations if row[0] is process), None)
        observe = registration is not None and id(process) not in recorded
        before_state, before_exit = "UNAVAILABLE", None
        if observe:
            try:
                code = process.poll()
                before_exit = _native_exit(code)
                before_state = "RUNNING" if code is None else "EXITED" if before_exit is not None else "UNAVAILABLE"
            except Exception:
                pass
        try:
            return original_stop(process)
        finally:
            if observe:
                recorded.add(id(process))
                result["worker_diagnostics"].append(worker_diagnostic(
                    process, registration[1], registration[2], before_state, before_exit))
    def restore():
        module.start_owned_process = original_start
        module._stop = original_stop
    module.start_owned_process = start
    module._stop = stop
    return restore


def selected_renderer(row, request):
    """Retain the original qualification's independent route/profile predicate."""
    if request.get("mode") != "reference":
        return
    profile, language = request["profile"], request["language"]
    if row.get("profile") != profile:
        raise RuntimeError("dordiai-voices returned an unbound or different voice profile.")
    if request.get("wideLocale"):
        expected = {"wide:" + language}
    elif request.get("nativeLocale"):
        expected = {"native-locale:" + language, "classmate-locale:" + language}
    elif request.get("nativeProfile"):
        expected = {"profile"}
    else:
        expected = {"baseline"}
    renderer = row.get("engine")
    if type(renderer) is not str or renderer not in expected:
        raise RuntimeError("dordiai-voices changed the selected renderer or fell back to another route.")
    if (request.get("wideLocale") or request.get("nativeLocale")) and row.get("speaker") != profile:
        raise RuntimeError("dordiai-voices returned a different or unbound speaker profile.")


def install_pcm_observer(stream, observe):
    """Observe one verified installed code object at its validated pre-write line."""
    previous = sys.gettrace()
    require(previous is None, "The qualification requires its own calling-thread observer.")
    owner_thread = threading.get_ident()
    lines, first = inspect.getsourcelines(stream)
    checkpoints = [first + offset for offset, line in enumerate(lines)
                   if line.strip() == "audio.writeframesraw(pcm)"]
    require(len(checkpoints) == 1, "The installed validated PCM checkpoint changed.")
    code, checkpoint = stream.__code__, checkpoints[0]

    def trace(frame, event, argument):
        if frame.f_code is not code:
            return None
        if event == "line" and frame.f_lineno == checkpoint:
            require(threading.get_ident() == owner_thread and sys.gettrace() is trace,
                    "The installed PCM observer left its calling thread.")
            local = frame.f_locals
            observe(local["row"], local["request"], local["pcm"])
        return trace

    def restore():
        require(threading.get_ident() == owner_thread, "Restore the original calling-thread observer.")
        sys.settrace(previous)

    try:
        sys.settrace(trace)
        require(sys.gettrace() is trace and threading.get_ident() == owner_thread,
                "The calling-thread PCM observer was not installed.")
    except BaseException:
        sys.settrace(previous)
        raise
    return restore


def qualify(owner, product, work):
    workflow = owner_identity(owner)
    work = owned_work(work)
    result = validate_public_result(read_json(work / "aggregate.json"))
    require(result["workflow_commit"] == workflow and result["status"] == "RUNNING")
    admission = read_json(work / "private-admission.json")
    require(admission["source_commit"] == SOURCE and admission["workflow_commit"] == workflow
            and admission["input_sha256"] == ASSET_SHA256)
    application, private = work / "Application", work / "private-runtime"
    firewall = read_json(work / "firewall-proof.json")
    programs = read_json(work / "firewall-programs.json")
    require(firewall == dict(status="PASS", source_commit=SOURCE, workflow_commit=workflow,
                            active_programs=programs, all_profiles_enabled=True))
    cache = work / "host-source-cache"
    cache.mkdir()
    previous_cache = sys.pycache_prefix, sys.dont_write_bytecode
    sys.pycache_prefix, sys.dont_write_bytecode = str(cache), True
    processes = []
    hooks = None
    try:
        phase(work, result, "installed_identity")
        count = installed_identity(product, application)
        result.update(installed_python_files=count, installed_identity=True)
        phase(work, result, "network_control")
        negative_egress(read_json(work / "network-control.json"), host_image())
        result["outbound_negative_control"] = True
        from carr_library.application import LibraryApp
        from carr_library.audio import engines
        from carr_library.audio.capture_process import stop_owned_process
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
        observed = dict(cancel=False, cancel_at=None, chunks=0)
        def renderer(row, request, raw):
            selected_renderer(row, request)
            require(type(raw) is bytes and bool(raw) and len(raw) % 2 == 0)
            observed["chunks"] += 1
            result["observed_chunks"] += 1
            if observed["cancel"]:
                observed["cancel_at"] = time.monotonic()
                observed["cancel"] = False
        restore_workers = install_worker_observer(engines, result, processes)
        hooks = restore_workers, None
        restore_trace = install_pcm_observer(engines.DordiaiVoicesEngine._stream, renderer)
        hooks = restore_workers, restore_trace
        manifest = LocalModelManifest.load(private / MANIFEST_NAME, engine="dordiai-voices",
                                            expected_sha256=admission["manifest_sha256"])
        manifest.verify(require_complete=True, require_unlinked=True)
        phase(work, result, "registration")
        library = work / "synthetic-library"
        LibraryApp(library)
        store = EngineProfileStore(library)
        profile = store.register(manifest.path, name="Owned local qualification",
                                 expected_sha256=manifest.manifest_sha256)
        reopened = EngineProfileStore(library).snapshot().profile(profile.id)
        require(reopened == profile)
        result["registered_profile_reopened"] = True
        registry = configured_voice_registry(library)
        engine = registry.engines["local-" + profile.id]
        phase(work, result, "discovery")
        voices = engine.voices()
        blocked = {"kostia", "inna", "dina", "vira", "innesa", "veronika_classmate", "anatolii", "veronika"}
        require(all(voice.id.split(":", 1)[1] not in blocked for voice in voices))
        candidates = sorted((voice for voice in voices
                             if voice.available and {"uk", "en", "ru"} <= set(voice.languages)),
                            key=lambda row: row.id)
        require(len(candidates) >= 3)
        selected = candidates[:3]
        result["selected_profiles"] = 3
        outputs = work / "private-audio"
        outputs.mkdir()
        phase(work, result, "synthesis")
        for slot, voice in enumerate(selected):
            for language in ("uk", "en", "ru"):
                target = outputs / ("case-" + str(result["completed_cases"] + 1) + ".wav")
                before = observed["chunks"]
                engine.synthesize(TEXT[language], target, voice=voice.id, language=language)
                require(observed["chunks"] > before)
                frames = pcm_measure(target)
                result["completed_cases"] += 1
                result["minimum_frames"] = frames if result["minimum_frames"] == 0 else min(result["minimum_frames"], frames)
                result["maximum_frames"] = max(result["maximum_frames"], frames)
                require(all(process.poll() is not None and getattr(process, "_carr_family_quiescent", False)
                            for process in processes))
                save_result(work, result)
        phase(work, result, "cancellation")
        cancelled_output = outputs / "cancelled.wav"
        observed.update(cancel=True, cancel_at=None)
        before = observed["chunks"]
        try:
            engine.synthesize(TEXT["uk"] * 5, cancelled_output, voice=selected[0].id, language="uk",
                              cancelled=lambda: observed["cancel_at"] is not None)
        except InterruptedError:
            require(observed["chunks"] > before and observed["cancel_at"] is not None)
        else:
            raise RuntimeError("The actual cancellation did not interrupt synthesis.")
        require(time.monotonic() - observed["cancel_at"] <= 15)
        require(not cancelled_output.exists())
        result.update(cancellation_after_pcm=True, cancelled_output_absent=True)
        require(all(process.poll() is not None and getattr(process, "_carr_family_quiescent", False)
                    for process in processes))
        native_processes_absent(private)
        observed.update(cancel=False, cancel_at=None)
        phase(work, result, "recovery")
        target = outputs / "recovery.wav"
        before = observed["chunks"]
        engine.synthesize(TEXT["uk"], target, voice=selected[0].id, language="uk")
        require(observed["chunks"] > before)
        frames = pcm_measure(target)
        result["completed_cases"] += 1
        result["minimum_frames"] = min(result["minimum_frames"], frames)
        result["maximum_frames"] = max(result["maximum_frames"], frames)
        result["recovery"] = True
        phase(work, result, "final_identity")
        require(installed_identity(product, application) == count)
        manifest.verify(require_complete=True, require_unlinked=True)
        result["complete_runtime_identity"] = True
        require(EngineProfileStore(library).snapshot().profile(profile.id) == profile)
        require(all(process.poll() is not None and getattr(process, "_carr_family_quiescent", False)
                    for process in processes))
        native_processes_absent(private)
        result.update(worker_processes=len(processes), owned_processes_settled=True,
                      phase="complete", status="PASS", error="NONE")
        save_result(work, result)
        return 0
    except BaseException as error:
        result.update(status="FAIL", error=classify(error), locations=public_locations(error),
                      worker_processes=len(processes))
        save_result(work, result)
        return 1
    finally:
        if hooks is not None:
            restore_workers, restore_trace = hooks
            try:
                if restore_trace is not None:
                    restore_trace()
            finally:
                try:
                    restore_workers()
                finally:
                    try:
                        for process in processes:
                            stop_owned_process(process)
                    except BaseException as error:
                        result.update(status="FAIL", owned_processes_settled=False, error=classify(error),
                                      locations=public_locations(error))
                        save_result(work, result)
                        raise
        sys.pycache_prefix, sys.dont_write_bytecode = previous_cache


def firewall_inputs(work):
    work = owned_work(work)
    require(sys.platform == "win32")
    application = work / "Application"
    require(Path(sys.executable).samefile(application / ".venv/Scripts/python.exe"))
    image = host_image()
    result = validate_public_result(read_json(work / "aggregate.json"))
    phase(work, result, "network_control")
    write_new(work / "network-control.json", network_control(image))
    programs = [Path(sys.executable), image, application / ".venv/Scripts/pythonw.exe"]
    private = work / "private-runtime"
    programs.extend(private.rglob("*.exe"))
    programs.append(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    programs = sorted({str(path.resolve(strict=True)) for path in programs})
    require(4 <= len(programs) <= 256)
    write_new(work / "firewall-programs.json", programs)


def summarize(work):
    http_detail = None
    try:
        result = validate_public_result(read_json(work / "aggregate.json"))
        if (work / "admission-http.json").exists():
            require(result["status"] == "FAIL" and result["phase"] == "acquisition")
            http_detail = validate_http_diagnostic(read_json(work / "admission-http.json", 4096))
        if result["status"] == "RUNNING":
            result.update(status="FAIL", error="PROCESS_EXIT")
        elif result["status"] == "PASS":
            try:
                step = read_json(work / "native-step-exit.json")
                settled = (type(step) is dict and set(step) == {"exit_code"}
                           and type(step["exit_code"]) is int and step["exit_code"] == 0)
            except BaseException:
                settled = False
            if not settled:
                result.update(status="FAIL", error="PROCESS_EXIT")
    except BaseException:
        http_detail = None
        workflow = os.environ.get("GITHUB_SHA", "")
        if not valid_commit(workflow):
            workflow = "0" * 40
        result = initial_result(workflow)
        result.update(status="FAIL", error="INTERNAL")
    print("RESONANCE_ADAPTER_SUMMARY " + json.dumps(result, ensure_ascii=True, sort_keys=True), flush=True)
    if http_detail is not None:
        print("RESONANCE_INPUT_HTTP_STATUS " + json.dumps(http_detail, ensure_ascii=True, sort_keys=True),
              flush=True)
    return 0 if result["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "firewall-inputs", "qualify", "summary", "cleanup"))
    parser.add_argument("--owner", type=Path)
    parser.add_argument("--product", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--owner-reviewed-sha256")
    args = parser.parse_args()
    if args.command == "summary":
        return summarize(args.work)
    if args.command == "cleanup":
        work = owned_work(args.work)
        if work.exists():
            marker = read_json(work / "owner.json")
            require(marker == dict(marker=MARKER, source_commit=SOURCE, workflow_commit=os.environ["GITHUB_SHA"]))
            if (work / "private-runtime").exists():
                native_processes_absent(work / "private-runtime")
            shutil.rmtree(work)
        return 0
    if args.command == "prepare":
        # This phase contains no native/model execution and keeps the token here only.
        return prepare(args.owner.resolve(strict=True), args.work, args.owner_reviewed_sha256)
    if args.command == "firewall-inputs":
        firewall_inputs(args.work)
        return 0
    return qualify(args.owner.resolve(strict=True), args.product.resolve(strict=True), args.work)


if __name__ == "__main__":
    # The workflow redirects both native streams to an unretained owned file.
    # Summary is the only command whose output is permitted in public logs.
    raise SystemExit(main())
