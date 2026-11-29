"""Asset-local output files. Pin directories while staging and publishing writes."""

from __future__ import annotations

import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator


class OutputError(ValueError):
    pass


@contextmanager
def output_directory(asset: Path, directory: Path, *, create: bool = True) -> Iterator[int]:
    relative = directory.relative_to(asset)
    if ".." in relative.parts:
        raise OutputError(f"output escapes asset directory: {directory}")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        fd = os.open(asset, flags)
    except OSError:
        if asset.is_symlink():
            raise OutputError(f"asset directory is a symlink: {asset}") from None
        raise
    try:
        for part in relative.parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                child = os.open(part, flags, dir_fd=fd)
            except OSError:
                reject_symlink(fd, part)
                raise
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def reject_symlink(directory: int, name: str) -> None:
    try:
        mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
    except FileNotFoundError:
        return
    if stat.S_ISLNK(mode):
        raise OutputError(f"output is a symlink: {name}")


@contextmanager
def atomic_output(asset: Path, path: Path) -> Iterator[BinaryIO]:
    with output_directory(asset, path.parent) as directory:
        reject_symlink(directory, path.name)
        temporary = f".sprite-{secrets.token_hex(16)}.tmp"
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                yield stream
            reject_symlink(directory, path.name)
            os.replace(temporary, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError:
                pass
