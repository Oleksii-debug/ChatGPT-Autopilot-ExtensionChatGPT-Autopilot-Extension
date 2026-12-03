"""Build a private owner MusicGen setup kit from a fresh passing qualification.

No model or tokenizer payload enters this kit. Runtime bytes are copied from the
already rendered exact Windows installation. The owner setup acquires the six
reviewed assets separately; public binary/model redistribution is not asserted.
"""
from __future__ import annotations

import argparse
from email.parser import Parser
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

APP_COMMIT = "79a7a49197f9400184aceb567b2a54c003c2b473"
APP_TREE = "3a1c10c95125a78848c3ceaa72d5bf8d8bc95705"
SETUP_SHA = "aae9c30013efdcef42c768d2ffcbd94daae5c1f98bae92e3a9225885655f9105"
SOURCE_PINS = {
    "scripts/musicgen_windows_qualification.py": "c870e39d04444682be537f505d069e59fad93d7c18b37e8d23b454333d924054",
    "scripts/musicgen_qualification.py": "47a0fd4caa6a9d84c5ca5afced27fc65bfd03fa8af57df65c1d8e473490ef521",
    "scripts/qualify_pyav11_windows.py": "b448e65335a606f42ab8c496aa9c72bca46da8eeceea7fea6afc6594f4624114",
    "packaging/musicgen-windows-qualification-lock.json": "a3a640211e8a1e7db4fa8e569e3b5d448240565ff0a6ee8addc19cd7fb83b24c",
    "packaging/pyav11-windows-build-lock.json": "fa9b7758db2aae827b25987a832181b23417d379d79877e9085b1ac635d17c86",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def setup_module(path):
    require(sha(path) == SETUP_SHA, "Owner setup source differs from the reviewed helper.")
    spec = importlib.util.spec_from_file_location("_musicgen_owner_setup", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2,
                      allow_nan=False) + "\n").encode("utf-8")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def fixed_source(source, module):
    source = module.local_path(source)
    for relative, expected in SOURCE_PINS.items():
        require(module.digest(source / relative)[0] == expected, "Changed reviewed qualifier source: " + relative)
    commit = subprocess.check_output(["git", "--no-replace-objects", "-C", str(source),
                                     "rev-parse", "HEAD"], text=True, timeout=15).strip()
    for relative in SOURCE_PINS:
        raw = subprocess.check_output(["git", "--no-replace-objects", "-C", str(source),
                                       "show", "HEAD:carr-library/" + relative], timeout=15)
        require(hashlib.sha256(raw).hexdigest() == SOURCE_PINS[relative],
                "The qualifier file differs from its committed source.")
    return commit


def read_inputs(args, setup):
    source_commit = fixed_source(args.qualification_source, setup)
    source_lock, source_lock_sha = setup.read_json(
        args.qualification_source / "packaging/musicgen-windows-qualification-lock.json")
    require(source_lock_sha == setup.RUNTIME_LOCK_SHA
            and source_lock["application"] == {"commit": APP_COMMIT, "tree": APP_TREE}
            and len(source_lock["runtime_versions"]) == 144
            and len(source_lock["runtime_artifacts"]) == 142, "The accepted runtime closure changed.")
    pyav_lock, _ = setup.read_json(args.qualification_source / "packaging/pyav11-windows-build-lock.json")
    record = {}
    for name in ("source", "runtime-ready", "render"):
        record[name], record[name + "_sha256"] = setup.read_json(args.work / "evidence" / (name + ".json"))
    render = record["render"]
    require(render.get("status") == "PASS" and render.get("actual_musicgen_inference") == "PASS"
            and render.get("windows_inference") == "PASS" and render.get("device") == "cpu"
            and render.get("frames") == 96000 and render.get("sample_rate") == 48000
            and render.get("application_commit") == APP_COMMIT and render.get("application_tree") == APP_TREE,
            "Build the kit only after the unchanged real two-second Windows qualification passes.")
    require(record["source"]["qualification_commit"] == source_commit
            and record["source"]["controller_sha256"] == SOURCE_PINS["scripts/musicgen_windows_qualification.py"]
            and record["source"]["shared_helper_sha256"] == SOURCE_PINS["scripts/musicgen_qualification.py"]
            and record["runtime-ready"]["status"] == "PASS"
            and record["runtime-ready"]["versions"] == source_lock["runtime_versions"],
            "The fresh passing runtime is not bound to its exact source and dependency closure.")
    pyav, pyav_sha = setup.read_json(args.pyav_work / "evidence/qualification.json")
    require(pyav["status"] == "PASS" and pyav["native_import_decode"]["status"] == "PASS"
            and render["pyav"]["qualification_sha256"] == pyav_sha,
            "The actual native PyAV qualification does not match the render.")
    model = args.work / "model"
    manifest, manifest_sha = setup.read_json(model / "local-model.json")
    require(manifest_sha == render["inventory"]["manifest_sha256"]
            and manifest["engine"] == "musicgen"
            and manifest["revision"] == setup.MODEL_REVISION
            and manifest["settings"]["source_revision"] == setup.AUDIOCRAFT_REVISION
            and manifest["settings"]["python"] == "runtime/python.exe",
            "The completed render's model manifest changed.")
    files = setup.inventory(model, excluded=("local-model.json",))
    require(set(files) == set(manifest["files"]) and len(files) == render["inventory"]["files"],
            "The entire qualified installation must still be present.")
    total = 0
    for name, path in sorted(files.items()):
        checksum, size = setup.digest(path)
        require(checksum == manifest["files"][name], "Qualified file changed: " + name)
        total += size
    require(total == render["inventory"]["bytes"], "Qualified installation byte count changed.")
    for row in map(setup.asset_record, setup.ASSETS):
        require(manifest["files"].get(row["path"]) == row["sha256"],
                "The qualified model differs from an approved fixed asset.")
    return source_lock, pyav_lock, record, manifest, files, {
        "qualification_commit": source_commit, "qualification_application_commit": APP_COMMIT,
        "qualification_application_tree": APP_TREE, "source_pins": SOURCE_PINS,
        "source_receipt_sha256": record["source_sha256"],
        "runtime_ready_receipt_sha256": record["runtime-ready_sha256"],
        "render_receipt_sha256": record["render_sha256"], "pyav_receipt_sha256": pyav_sha,
        "qualified_manifest_sha256": manifest_sha, "qualified_files": len(files),
        "qualified_bytes": total, "actual_qualified_frames": 96000, "actual_qualified_sample_rate": 48000}


def metadata_notices(runtime, expected):
    selected = {}
    site = runtime / "Lib/site-packages"
    for path in sorted(site.glob("*.dist-info/METADATA")):
        # Core metadata is UTF-8 text; byte parsing treats non-ASCII fields
        # as email Header objects, which cannot be written to the notice JSON.
        metadata = Parser().parsestr(path.read_bytes().decode("utf-8"))
        name = metadata["Name"].lower().replace("_", "-")
        require(name not in selected and expected.get(name) == metadata["Version"],
                "Unexpected installed runtime metadata: " + name)
        selected[name] = {"version": metadata["Version"],
                          "license_expression": metadata.get("License-Expression"),
                          "license": metadata.get("License"),
                          "metadata_path": path.relative_to(runtime.parent).as_posix(),
                          "metadata_sha256": sha(path),
                          "declared_license_files": metadata.get_all("License-File", [])}
    require(set(selected) == set(expected), "Incomplete144-distribution notice inventory.")
    return selected


def copy_checked(setup, source, target, checksum=None, *, deadline):
    info = setup.regular(source)
    expected = {"bytes": info.st_size, "sha256": checksum or setup.digest(source)[0]}
    setup.copy_file(source, target, expected, deadline=deadline)


def make_archive(setup, root, archive, record, manifest_sha, *, deadline):
    require(not os.path.lexists(archive), "The output archive already exists.")
    parent = setup.local_path(archive.parent)
    descriptor, temporary = tempfile.mkstemp(prefix=".musicgen-kit-", suffix=".zip", dir=parent)
    partial = Path(temporary)
    owned = os.fstat(descriptor)
    expected = dict(record["files"])
    expected["musicgen-kit.json"] = {"bytes": (root / "musicgen-kit.json").stat().st_size,
                                    "sha256": manifest_sha}
    try:
        with os.fdopen(descriptor, "w+b") as output:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED,
                                 compresslevel=6, allowZip64=True) as package:
                for name, pinned in sorted(expected.items()):
                    with package.open(name, "w", force_zip64=True) as member:
                        checksum, size = setup.digest(root / setup.relative(name),
                            expected_size=pinned["bytes"], destination=member, deadline=deadline)
                        require(checksum == pinned["sha256"] and size == pinned["bytes"],
                                "Kit member changed while archiving.")
            output.flush()
            os.fsync(output.fileno())
        with zipfile.ZipFile(partial) as package:
            members = package.infolist()
            require(len(members) == len(expected)
                    and {item.filename for item in members} == set(expected),
                    "The owner archive does not contain the exact complete kit.")
            for item in members:
                pinned = expected[item.filename]
                require(item.file_size == pinned["bytes"], "Archive member size changed.")
                with package.open(item) as stream:
                    checksum, count = hashlib.sha256(), 0
                    while block := stream.read(1024 * 1024):
                        require(time.monotonic() < deadline, "Archive verification deadline.")
                        checksum.update(block)
                        count += len(block)
                require(count == pinned["bytes"] and checksum.hexdigest() == pinned["sha256"],
                        "Archive member content changed.")
        require(setup.file_identity(partial.lstat()) == setup.file_identity(os.stat(partial))
                and (partial.lstat().st_dev, partial.lstat().st_ino) == (owned.st_dev, owned.st_ino),
                "The owned archive stage changed.")
        require(not os.path.lexists(archive), "An archive destination appeared.")
        os.rename(partial, archive)
        return {"path": str(archive), "bytes": archive.stat().st_size, "sha256": sha(archive),
                "files": len(expected), "all_member_bytes_rechecked": True,
                "model_payloads": "NONE", "visibility": "PRIVATE_OWNER_HANDOFF_ONLY"}
    finally:
        if os.path.lexists(partial):
            current = partial.lstat()
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                partial.unlink()


def build(args):
    setup = setup_module(args.setup_helper)
    require(sys.platform == "win32", "Build this owner kit on the qualified Windows runner.")
    for name in ("work", "pyav_work", "qualification_source"):
        setattr(args, name, setup.local_path(getattr(args, name)))
    output = setup.local_path(args.output, exists=False)
    archive = setup.local_path(args.archive, exists=False)
    require(not os.path.lexists(output) and not os.path.lexists(archive),
            "Use new kit and archive destinations.")
    require(not archive.is_relative_to(output) and not output.is_relative_to(archive),
            "Keep the final archive outside the kit.")
    for source in (args.work, args.pyav_work, args.qualification_source):
        require(not output.is_relative_to(source) and not source.is_relative_to(output)
                and not archive.is_relative_to(source), "Keep output separate from all qualified inputs.")
    source_lock, pyav_lock, observations, manifest, model_files, proof = read_inputs(args, setup)
    deadline = time.monotonic() + 1800
    parent = setup.local_path(output.parent)
    require(shutil.disk_usage(parent).free >=
            2 * sum(path.stat().st_size for name, path in model_files.items() if name.startswith("runtime/"))
            + setup.RESERVE, "Insufficient disk space for the complete runtime kit and archive.")
    stage = Path(tempfile.mkdtemp(prefix=".musicgen-kit-", dir=parent))
    stage_identity = stage.stat().st_dev, stage.stat().st_ino
    try:
        for name, path in sorted(model_files.items()):
            if name.startswith("runtime/"):
                copy_checked(setup, path, stage / setup.relative(name), manifest["files"][name], deadline=deadline)
        require((stage / "runtime/LICENSE.txt").is_file(), "Retain the physical CPython license.")
        copy_checked(setup, args.setup_helper, stage / "tools/setup_musicgen.py", SETUP_SHA, deadline=deadline)
        copy_checked(setup, args.command, stage / "SetupMusicGen.cmd", deadline=deadline)
        copy_checked(setup, args.instructions, stage / "START_MUSICGEN.txt", deadline=deadline)
        copy_checked(setup, args.qualification_source / "packaging/musicgen-windows-qualification-lock.json",
                     stage / "source-lock.json", setup.RUNTIME_LOCK_SHA, deadline=deadline)
        copy_checked(setup, args.qualification_source / "packaging/pyav11-windows-build-lock.json",
                     stage / "sources/pyav-build-lock.json",
                     SOURCE_PINS["packaging/pyav11-windows-build-lock.json"], deadline=deadline)
        for item in source_lock["runtime_artifacts"]:
            if item["kind"] == "sdist":
                source = args.work / "sources" / item["filename"]
                require(source.stat().st_size == item["bytes"], "Original source archive size changed.")
                copy_checked(setup, source, stage / "sources" / item["filename"],
                             item["sha256"], deadline=deadline)
        for key in ("sdk", "source"):
            item = pyav_lock[key]
            source = args.pyav_work / "inputs" / item["filename"]
            require(source.stat().st_size == item["bytes"], "Original PyAV/SDK input size changed.")
            copy_checked(setup, source, stage / "sources" / item["filename"],
                         item["sha256"], deadline=deadline)
        upstream = setup.local_path(args.work / "audiocraft-source")
        revision = subprocess.check_output(["git", "--no-replace-objects", "-C", str(upstream),
                                           "rev-parse", "HEAD"], text=True, timeout=15).strip()
        require(revision == setup.AUDIOCRAFT_REVISION, "The AudioCraft source revision changed.")
        with (stage / "sources/audiocraft-source.tar").open("xb") as stream:
            subprocess.run(["git", "--no-replace-objects", "-C", str(upstream), "archive",
                            "--format=tar", revision], stdout=stream, stderr=subprocess.PIPE,
                           timeout=120, check=True)
            stream.flush()
            os.fsync(stream.fileno())
        (stage / "notices").mkdir()
        write(stage / "notices/component-metadata.json",
              {"python": "3.11.9", "runtime_distributions": metadata_notices(
                  stage / "runtime", source_lock["runtime_versions"]),
               "original_license_files": "Retained unchanged with the complete runtime.",
               "sdk_build_source": "https://github.com/PyAV-Org/pyav-ffmpeg/tree/24c41af9a91e8abd3d3551a221bb049e221a779b",
               "sdk_corresponding_source_closure": "NOT_ASSERTED",
               "scope": "Private owner build and handoff; no public binary or model redistribution approval."})
        write(stage / "notices/qualification-provenance.json", proof)
        for name in ("source", "runtime-ready", "render"):
            copy_checked(setup, args.work / "evidence" / (name + ".json"),
                         stage / "sources" / (name + "-qualification.json"),
                         observations[name + "_sha256"], deadline=deadline)
        files = {}
        asset_hashes = {row[5] for row in setup.ASSETS}
        for name, path in sorted(setup.inventory(stage).items()):
            checksum, size = setup.digest(path, deadline=deadline)
            require(checksum not in asset_hashes, "A model/tokenizer payload entered the code-only kit.")
            files[name] = {"bytes": size, "sha256": checksum}
        record = {"schema": setup.SCHEMA, "runtime_python": "runtime/python.exe",
                  "runtime_python_version": "3.11.9", "audiocraft_revision": setup.AUDIOCRAFT_REVISION,
                  "model_revision": setup.MODEL_REVISION, "text_encoder_revision": setup.T5_REVISION,
                  "assets": [setup.asset_record(row) for row in setup.ASSETS], "files": files,
                  "install_files": sorted(name for name in files if name.startswith(("runtime/", "notices/"))),
                  "qualification": proof, "private_owner_handoff": True,
                  "public_redistribution": "NOT_ASSERTED", "model_payloads": "NONE"}
        manifest_sha = setup.write_json(stage / "musicgen-kit.json", record, compact=True)
        admitted, actual_sha = setup.kit_record(stage)
        require(admitted == record and actual_sha == manifest_sha, "Kit authority changed.")
        setup.verify_kit(stage, record, deadline=deadline)
        require(not os.path.lexists(output), "Kit destination appeared during preparation.")
        os.rename(stage, output)
        package = make_archive(setup, output, archive, record, manifest_sha, deadline=deadline)
        setup.verify_kit(output, record, deadline=deadline)
        report = {"status": "CODE_RUNTIME_KIT_PREPARED", "kit": str(output),
                  "kit_manifest_sha256": manifest_sha, "kit_files": len(files),
                  "install_files": len(record["install_files"]), "archive": package,
                  "source_provenance": proof, "model_payloads": "NONE",
                  "owner_setup_execution": "PENDING", "moved_current_core_render": "PENDING"}
        write(args.receipt, report)
        print(json.dumps(report, sort_keys=True), flush=True)
        return report
    finally:
        if os.path.lexists(stage):
            info = stage.lstat()
            if (info.st_dev, info.st_ino) == stage_identity and stat.S_ISDIR(info.st_mode):
                shutil.rmtree(stage)


def main():
    here = Path(__file__).resolve(strict=True).parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--pyav-work", type=Path, required=True)
    parser.add_argument("--qualification-source", type=Path, required=True,
                        help="carr-library root containing the committed unchanged qualification helpers.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--setup-helper", type=Path, default=here / "setup_musicgen.py")
    parser.add_argument("--command", type=Path, default=here / "SetupMusicGen.cmd")
    parser.add_argument("--instructions", type=Path, default=here / "MUSICGEN_OWNER_SETUP.txt")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
