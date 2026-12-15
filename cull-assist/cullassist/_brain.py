"""Mother's inbox writer (shared/brain_inbox.py): beside cull_assist.py once installed, in shared/ in the repo."""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _where in (os.path.join(_HERE, ".."), os.path.join(_HERE, "..", "..", "shared")):
    if os.path.isfile(os.path.join(_where, "brain_inbox.py")):
        sys.path.insert(0, os.path.abspath(_where))
        break

from brain_inbox import (action, app_json, connected_dir, hand_over, lesson, load_json, now_iso,  # noqa: E402,F401
                         own_dir, save_json)
