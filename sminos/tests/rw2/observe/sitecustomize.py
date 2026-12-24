"""Only on the fixture children's PYTHONPATH. Observe production modules *after*
their normal load: the uplink's through sminos.sibling_module (which binds
sminos to __main__ first), the bridge's by sminos_cli's own import statement."""
import builtins
import importlib
import os
import sys

if "RW2_ROOT" in os.environ and ("uplink" in sys.argv or "probe" in sys.argv or "bridge" in sys.argv):
    WANTED = "sminos_bridge" if "bridge" in sys.argv else "sminos_uplink"
    where, name = (builtins, "__import__") if WANTED == "sminos_bridge" else (importlib, "import_module")
    original = getattr(where, name)

    def loaded(module_name, *args, **kwargs):
        module = original(module_name, *args, **kwargs)
        if module_name == WANTED:
            setattr(where, name, original)
            import witness
            getattr(witness, "bridge" if WANTED == "sminos_bridge" else "uplink")(module)
        return module

    setattr(where, name, loaded)
