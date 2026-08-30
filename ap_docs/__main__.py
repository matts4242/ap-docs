"""
Entry point for `python -m ap_docs`.

Usage:
    python -m ap_docs
    python -m ap_docs --no-email
    python -m ap_docs --no-qbo
    python -m ap_docs --no-email --no-notify --no-qbo
    python -m ap_docs --help
"""

import argparse
import logging

from ap_docs.pipeline import run


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ap_docs",
        description="AP-Docs — accounts payable invoice automation pipeline",
    )
    parser.add_argument(
        "--no-email",
        action="store_true",
        help="Skip IMAP email ingestion (use PDFs already in data/inbox/)",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Skip approver notification emails",
    )
    parser.add_argument(
        "--no-qbo",
        action="store_true",
        help="Skip QuickBooks Online sync",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug-level logging",
    )

    args = parser.parse_args()
    _configure_logging(args.verbose)
    run(
        skip_email=args.no_email,
        skip_notify=args.no_notify,
        skip_qbo=args.no_qbo,
    )


if __name__ == "__main__":
    main()
