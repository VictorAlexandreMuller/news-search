"""Ponto de entrada do NewsSearchUpdate.exe / NewsSearch-Repair.exe (só biblioteca padrão + updater.py)."""
import sys

from desktop.updater_app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
