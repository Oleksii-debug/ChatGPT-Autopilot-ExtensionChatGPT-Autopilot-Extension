"""Explicit owner setup for the fixed, separate Windows MusicGen runtime.

Plan-only by default. The prepared kit never installs into CORE or changes an
engine registration. Setup copies sealed code and verifies six exact assets;
it never imports AudioCraft, Torch or a checkpoint and never renders music.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import ssl
import stat
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from uuid import uuid4

SCHEMA = "resonance-musicgen-owner-kit/1"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
MODEL_REVISION = "4c8334b02c6ec4e8664a91979669a501ec497792"
T5_REVISION = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"
RUNTIME_LOCK_SHA = "a3a640211e8a1e7db4fa8e569e3b5d448240565ff0a6ee8addc19cd7fb83b24c"
MAX_JSON = 16 * 1024 * 1024
MAX_FILES = 40960
MAX_ENTRIES = 65536
RESERVE = 512 * 1024 * 1024
OPERATION_SECONDS = 2400
ASSETS = (
    ("facebook/musicgen-small", MODEL_REVISION, "state_dict.bin", "state_dict.bin",
     840843863, "830fe5771e2835cbd305f3ffdda22d3ff38718fbbe8274bd19dc203265de7244"),
    ("facebook/musicgen-small", MODEL_REVISION, "compression_state_dict.bin", "compression_state_dict.bin",
     236001935, "37d256b525d4117f8bbf790ab448a8e9f4746cd401900fe1ae72e154b1513a30"),
    ("google-t5/t5-base", T5_REVISION, "model.safetensors", "model.safetensors",
     891646390, "a90903540cc02cbeb7ff9f823f1a80eb778c7e22426a0e620b01c77a5ec8f5b4"),
    ("google-t5/t5-base", T5_REVISION, "config.json", "config.json",
     1208, "46dd7cb62d29c81fb551e0ef1ea274c24a46ba441eeb948897706252933df033"),
    ("google-t5/t5-base", T5_REVISION, "spiece.model", "spiece.model",
     791656, "d60acb128cf7b7f2536e8f38a5b18a05535c9e14c7a355904270e15b0945ea86"),
    ("google-t5/t5-base", T5_REVISION, "tokenizer.json", "tokenizer.json",
     1389353, "d2acde0d8d71dd30a711834b07781b9c89feaac33fd332f60507699282740066"),
)
MESSAGES = {
    "uk": {
        "title": "Resonance: встановлення окремого MusicGen для особистого некомерційного використання",
        "runtime": "Готове середовище: Windows x64, Python 3.11.9, Torch 2.1.0+cpu. Python і NumPy основної програми не змінюються.",
        "output": "Нова папка встановлення: {path}",
        "download": "Буде завантажено рівно шість перевірених файлів моделі й токенізатора: {bytes} байтів.",
        "local": "Шість файлів буде скопійовано з наявної папки після перевірки розміру й SHA-256: {path}",
        "consent": "Модель MusicGen має ліцензію CC-BY-NC-4.0. Продовжуючи, ви підтверджуєте перевірку цього середовища й точних файлів моделі та приймаєте особисте некомерційне використання.",
        "private": "Це приватний комплект власника. Дозвіл на публічне розповсюдження не надається.",
        "plan": "Це лише план. Нічого не завантажено, папку не створено, реєстрацію рушіїв не змінено.",
        "actions": "Для виконання запустіть --interactive або --download --accept-personal-noncommercial; наявні файли можна передати через --model-source.",
        "confirm": "Введіть YES, щоб прийняти ці умови й виконати встановлення: ",
        "cancel": "Скасовано до підготовки файлів.",
        "verify": "Перевіряю всі файли готового комплекту...",
        "copy": "Копіюю перевірене середовище до нової папки...",
        "asset": "Перевірено файл {number} із 6: {name}",
        "seal": "Перевіряю повне встановлення та створюю маніфест...",
        "ready": "Встановлення готове. Синтез ще не запускався; профіль не створювався автоматично.",
        "manifest": "Маніфест для вибору у програмі: {path}",
        "profile": "Відкрийте «Інструменти» → «Профілі локальних рушіїв», виберіть цей маніфест, дочекайтеся перевірки й збережіть реєстрацію.",
        "audio": "Якщо FFmpeg ще не налаштовано, запустіть SetupLocalAudio.cmd у комплекті програми. В аудіостудії відкрийте «Виробництво» → «Вибрати виконуваний файл FFmpeg» і виберіть надрукований ним шлях.",
        "first": "Для першої перевірки музики виберіть MusicGen, цей маніфест і тривалість 2 секунди. Генерація на CPU може тривати кілька хвилин.",
        "move": "Зберігайте всю папку разом. Після перенесення виберіть старий профіль і дію «Знайти перенесений музичний рушій», щоб сцени зберегли свої посилання.",
        "failed": "Встановлення не завершилося: {kind}: {error}",
        "interrupted": "Встановлення перервано. Реєстрацію рушіїв і наявні папки не змінено.",
    },
    "en": {
        "title": "Resonance: separate MusicGen setup for personal noncommercial use",
        "runtime": "Prepared runtime: Windows x64, Python 3.11.9, Torch 2.1.0+cpu. CORE Python and NumPy remain unchanged.",
        "output": "New installation directory: {path}",
        "download": "Exactly six reviewed model/tokenizer files will be acquired: {bytes} bytes.",
        "local": "The six files will be copied from this existing directory after size/SHA-256 verification: {path}",
        "consent": "MusicGen weights use CC-BY-NC-4.0. Continuing confirms review of this runtime and the exact model files, and acceptance of personal noncommercial use.",
        "private": "This is a private owner kit. Public redistribution is not authorized by this setup.",
        "plan": "Plan only. No download, directory creation or engine registration change.",
        "actions": "Use --interactive or --download --accept-personal-noncommercial to act; use --model-source for existing files.",
        "confirm": "Type YES to accept these conditions and prepare the installation: ",
        "cancel": "Cancelled before preparing files.",
        "verify": "Verifying every prepared kit file...",
        "copy": "Copying the verified runtime into the new directory...",
        "asset": "Verified file {number} of 6: {name}",
        "seal": "Verifying the complete installation and writing its manifest...",
        "ready": "The installation is ready. No synthesis ran and no profile was registered automatically.",
        "manifest": "Select this manifest in the application: {path}",
        "profile": "Open Tools → Local engine profiles, choose this manifest, wait for verification and save the registration.",
        "audio": "If FFmpeg is not configured, run SetupLocalAudio.cmd in the application bundle. In Audio Studio → Production → Choose FFmpeg executable, select the path printed by that setup.",
        "first": "For the first music check, choose MusicGen, this manifest and a duration of 2 seconds. CPU generation may take several minutes.",
        "move": "Keep the entire directory together. After moving it, select the original profile and Locate moved music installation to preserve saved scene references.",
        "failed": "Setup did not complete: {kind}: {error}",
        "interrupted": "Setup was interrupted. Engine registrations and existing directories were not changed.",
    },
}


def text(language, key, **values):
    return MESSAGES[language][key].format(**values)


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON field.")
        result[key] = value
    return result


def relative(value):
    require(type(value) is str and 0 < len(value) <= 2048, "Invalid inventory path.")
    parts = value.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)),
                *(f"LPT{n}" for n in range(1, 10))}
    require(not PurePosixPath(value).is_absolute()
            and all(part not in ("", ".", "..") and not part.endswith((" ", "."))
                    and part.split(".")[0].upper() not in reserved
                    and not any(ord(ch) < 32 or ch in '<>:"\\|?*' for ch in part)
                    for part in parts), "Inventory paths must be ordinary local relative names.")
    return PurePosixPath(value)


def local_path(value, *, exists=True):
    value = Path(value)
    require(value.is_absolute() and not str(value).startswith(("\\\\", "//"))
            and ".." not in value.parts, "Use an absolute local path.")
    for part in value.parts[1:]:
        relative(part)
    for path in (value, *value.parents):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not accepted.")
    if exists:
        require(value.exists(), "The selected local path does not exist.")
    return value


def file_identity(info):
    # Windows path-stat and descriptor-stat have different ctime meanings.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def regular(path):
    path = local_path(path)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "Expected an ordinary unlinked file.")
    return info


def digest(path, *, expected_size=None, destination=None, deadline=None):
    before = regular(path)
    require(expected_size is None or before.st_size == expected_size, "File size changed.")
    checksum, count = hashlib.sha256(), 0
    with Path(path).open("rb") as incoming:
        require(file_identity(os.fstat(incoming.fileno())) == file_identity(before),
                "File identity changed before reading.")
        while block := incoming.read(1024 * 1024):
            if deadline is not None:
                require(time.monotonic() < deadline, "Setup exceeded its time budget.")
            checksum.update(block)
            count += len(block)
            require(count <= before.st_size, "File grew while reading.")
            if destination is not None:
                destination.write(block)
        require(file_identity(os.fstat(incoming.fileno())) == file_identity(before)
                and file_identity(regular(path)) == file_identity(before)
                and count == before.st_size, "File changed while reading.")
    return checksum.hexdigest(), count


def read_json(path):
    before = regular(path)
    require(before.st_size <= MAX_JSON, "JSON exceeds its fixed byte budget.")
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_JSON + 1)
        require(file_identity(os.fstat(stream.fileno())) == file_identity(before),
                "JSON changed while reading.")
    require(len(raw) == before.st_size and file_identity(regular(path)) == file_identity(before),
            "JSON snapshot changed.")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                       parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))
    return value, hashlib.sha256(raw).hexdigest()


def inventory(root, *, excluded=()):
    root = local_path(root)
    require(root.is_dir(), "The inventory root is not a directory.")
    pending, found, entries = [root], {}, 0
    while pending:
        directory = local_path(pending.pop())
        with os.scandir(directory) as children:
            for child in children:
                entries += 1
                require(entries <= MAX_ENTRIES, "Directory entry budget exceeded.")
                path = directory / child.name
                name = path.relative_to(root).as_posix()
                relative(name)
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode)
                        and not getattr(info, "st_file_attributes", 0) & 0x400,
                        "The kit contains a linked or reparse entry.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                            "The kit contains a nonordinary file.")
                    if name not in excluded:
                        require(name not in found and len(found) < MAX_FILES,
                                "File inventory budget exceeded.")
                        found[name] = path
    return found


def asset_record(row):
    repository, revision, source, name, size, checksum = row
    destination = (name if repository == "facebook/musicgen-small" else
                   "hf-cache/hub/models--t5-base/snapshots/" + revision + "/" + name)
    return {"repository": repository, "revision": revision, "source_filename": source,
            "path": destination, "bytes": size, "sha256": checksum,
            "url": "https://huggingface.co/" + repository + "/resolve/" + revision + "/" + source}


def kit_record(kit):
    kit = local_path(kit)
    record, checksum = read_json(kit / "musicgen-kit.json")
    require(type(record) is dict and record.get("schema") == SCHEMA
            and record.get("runtime_python") == "runtime/python.exe"
            and record.get("runtime_python_version") == "3.11.9"
            and record.get("audiocraft_revision") == AUDIOCRAFT_REVISION
            and record.get("model_revision") == MODEL_REVISION
            and record.get("text_encoder_revision") == T5_REVISION
            and record.get("assets") == [asset_record(row) for row in ASSETS],
            "The kit does not describe the fixed reviewed MusicGen runtime and assets.")
    files = record.get("files")
    require(type(files) is dict and 1 <= len(files) <= MAX_FILES, "Invalid complete kit inventory.")
    folded = set()
    for name, value in files.items():
        relative(name)
        require(name.casefold() not in folded and type(value) is dict
                and set(value) == {"bytes", "sha256"} and type(value["bytes"]) is int
                and 0 <= value["bytes"] <= 8 * 1024**3
                and type(value["sha256"]) is str and len(value["sha256"]) == 64
                and all(ch in "0123456789abcdef" for ch in value["sha256"]),
                "Invalid or colliding kit file record.")
        folded.add(name.casefold())
    expected = sorted(name for name in files if name.startswith(("runtime/", "notices/")))
    require(record.get("install_files") == expected and expected
            and "runtime/python.exe" in expected and "runtime/python311.dll" in expected
            and "runtime/LICENSE.txt" in expected, "Incomplete runtime installation payload.")
    require(len(expected) + 9 <= MAX_FILES, "The completed model would exceed the application inventory.")
    require(files.get("source-lock.json", {}).get("sha256") == RUNTIME_LOCK_SHA,
            "The exact144-distribution source lock changed.")
    require(files.get("tools/setup_musicgen.py", {}).get("sha256") == digest(Path(__file__))[0],
            "The executed setup helper differs from the sealed kit.")
    return record, checksum


def verify_kit(kit, record, *, deadline=None):
    paths = inventory(kit, excluded=("musicgen-kit.json",))
    require(set(paths) == set(record["files"]), "The complete kit inventory changed.")
    for name, path in sorted(paths.items()):
        expected = record["files"][name]
        require(digest(path, expected_size=expected["bytes"], deadline=deadline)[0] == expected["sha256"],
                "Kit file checksum mismatch: " + name)
    again, _ = kit_record(kit)
    require(again == record, "The kit manifest changed during verification.")


def new_output(value, kit):
    output = local_path(value, exists=False)
    require(not output.is_relative_to(kit) and not kit.is_relative_to(output),
            "Choose a new installation outside the prepared kit.")
    require(not os.path.lexists(output), "Existing output data is never overwritten.")
    return output


def copy_file(source, target, expected, *, deadline):
    target.parent.mkdir(parents=True, exist_ok=True)
    local_path(target.parent)
    with target.open("xb") as output:
        checksum, count = digest(source, expected_size=expected["bytes"],
                                 destination=output, deadline=deadline)
        output.flush()
        os.fsync(output.fileno())
    require(checksum == expected["sha256"] and count == expected["bytes"], "Copied source changed.")
    require(digest(target, expected_size=count, deadline=deadline)[0] == checksum,
            "Copied destination differs.")


def remote_url(value):
    parsed = urllib.parse.urlsplit(value)
    host = parsed.hostname or ""
    allowed = host in {"huggingface.co", "hf.co"} or host.endswith(
        (".huggingface.co", ".hf.co"))
    require(parsed.scheme == "https" and allowed
            and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and not parsed.fragment,
            "The fixed public model download left its reviewed HTTPS hosts.")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 5
    max_repeats = 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects(),
                                      urllib.request.HTTPSHandler(context=context))


def download_asset(row, target, *, deadline):
    remote_url(row["url"])
    target.parent.mkdir(parents=True, exist_ok=True)
    local_path(target.parent)
    partial = target.with_name(target.name + ".partial")
    request = urllib.request.Request(row["url"],
        headers={"Accept-Encoding": "identity", "User-Agent": "Resonance-owner-MusicGen-setup/1"})
    checksum, count = hashlib.sha256(), 0
    try:
        with partial.open("xb") as output, opener().open(request, timeout=15) as response:
            remote_url(response.geturl())
            require(getattr(response, "status", 200) == 200, "Expected the complete model asset response.")
            while True:
                require(time.monotonic() < deadline, "Model acquisition exceeded its deadline.")
                block = response.read1(min(1024 * 1024, row["bytes"] - count + 1))
                if not block:
                    break
                count += len(block)
                require(count <= row["bytes"], "Model asset exceeded its exact size.")
                require(shutil.disk_usage(target.parent).free >= len(block) + RESERVE,
                        "Setup stopped to preserve its disk reserve.")
                checksum.update(block)
                output.write(block)
            require(count == row["bytes"] and checksum.hexdigest() == row["sha256"],
                    "Model asset differs from its exact reviewed size or SHA-256.")
            output.flush()
            os.fsync(output.fileno())
        require(not os.path.lexists(target), "The model destination already exists.")
        os.rename(partial, target)
        require(digest(target, expected_size=row["bytes"], deadline=deadline)[0] == row["sha256"],
                "Published model asset changed.")
    finally:
        if partial.exists():
            partial.unlink()


def write_json(path, value, *, compact=False):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                      **({"separators": (",", ":")} if compact else {"indent": 2})) + "\n").encode("utf-8")
    require(len(raw) <= MAX_JSON, "The complete manifest exceeds its byte budget.")
    with path.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return hashlib.sha256(raw).hexdigest()


def host(kit):
    require(sys.platform == "win32" and struct.calcsize("P") == 8
            and sys.version_info[:3] == (3, 11, 9) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site,
            "Run the prepared Windows x64 Python3.11.9 with -I -B -S.")
    require(Path(sys.executable).resolve(strict=True) == (kit / "runtime/python.exe").resolve(strict=True)
            and Path(__file__).resolve(strict=True) == (kit / "tools/setup_musicgen.py").resolve(strict=True),
            "Use this kit's interpreter and setup helper.")


def prepare(kit, output, *, model_source=None, language="uk"):
    kit = local_path(kit)
    host(kit)
    output = new_output(output, kit)
    source = local_path(model_source) if model_source is not None else None
    if source is not None:
        require(source.is_dir() and not output.is_relative_to(source)
                and not source.is_relative_to(output), "Keep model input and new output separate.")
    deadline = time.monotonic() + OPERATION_SECONDS
    record, kit_sha = kit_record(kit)
    print(text(language, "verify"), flush=True)
    verify_kit(kit, record, deadline=deadline)
    output.parent.mkdir(parents=True, exist_ok=True)
    parent = local_path(output.parent)
    parent_identity = parent.stat().st_dev, parent.stat().st_ino
    required = sum(record["files"][name]["bytes"] for name in record["install_files"])
    required += sum(row[4] for row in ASSETS) + RESERVE
    require(shutil.disk_usage(parent).free >= required, "Insufficient space for the new complete installation.")
    stage = Path(tempfile.mkdtemp(prefix=".musicgen-setup-", dir=parent))
    stage_identity = stage.stat().st_dev, stage.stat().st_ino
    try:
        print(text(language, "copy"), flush=True)
        for name in record["install_files"]:
            copy_file(kit / relative(name), stage / relative(name), record["files"][name], deadline=deadline)
        for index, row in enumerate(record["assets"], 1):
            target = stage / relative(row["path"])
            if source is None:
                download_asset(row, target, deadline=deadline)
            else:
                copy_file(source / relative(row["path"]), target, row, deadline=deadline)
            print(text(language, "asset", number=index, name=row["source_filename"]), flush=True)
        hub = stage / "hf-cache/hub"
        refs = hub / "models--t5-base/refs"
        refs.mkdir(parents=True, exist_ok=True)
        (refs / "main").write_text(T5_REVISION, encoding="ascii")
        (hub / "version.txt").write_text("1", encoding="ascii")
        write_json(stage / "owner-setup-receipt.json", {
            "schema": 1, "kit_manifest_sha256": kit_sha,
            "runtime_source_lock_sha256": RUNTIME_LOCK_SHA, "assets": record["assets"],
            "personal_noncommercial_accepted": True, "reviewed_runtime_and_checkpoint_accepted": True,
            "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
            "inference": "NOT_RUN", "registration_changed": False,
            "public_redistribution": "NOT_AUTHORIZED_BY_THIS_SETUP"})
        print(text(language, "seal"), flush=True)
        files = {name: digest(path, deadline=deadline)[0]
                 for name, path in sorted(inventory(stage).items())}
        manifest = {"schema_version": 1, "engine": "musicgen",
                    "model_id": "facebook/musicgen-small", "revision": MODEL_REVISION,
                    "license": "CC-BY-NC-4.0", "license_accepted": True,
                    "trusted_weights": True, "personal_noncommercial": True, "files": files,
                    "settings": {"source_revision": AUDIOCRAFT_REVISION, "device": "cpu",
                                 "python": "runtime/python.exe", "timeout_seconds": 600}}
        manifest_sha = write_json(stage / "local-model.json", manifest, compact=True)
        require(kit_record(kit)[1] == kit_sha, "The source kit identity changed.")
        require((local_path(parent).stat().st_dev, parent.stat().st_ino) == parent_identity,
                "The output parent changed.")
        require((local_path(stage).stat().st_dev, stage.stat().st_ino) == stage_identity,
                "The owned preparation directory changed.")
        require(not os.path.lexists(output), "The final output appeared during preparation.")
        # This setup acts only on Windows, where rename refuses an existing
        # destination. The source is our complete, closed private stage.
        os.rename(stage, output)
        checked = inventory(output, excluded=("local-model.json",))
        require(set(checked) == set(files), "The final installation inventory changed.")
        for name, path in checked.items():
            require(digest(path, deadline=deadline)[0] == files[name],
                    "Final installed file changed: " + name)
        require(read_json(output / "local-model.json")[1] == manifest_sha,
                "The final model manifest changed.")
        return {"status": "PREPARED", "manifest": str(output / "local-model.json"),
                "manifest_sha256": manifest_sha, "files": len(files),
                "kit_manifest_sha256": kit_sha, "inference": "NOT_RUN", "registration_changed": False}
    finally:
        if os.path.lexists(stage):
            info = stage.lstat()
            if (info.st_dev, info.st_ino) == stage_identity and stat.S_ISDIR(info.st_mode):
                shutil.rmtree(stage)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).absolute().parents[1])
    parser.add_argument("--output", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--download", action="store_true")
    source.add_argument("--model-source", type=Path)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--accept-personal-noncommercial", action="store_true")
    parser.add_argument("--ui-language", choices=("uk", "en"), default="uk")
    args = parser.parse_args(argv)
    language = args.ui_language
    try:
        kit = local_path(args.kit)
        record, _ = kit_record(kit)
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Resonance/runtimes"
        default = base / ("musicgen-small-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
        output = new_output(args.output if args.output is not None else default, kit)
        print(text(language, "title"))
        print(text(language, "runtime"))
        print(text(language, "output", path=output))
        print(text(language, "local", path=args.model_source) if args.model_source else
              text(language, "download", bytes=sum(row[4] for row in ASSETS)))
        print(text(language, "consent"))
        print(text(language, "private"))
        if args.interactive:
            if input(text(language, "confirm")).strip() != "YES":
                print(text(language, "cancel"))
                return 0
        elif not args.download and args.model_source is None:
            print(text(language, "plan"))
            print(text(language, "actions"))
            return 0
        else:
            require(args.accept_personal_noncommercial,
                    "Explicit reviewed-runtime/checkpoint and personal noncommercial acceptance is required.")
        report = prepare(kit, output, model_source=args.model_source, language=language)
        print(text(language, "ready"))
        print(text(language, "manifest", path=report["manifest"]))
        for key in ("profile", "audio", "first", "move"):
            print(text(language, key))
        print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
        return 0
    except EOFError:
        print(text(language, "cancel"))
        return 0
    except KeyboardInterrupt:
        print(text(language, "interrupted"), file=sys.stderr)
        return 130
    except Exception as error:
        print(text(language, "failed", kind=type(error).__name__, error=str(error)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
