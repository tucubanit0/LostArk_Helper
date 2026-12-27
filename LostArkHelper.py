"""Punto de entrada para PyInstaller."""
import multiprocessing
import sys

from lostark_helper.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
