"""Initialise an empty Docker bind mount and run the application without root."""

import os
from pathlib import Path
import pwd
import sys

data = Path(os.environ["HUB_DATA"])
account = pwd.getpwnam("neuralforge")
os.umask(0o077)
if os.geteuid() == 0:
    if data.stat().st_uid == 0 and not any(data.iterdir()):
        data.chmod(0o700)
        os.chown(data, account.pw_uid, account.pw_gid)
    os.setgroups([])
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)
if not os.access(data, os.W_OK | os.X_OK):
    sys.exit(
        "Cannot write /app/var. Set APP_UID and APP_GID to match the owner and rebuild."
    )
os.execvp(sys.argv[1], sys.argv[1:])
