"""
Instala os launchd jobs para automação local dos ingests (macOS).

Uso:
  python scripts/setup_launchd.py               # instala todos os jobs
  python scripts/setup_launchd.py --uninstall   # remove todos os jobs
  python scripts/setup_launchd.py --status      # mostra estado atual

Os plists são copiados para ~/Library/LaunchAgents/ com os caminhos corretos
substituídos (REPO, PYTHON, SQLITE_PATH).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import xml.sax.saxutils
from pathlib import Path

_SAFE_PATH = re.compile(r'^[/\w.\- ]+$')

REPO = Path(__file__).parents[1].resolve()
PLIST_DIR = REPO / "scripts" / "launchd"
LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
LOGS_DIR = REPO / "logs"

JOBS = [
    "com.cmf-research.ingest-hechos",
    "com.cmf-research.ingest-art20",
    "com.cmf-research.ingest-sanciones",
    "com.cmf-research.ingest-actas",
    "com.cmf-research.ingest-financials",
]


def get_python() -> str:
    return sys.executable


def get_sqlite_path() -> str:
    env_path = REPO / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("SQLITE_PATH="):
                return line.partition("=")[2].strip()
    return str(REPO / "data" / "cmf_research.db")


def install(args):
    LAUNCH_AGENTS.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    python = get_python()
    sqlite_path = get_sqlite_path()

    for label, val in [("REPO", str(REPO)), ("PYTHON", python), ("SQLITE_PATH", sqlite_path)]:
        if not _SAFE_PATH.match(val):
            print(f"ERRO: {label} contém caracteres inválidos: {val!r}", file=sys.stderr)
            sys.exit(1)

    print(f"Repo:        {REPO}")
    print(f"Python:      {python}")
    print(f"SQLite:      {sqlite_path}")
    print()

    installed = []
    for job in JOBS:
        src = PLIST_DIR / f"{job}.plist"
        if not src.exists():
            print(f"  SKIP {job} (plist não encontrado)")
            continue

        dst = LAUNCH_AGENTS / f"{job}.plist"

        content = src.read_text(encoding="utf-8")
        content = content.replace("__REPO__", xml.sax.saxutils.escape(str(REPO)))
        content = content.replace("__PYTHON__", xml.sax.saxutils.escape(python))
        content = content.replace("__SQLITE_PATH__", xml.sax.saxutils.escape(sqlite_path))

        dst.write_text(content, encoding="utf-8")

        # Unload first (ignore errors if not loaded)
        subprocess.run(["launchctl", "unload", str(dst)], capture_output=True)
        result = subprocess.run(["launchctl", "load", str(dst)], capture_output=True, text=True)

        if result.returncode == 0:
            print(f"  OK  {job}")
            installed.append(job)
        else:
            print(f"  ERR {job}: {result.stderr.strip()}", file=sys.stderr)

    print(f"\n{len(installed)}/{len(JOBS)} jobs instalados em {LAUNCH_AGENTS}")


def uninstall(args):
    removed = 0
    for job in JOBS:
        dst = LAUNCH_AGENTS / f"{job}.plist"
        if dst.exists():
            subprocess.run(["launchctl", "unload", str(dst)], capture_output=True)
            dst.unlink()
            print(f"  Removido: {job}")
            removed += 1
        else:
            print(f"  Não instalado: {job}")
    print(f"\n{removed} job(s) removidos.")


def status(args):
    for job in JOBS:
        dst = LAUNCH_AGENTS / f"{job}.plist"
        installed = "instalado" if dst.exists() else "não instalado"
        result = subprocess.run(
            ["launchctl", "list", job],
            capture_output=True, text=True,
        )
        loaded = "carregado" if result.returncode == 0 else "não carregado"
        print(f"  {job}: {installed}, {loaded}")

        log = LOGS_DIR / f"{job.replace('com.cmf-research.', '')}.log"
        if log.exists():
            # Show last line of log
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            if lines:
                print(f"    último log: {lines[-1][:100]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--uninstall", action="store_true", help="Remove todos os jobs")
    group.add_argument("--status", action="store_true", help="Mostra estado atual")
    args = parser.parse_args()

    if args.uninstall:
        uninstall(args)
    elif args.status:
        status(args)
    else:
        install(args)


if __name__ == "__main__":
    main()
