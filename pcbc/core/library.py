import os
import sys


def register_library(path):
    p = os.path.abspath(path)
    if p not in sys.path:
        sys.path.insert(0, p)
    return p
