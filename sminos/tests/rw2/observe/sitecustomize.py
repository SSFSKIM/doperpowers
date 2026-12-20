"""Only on the fixture children's PYTHONPATH. Observe production modules *after*
their normal load (sminos.sibling_module binds sminos to __main__ first)."""
import importlib
import os
import sys

if "RW2_ROOT" in os.environ and ("uplink" in sys.argv or "probe" in sys.argv or "bridge" in sys.argv):
    original = importlib.import_module

    def loaded(name, *args, **kwargs):
        module = original(name, *args, **kwargs)
        if name == ("sminos_bridge" if "bridge" in sys.argv else "sminos_uplink"):
            importlib.import_module = original
            import witness
            if name == "sminos_bridge":
                witness.bridge(module)
            else:
                witness.uplink(module)
        return module

    importlib.import_module = loaded
