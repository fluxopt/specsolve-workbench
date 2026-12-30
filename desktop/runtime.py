"""Make ``runtime/``, the Python that is packed with the app, with the workbench and the locked version of all it needs.

    npm run runtime

It is a Python that runs from wherever it is copied to, for the system and the
processor that this runs on.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = '3.14'
HERE = Path(__file__).parent
REPOSITORY = HERE.parent
RUNTIME = HERE / 'runtime'
WINDOWS = sys.platform == 'win32'

#: How a terminal, or an agent in a draft, calls the workbench of the app. What pip writes names the folder it was made in.
COMMANDS = {
    'workbench.cmd': '@"%~dp0python.exe" -m workbench.cli %*\r\n',
    'bin/workbench': '#!/bin/sh\nexec "$(dirname "$0")/python3" -m workbench.cli "$@"\n',
}


#: What is only there to develop with, to make windows of Python's own, or to put Python into another program.
NOT_NEEDED = (
    *('include', 'libs', 'share', 'tcl', 'Scripts', 'lib/libpython*', 'lib/pkgconfig'),
    *('lib/*tcl*', 'lib/tk*', 'lib/thread*', 'lib/itcl*'),
    *('**/idlelib', '**/tkinter', '**/turtledemo', '**/ensurepip', '**/site-packages/pip*'),
)


def uv(*command: object) -> str:
    done = subprocess.run(['uv', *map(str, command)], cwd=REPOSITORY, check=True, stdout=subprocess.PIPE, text=True)
    return done.stdout


def remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def trim() -> None:
    """Leave out what never runs, and every link, since Tauri packs a copy of the file that a link is to."""
    for pattern in NOT_NEEDED:
        for path in list(RUNTIME.glob(pattern)):
            remove(path)
    if not WINDOWS:
        python = (RUNTIME / 'bin' / 'python3').resolve().rename(RUNTIME / 'python3')
        remove(RUNTIME / 'bin')
        (RUNTIME / 'bin').mkdir()
        python.rename(RUNTIME / 'bin' / 'python3')
    for path in list(RUNTIME.rglob('*')):
        if path.is_symlink():
            remove(path)


def sign(identity: str) -> None:
    """Sign every program and library for macOS. Tauri signs its own program alone, and Apple wants all of them signed."""
    kinds = {b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe'}
    files = [path for path in RUNTIME.rglob('*') if path.is_file() and path.read_bytes()[:4] in kinds]
    how = ('--force', '--timestamp', '--options', 'runtime', '--sign', identity)
    for start in range(0, len(files), 100):
        subprocess.run(['codesign', *how, *files[start : start + 100]], check=True)


def main() -> None:
    if not (REPOSITORY / 'src' / 'workbench' / 'page' / 'index.html').is_file():
        sys.exit('The page is not built. Build it first, with `npm run build` in page/')
    shutil.rmtree(RUNTIME, ignore_errors=True)
    with tempfile.TemporaryDirectory() as made:
        work = Path(made)
        uv('python', 'install', VERSION, '--install-dir', work / 'python', '--no-bin')
        (python,) = (
            one
            for one in (work / 'python').iterdir()
            if one.is_dir() and not one.is_symlink() and one.name.startswith('cpython')
        )
        shutil.copytree(python, RUNTIME, symlinks=True)
        program = RUNTIME / ('python.exe' if WINDOWS else 'bin/python3')
        uv(
            'export',
            '--frozen',
            '--no-dev',
            '--no-emit-project',
            '--no-hashes',
            '--quiet',
            '--output-file',
            work / 'needs.txt',
        )
        uv('build', '--wheel', '--quiet', '--out-dir', work / 'wheel')
        (wheel,) = (work / 'wheel').glob('*.whl')
        install = ('pip', 'install', '--quiet', '--python', program, '--break-system-packages', '--link-mode', 'copy')
        uv(*install, '--requirement', work / 'needs.txt')
        uv(*install, '--no-deps', wheel)
    trim()
    for name, text in COMMANDS.items():
        if name.endswith('.cmd') == WINDOWS:
            (RUNTIME / name).write_text(text, newline='')
            (RUNTIME / name).chmod(0o755)
    # Nothing is written into the app once it is installed, or it would no longer be what was signed.
    compiled = [program, '-m', 'compileall', '-q', '-j', '0', '--invalidation-mode', 'unchecked-hash', RUNTIME]
    subprocess.run(compiled, check=False, stdout=subprocess.DEVNULL, env=os.environ | {'PYTHONNOUSERSITE': '1'})
    if identity := os.environ.get('APPLE_SIGNING_IDENTITY'):
        sign(identity)
    subprocess.run([program, '-B', '-c', 'import workbench.cli'], check=True, cwd=HERE)


if __name__ == '__main__':
    main()
