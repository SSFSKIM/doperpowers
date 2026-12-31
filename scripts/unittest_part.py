#!/usr/bin/env python3
"""Runs one part of a unittest file: `unittest_part.py K/N <file.py | module> [argument...]`.

The file runs as itself, its own `unittest.main()` included, with every N-th test it loads, from the K-th on. Each test
is in exactly one part. A class's or a module's setup runs in every part that has a test of it.
"""
import os
import runpy
import sys
import unittest


def tests(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from tests(t)
        else:
            yield t


def main():
    part, target = sys.argv[1:3]
    k, n = map(int, part.split("/"))
    load = unittest.TestLoader.loadTestsFromModule

    def some(self, *args, **named):
        return self.suiteClass(list(tests(load(self, *args, **named)))[k - 1::n])

    unittest.TestLoader.loadTestsFromModule = some
    if target.endswith(".py"):
        sys.argv = [target] + sys.argv[3:]
        sys.path[0] = os.path.dirname(os.path.abspath(target))
        runpy.run_path(target, run_name="__main__")
    else:
        sys.path[0] = os.getcwd()
        unittest.main(module=None, argv=["unittest", target] + sys.argv[3:])


if __name__ == "__main__":
    main()
