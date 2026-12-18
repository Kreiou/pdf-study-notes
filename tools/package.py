#!/usr/bin/env python3
"""Produce repository and standalone skill ZIPs without private working files."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {"README.md", "CHANGELOG.md", "PROMPT.md", "LICENSE", "VERIFICATION.md", "requirements-dev.txt", ".gitignore"}
TREES = {"pdf-study-notes", "tests", "examples", "tools", ".github"}


def package(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    repo_zip = out / "pdf-study-notes-repository.zip"
    skill_zip = out / "pdf-study-notes-skill.zip"
    for required in ROOT_FILES:
        if not (ROOT / required).is_file():
            raise ValueError(f"Missing required repository file: {required}")
    files = []
    for file in ROOT.rglob("*"):
        if not file.is_file():
            continue
        relative = file.relative_to(ROOT)
        if "__pycache__" in relative.parts or file.suffix in (".pyc", ".pyo"):
            continue
        if (len(relative.parts) == 1 and relative.name in ROOT_FILES) or relative.parts[0] in TREES:
            files.append((file, relative))
    with ZipFile(repo_zip, "w", ZIP_DEFLATED) as archive:
        for file, relative in sorted(files):
            archive.write(file, (Path("pdf-study-notes") / relative).as_posix())
    with ZipFile(skill_zip, "w", ZIP_DEFLATED) as archive:
        for file, relative in sorted(files):
            if relative.parts[0] == "pdf-study-notes":
                archive.write(file, relative.as_posix())
        archive.write(ROOT / "LICENSE", "pdf-study-notes/LICENSE")
    for path in (repo_zip, skill_zip):
        with ZipFile(path) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"Corrupt archive: {path}")
        print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist")
    package(parser.parse_args().out)
