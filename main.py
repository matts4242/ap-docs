"""
Convenience entry point for running the pipeline from the project root.

Identical to `python -m ap_docs` — exists so people can run:
    python main.py
    python main.py --no-email --no-qbo

See ap_docs/__main__.py for the full CLI definition.
"""

from ap_docs.__main__ import main

if __name__ == "__main__":
    main()
