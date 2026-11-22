#!/usr/bin/env python3
"""Refresh the checked-in corpus; delegates to import_corpus's safe CLI."""
from import_corpus import main

if __name__ == "__main__":
    raise SystemExit(main())
