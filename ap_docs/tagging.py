"""
GL code and cost-center tagging.

Rules live in data/gl_rules.csv — a non-engineer can open it in Excel,
add a row for a new vendor, and save without touching any Python.

Matching is case-insensitive substring in either direction:
  - Rule "Northwind" matches vendor "Northwind Office Supply" ✓
  - Rule "Northwind Office Supply" matches extracted "Northwind" ✓

Rules are evaluated in file order; the first match wins. Put narrow,
specific rules above broad catch-alls.

Vendor fragments shorter than MIN_MATCH_LEN are skipped to prevent a
stray two-letter abbreviation from substring-matching everything.

Anything not matched is returned with matched=False, and the pipeline
routes those invoices to needs_review rather than assigning a wrong code.
"""

import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ap_docs.config import GL_RULES_PATH

logger = logging.getLogger(__name__)

MIN_MATCH_LEN = 4  # ignore rules shorter than this many characters


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GLRule:
    vendor_match:   str
    gl_code:        str
    gl_description: str
    cost_center:    str


@dataclass
class TagResult:
    gl_code:            Optional[str] = None
    gl_description:     Optional[str] = None
    cost_center:        Optional[str] = None
    matched_rule_vendor: Optional[str] = None

    @property
    def matched(self) -> bool:
        return self.gl_code is not None


# ---------------------------------------------------------------------------
# Rules loader
# ---------------------------------------------------------------------------

def load_rules(path: Path = GL_RULES_PATH) -> list[GLRule]:
    """
    Load GL tagging rules from a CSV file.

    Expected columns: vendor_match, gl_code, gl_description, cost_center
    Lines beginning with '#' are treated as comments and ignored.
    Missing or malformed rows are skipped with a warning.
    """
    if not path.exists():
        logger.warning("GL rules file not found at %s. No GL codes will be assigned.", path)
        return []

    rules: list[GLRule] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            # Skip comment rows (DictReader won't skip them automatically)
            if row.get("vendor_match", "").strip().startswith("#"):
                continue
            try:
                rules.append(GLRule(
                    vendor_match   = row["vendor_match"].strip(),
                    gl_code        = row["gl_code"].strip(),
                    gl_description = row["gl_description"].strip(),
                    cost_center    = row["cost_center"].strip(),
                ))
            except KeyError as e:
                logger.warning("Skipping malformed GL rule row (missing column %s): %s", e, row)

    logger.debug("Loaded %d GL rules from %s", len(rules), path)
    return rules


# ---------------------------------------------------------------------------
# Tag lookup
# ---------------------------------------------------------------------------

def suggest_tag(vendor: Optional[str], rules: list[GLRule]) -> TagResult:
    """
    Match vendor name against loaded GL rules.

    Returns a TagResult with matched=True and populated fields on a hit,
    or matched=False and all None fields when no rule applies.
    """
    if not vendor:
        return TagResult()

    vendor_lower = vendor.strip().lower()

    for rule in rules:
        rule_lower = rule.vendor_match.lower()
        if len(rule_lower) < MIN_MATCH_LEN:
            continue
        if rule_lower in vendor_lower or vendor_lower in rule_lower:
            logger.debug("GL match: '%s' → %s (%s)", vendor, rule.gl_code, rule.cost_center)
            return TagResult(
                gl_code            = rule.gl_code,
                gl_description     = rule.gl_description,
                cost_center        = rule.cost_center,
                matched_rule_vendor = rule.vendor_match,
            )

    logger.debug("No GL rule matched vendor: '%s'", vendor)
    return TagResult()
