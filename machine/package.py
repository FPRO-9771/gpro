"""The agent package: what is installed on the shop laptop.

The site builds it from its own files and publishes it under ``/agent/``; the
install script unpacks it. It holds:

- all of ``machine/`` and ``opcore/``;
- from the rest of the repository, only the modules those import (today a few
  files of ``src/``), found by reading the imports. The packages they sit in
  are given empty ``__init__.py`` files, because GPRO's own load the whole
  G-code engine, which the agent does not need;
- ``machine/server/VERSION``, the package's version.

It never holds the machine key, which is not in the repository at all.

**The version is a hash of every file in the package,** so it changes only
when what is installed would change: a fix to a web page is not a new agent.

Imports: the standard library only. The site imports this module.
"""
import ast
from dataclasses import dataclass
import gzip
import hashlib
import io
from pathlib import Path
import tarfile
from typing import Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parents[1]

# Taken whole.
WHOLE = ('machine', 'opcore')
# Kinds of file that are part of the agent.
KINDS = ('.py', '.json', '.txt')
# Where the version is written in the package, read by machine/server/__init__.py.
VERSION_FILE = 'machine/server/VERSION'
# What the agent needs installed beside it.
REQUIREMENTS_FILE = 'machine/requirements.txt'
ARCHIVE_NAME = 'gpro-machine-agent.tar.gz'
# The scripts a person pastes a line to run. They are served beside the package,
# not in it: a fix to one is not a new agent.
SCRIPTS = ('install.sh', 'uninstall.sh')
SCRIPT_FOLDER = 'machine/server/platform'
SITE_MARK = '__SITE__'
VERSION_LENGTH = 12


@dataclass(frozen=True)
class AgentPackage:
    version: str
    files: Dict[str, bytes]   # by path in the package, forward slashes
    archive: bytes            # the same files as a .tar.gz


def build(root: Path = ROOT) -> AgentPackage:
    """The package for the files under ``root``. The same files give the same
    bytes, whenever and wherever it is built."""
    files = package_files(root)
    version = version_of(files)
    files[VERSION_FILE] = (version + '\n').encode()
    return AgentPackage(version=version, files=files, archive=_archive(files))


def package_files(root: Path = ROOT) -> Dict[str, bytes]:
    """Every file of the package but its version, by path."""
    files: Dict[str, bytes] = {}
    for folder in WHOLE:
        for path in sorted((root / folder).rglob('*')):
            if path.is_file() and path.suffix in KINDS and '__pycache__' not in path.parts:
                files[path.relative_to(root).as_posix()] = path.read_bytes()
    files.pop(VERSION_FILE, None)
    for module in _borrowed(root, files):
        path = _module_file(root, module)
        files[path.relative_to(root).as_posix()] = path.read_bytes()
        # The packages it sits in, empty
        for parent in list(path.relative_to(root).parents)[:-1]:
            files[(parent / '__init__.py').as_posix()] = b''
    return dict(sorted(files.items()))


def version_of(files: Dict[str, bytes]) -> str:
    """A hash of every path and every file."""
    digest = hashlib.sha256()
    for name in sorted(files):
        if name == VERSION_FILE:
            continue
        digest.update(name.encode() + b'\0')
        digest.update(hashlib.sha256(files[name]).digest())
    return digest.hexdigest()[:VERSION_LENGTH]


# --- What the agent imports from the rest of the repository ---

def _borrowed(root: Path, files: Dict[str, bytes]) -> List[str]:
    """The modules outside ``machine/`` and ``opcore/`` that the package needs,
    and the ones those need in turn."""
    found: Set[str] = set()
    waiting = [(name, content) for name, content in files.items() if name.endswith('.py')]
    while waiting:
        name, content = waiting.pop()
        for module in _imports(_module_name(name), name.endswith('__init__.py'), content):
            if module.split('.')[0] in WHOLE or module in found:
                continue
            path = _module_file(root, module)
            if path is None:
                continue
            found.add(module)
            waiting.append((path.relative_to(root).as_posix(), path.read_bytes()))
    return sorted(found)


def _module_name(path: str) -> str:
    parts = path[:-len('.py')].split('/')
    return '.'.join(parts[:-1] if parts[-1] == '__init__' else parts)


def _module_file(root: Path, module: str) -> Optional[Path]:
    """The file of a module of this repository. None for a package (taken as
    empty), and for anything that is not ours."""
    path = root.joinpath(*module.split('.')).with_suffix('.py')
    return path if path.is_file() else None


def _imports(module: str, is_package: bool, content: bytes) -> Iterable[str]:
    """Every name a file might be importing a module by, absolute."""
    package = module.split('.') if is_package else module.split('.')[:-1]
    for node in ast.walk(ast.parse(content)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module.split('.') if node.module else []
            if node.level:
                base = package[:len(package) - (node.level - 1)] + base
            if base:
                yield '.'.join(base)
            # "from package import module"
            for alias in node.names:
                yield '.'.join(base + [alias.name])


# --- The archive ---

def _archive(files: Dict[str, bytes]) -> bytes:
    """A .tar.gz with nothing in it that differs from one build to the next."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size = len(files[name])
            info.mode = 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(files[name]))
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode='wb', mtime=0) as zipped:
        zipped.write(raw.getvalue())
    return packed.getvalue()


# --- The scripts ---

def script(name: str, site: str, root: Path = ROOT) -> str:
    """An install or uninstall script, with the site it is served from filled in."""
    if name not in SCRIPTS:
        raise KeyError(name)
    return (root / SCRIPT_FOLDER / name).read_text().replace(SITE_MARK, site.rstrip('/'))
