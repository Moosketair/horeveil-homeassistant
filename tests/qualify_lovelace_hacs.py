"""Run the archive installer from a local official HACS 2.0.5 zip, offline."""
import argparse
import ast
import asyncio
from hashlib import sha256
from io import BytesIO
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "custom_components/horeveil"
BASE = "7dbcd2dd624a"
HACS_SHA256 = "97be6b824a4f38e683728cc6dd72367f6b8bad0a43428b1b3b987a3087adf413"


async def check(official):
    # Execute the shipped method with a loopback fixture for the release archive.
    distribution = official.read_bytes()
    if sha256(distribution).hexdigest() != HACS_SHA256:
        raise ValueError("Expected the pinned official HACS 2.0.5 archive")
    with zipfile.ZipFile(BytesIO(distribution)) as release:
        module = ast.parse(release.read("repositories/base.py"))
    method = next(n for n in ast.walk(module) if isinstance(n, ast.AsyncFunctionDef)
                  and n.name == "download_repository_zip")
    env = dict(zipfile=zipfile, tempfile=tempfile, os=os, shutil=shutil, HacsException=RuntimeError,
               github_archive=lambda **kwargs: "local-fixture")
    exec(compile(ast.Module(body=[method], type_ignores=[]), "HACS/repositories/base.py", "exec"), env)
    baseline = subprocess.check_output(["git","archive","--format=zip","--prefix=repo/",BASE,PACKAGE], cwd=ROOT)
    current = BytesIO()
    files = [p for p in (ROOT/PACKAGE).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    with zipfile.ZipFile(current,"w") as archive:
        for path in files:
            archive.write(path,"repo/"+path.relative_to(ROOT).as_posix())
    with tempfile.TemporaryDirectory(prefix="horeveil-hacs-") as directory:
        destination = Path(directory)/PACKAGE
        async def download(*args, **kwargs):
            return archive_bytes
        async def save(path, data):
            Path(path).write_bytes(data)
            return True
        repo = SimpleNamespace(ref="local",data=SimpleNamespace(full_name="local/horeveil"),
                               hacs=SimpleNamespace(hass=SimpleNamespace(async_add_executor_job=asyncio.to_thread),
                                                    async_download_file=download,async_save_file=save),
                               repository_manifest=SimpleNamespace(filename="release.zip"),
                               content=SimpleNamespace(path=SimpleNamespace(local=destination,remote=PACKAGE)),
                               logger=logging.getLogger(__name__),string="horeveil")
        for stage, archive_bytes in [("fresh",current.getvalue()),("beta.2",baseline),("05.A",current.getvalue())]:
            if stage == "beta.2":
                destination = Path(directory)/"upgrade"/PACKAGE
                repo.content.path.local = destination
            await env["download_repository_zip"](repo)
            assert (destination/"manifest.json").is_file()
            if stage=="beta.2":
                assert not (destination/"frontend").exists()
            else:
                for path in files:
                    assert (destination/path.relative_to(ROOT/PACKAGE)).read_bytes()==path.read_bytes()
        print(f"PASS HACS 2.0.5 installer, fresh and beta.2 -> candidate, {len(files)} files, HACS zip SHA256 {sha256(official.read_bytes()).hexdigest()}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hacs_zip",type=Path)
    asyncio.run(check(parser.parse_args().hacs_zip))
