"""Preferences for a chat's opt-in tutor mode and local notes."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from .dialog_session import MAX_BRIEF_BYTES, Project, parse_projects

PROJECTS_DIR = Path.home() / ".config/rika/projects"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.json", re.ASCII)


@dataclass(frozen=True)
class TutorPreference:
    mode: str
    filename: str | None = None

    def __post_init__(self) -> None:
        if self.mode not in {"plain", "demo", "custom"}:
            raise ValueError("invalid tutor mode")
        if self.mode == "custom":
            if not isinstance(self.filename, str) or not NAME.fullmatch(self.filename):
                raise ValueError("expected a local JSON filename, not a path")
        elif self.filename is not None:
            raise ValueError("filename is only allowed in custom mode")


def load_custom_projects(filename: str, directory: Path = PROJECTS_DIR) -> tuple[Project, ...]:
    TutorPreference("custom", filename)
    flags = os.O_NOFOLLOW
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | flags)
    try:
        # Don't follow links or wait on special files in the local notes directory.
        fd = os.open(filename, os.O_RDONLY | os.O_NONBLOCK | flags, dir_fd=directory_fd)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError("expected a regular notes file")
            return parse_projects(f.read(MAX_BRIEF_BYTES + 1))
    finally:
        os.close(directory_fd)
