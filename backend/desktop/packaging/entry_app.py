"""Ponto de entrada do NewsSearchApp.exe (host, janelas, widget, --selftest)."""
import sys

from desktop.host import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
