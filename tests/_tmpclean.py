"""Every temporary folder a test run makes goes into one folder of its own, deleted when the run ends
(user, 2026-12-01: test runs had left ~33 000 folders / 15 GB in %TEMP% and filled drive C:).

Imported at the top of each test module, before anything makes a temp folder: tempfile's folder (and
TMP / TEMP for child processes) becomes %TEMP%\\am_testrun_<random>. At exit, leaked SQLite connections
and log files are closed first (Windows can't delete an open file), then the folder is deleted. What can't
be deleted then (a file still held) goes at the next run - folders of this app's runs older than
STALE_HOURS (another run of it may be going on now; other apps' runs are never touched).
"""
import atexit
import gc
import glob
import logging
import os
import shutil
import stat
import tempfile
import time

PREFIX = "am_testrun_"
STALE_HOURS = 6

_base = tempfile.gettempdir()


def _writable(func, path, _exc):
    try:
        os.chmod(path, stat.S_IWRITE)   # a file a test made read-only
        func(path)
    except OSError:
        pass


def _remove(path: str) -> None:
    shutil.rmtree(path, onexc=_writable)


for _old in glob.glob(os.path.join(_base, PREFIX + "*")):
    try:
        if time.time() - os.path.getmtime(_old) > STALE_HOURS * 3600:
            _remove(_old)
    except OSError:
        pass

RUN_DIR = tempfile.mkdtemp(prefix=PREFIX, dir=_base)
tempfile.tempdir = RUN_DIR
for _var in ("TMP", "TEMP", "TMPDIR"):
    os.environ[_var] = RUN_DIR


@atexit.register
def _cleanup() -> None:
    gc.collect()          # closes the SQLite connections tests left open
    logging.shutdown()    # and the apps' log files in their data folders
    tempfile.tempdir = None
    try:
        _remove(RUN_DIR)
    except OSError:
        pass
