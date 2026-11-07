"""Short-lived process coordination; lock files contain no memory or project data."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import tempfile

@contextmanager
def project_lock(root: Path, purpose: str):
    directory = Path(tempfile.gettempdir()) / f'sula-locks-{os.getuid()}'
    directory.mkdir(mode=0o700, exist_ok=True)
    st = directory.lstat()
    if not directory.is_dir() or directory.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RuntimeError(f'unsafe lock directory: {directory}')
    key = hashlib.sha256(f'{root.resolve()}\0{purpose}'.encode()).hexdigest()
    flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(directory / key, flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
