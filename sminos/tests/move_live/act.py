"""`act <agent> <step> [<seconds>]` (bin/act): what an agent ran, when, on which machine, begun and ended, so that a
command run twice, cut, or lost can be counted. The log is under the root, beside the work: a move leaves it."""
import os
import sys
import time
import uuid

import common as C

root = os.environ["RIG_ROOT"]
agent, step, secs = sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0
sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "none")
row = {"id": uuid.uuid4().hex, "agent": agent, "step": step, "host": C.me(root).get("name"), "pid": os.getpid()}
path = os.path.join(root, "acts", sid + ".jsonl")
C.append(path, {**row, "at": time.time(), "what": "begun"})
time.sleep(secs)
C.append(path, {**row, "at": time.time(), "what": "ended"})
print("%s %s done" % (agent, step))
