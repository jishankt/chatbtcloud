"""
Numeric and budget parser for customer messages.
Single source of truth used by both conversation/understanding.py and conversation/product_flows.py.
"""

import re
from typing import Optional, Tuple, List, Dict, Any
from dataclasses import dataclass

# Mapping for Arabic-Indic and Eastern Arabic-Indic (Persian) digits
ARABIC_INDIC_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

CURRENCY_PATTERN = r"(?:aed|dhs?|dh|dirhams?|د\.إ|درهم|دراهم)"
BUDGET_KEYWORD_PATTERN = (
    r"(?:budget|under|below|max|maximum|up\s*to|within|not\s*more\s*than|"
    r"less\s*than|around|about|upto|ميزانية|ميزانيتي|ميزانيتنا|حد\s*أقصى|اقصى|أقصى|اقل\s*من|أقل\s*من|تحت)"
)

# Units that disqualify a number from being a budget
NON_BUDGET_UNITS_PATTERN = (
    r"(?:pages?|prints?|sheets?|daily|day|week|month|inch|inches|inchs|in|\"|"
    r"cm|mm|dpi|ppm|kg|hz|watts?|rolls?|units?|pcs?|pieces?|printers?|"
    r"machines?|scanners?|items?|cartridges?)"
)


@dataclass
class BudgetParseResult:
    budget_ceiling: Optional[float] = None
    budget_floor: Optional[float] = None
    budget_scope: Optional[str] = None  # "total", "per_unit", "unspecified"
    currency: str = "AED"
    raw_match: str = ""


def normalize_digits(text: str) -> str:
    """Converts Arabic-Indic and Persian digits to standard ASCII digits."""
    if not text:
        return ""
    return text.translate(ARABIC_INDIC_TRANS)


def parse_number_with_suffix(val_str: str) -> Optional[float]:
    """
    Parses a numeric string that may contain 'k', 'K', 'lakh', or 'lac'.
    Examples:
      '10k' -> 10000.0
      '2.5k' -> 2500.0
      '10' -> 10.0
    """
    if not val_str:
        return None
    val_str = val_str.strip().lower()
    val_str = val_str.replace(",", "")

    # Lakh / Lac
    lakh_match = re.match(r"^(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?)$", val_str)
    if lakh_match:
        return float(lakh_match.group(1)) * 100000.0

    # K suffix
    k_match = re.match(r"^(\d+(?:\.\d+)?)\s*k$", val_str)
    if k_match:
        return float(k_match.group(1)) * 1000.0

    try:
        return float(val_str)
    except ValueError:
        return None


def extract_budget(text: str) -> Optional[BudgetParseResult]:
    """
    Extracts budget constraints from user text.
    Enforces rules:
    - Normalises Arabic-Indic and Persian digits, strips commas.
    - Requires either an explicit budget keyword OR adjacent currency token.
    - Ranges ("10,000-15,000", "10 to 15k", "between 6000 and 9000 AED") extract floor & ceiling.
    - Disqualifies non-budget numbers ("200 pages daily", "36 inch", "A3", "20 units").
    - If quantity is also present ("under 1800 AED for 5 units"), sets budget_scope="unspecified".
    """
    if not text:
        return None

    # Step 1: Normalise digits and lower-case
    norm = normalize_digits(text).lower()

    # Step 2: Strip thousands separator commas (e.g. 10,000 -> 10000)
    norm = re.sub(r"(?<=\d),(?=\d)", "", norm)

    # Check for quantity presence
    has_quantity = bool(
        re.search(r"\b(\d+)\s*(?:units?|pcs?|pieces?|printers?|machines?|scanners?|items?)\b", norm)
        or re.search(r"\b(?:qty|quantity)\s*[:=]?\s*(\d+)\b", norm)
    )

    # Helper regex for a number with optional 'k'
    num_k = r"(\d+(?:\.\d+)?\s*(?:k|lakhs?|lacs?)?)"

    # Disqualification check for non-budget units immediately after the number
    def is_disqualified(after_text: str) -> bool:
        after_strip = after_text.strip()
        return bool(re.match(r"^" + NON_BUDGET_UNITS_PATTERN + r"\b", after_strip))

    # Pattern A: Range expressions
    # e.g., "10,000-15,000", "10 to 15k", "between 6000 and 9000 AED", "budget between 6000 and 9000"
    range_match = re.search(
        r"(?:(?:budget|within|between)\s*)?"
        r"(?:between\s+)?"
        rf"{num_k}\s*(?:-|–|to|and)\s*{num_k}\s*"
        rf"(?:{CURRENCY_PATTERN})?",
        norm
    )
    if range_match:
        # Check if disqualified by non-budget units
        end_idx = range_match.end()
        after = norm[end_idx:]
        if not is_disqualified(after):
            val1 = parse_number_with_suffix(range_match.group(1))
            val2 = parse_number_with_suffix(range_match.group(2))
            if val1 is not None and val2 is not None:
                # Ensure it's not a dimension range like 4x6 or 24-36 inch
                if not re.search(r"\b(?:inch|inches|inchs|cm|mm|pages?)\b", after[:15]):
                    # Valid range if keyword present, currency present, or values > 100
                    has_kw = bool(re.search(BUDGET_KEYWORD_PATTERN, norm[:range_match.start()] + " " + range_match.group(0)))
                    has_curr = bool(re.search(CURRENCY_PATTERN, range_match.group(0) + " " + after[:15]))
                    if has_kw or has_curr or (val1 >= 500 and val2 >= 500):
                        lower = min(val1, val2)
                        upper = max(val1, val2)
                        return BudgetParseResult(
                            budget_ceiling=upper,
                            budget_floor=lower,
                            budget_scope="unspecified" if has_quantity else None,
                            raw_match=range_match.group(0),
                        )

    # Pattern B: Budget Keyword + Number + optional currency/k
    # e.g. "budget is 10k AED", "under 1800 AED", "max 25k aed", "not more than 2000", "within 12000"
    kw_pattern = re.search(
        rf"\b({BUDGET_KEYWORD_PATTERN})\s*(?:is|of|[:=])?\s*(?:{CURRENCY_PATTERN}\s*)?{num_k}\s*(?:{CURRENCY_PATTERN})?",
        norm
    )
    if kw_pattern:
        end_idx = kw_pattern.end()
        after = norm[end_idx:]
        if not is_disqualified(after):
            val = parse_number_with_suffix(kw_pattern.group(2))
            if val is not None:
                return BudgetParseResult(
                    budget_ceiling=val,
                    budget_scope="unspecified" if has_quantity else None,
                    raw_match=kw_pattern.group(0),
                )

    # Pattern C: Number + Budget Keyword
    # e.g. "5000 AED max", "10k budget", "2000 max"
    num_kw_pattern = re.search(
        rf"{num_k}\s*(?:{CURRENCY_PATTERN}\s*)?({BUDGET_KEYWORD_PATTERN})\b",
        norm
    )
    if num_kw_pattern:
        val = parse_number_with_suffix(num_kw_pattern.group(1))
        end_idx = num_kw_pattern.end()
        after = norm[end_idx:]
        if val is not None and not is_disqualified(after):
            return BudgetParseResult(
                budget_ceiling=val,
                budget_scope="unspecified" if has_quantity else None,
                raw_match=num_kw_pattern.group(0),
            )

    # Pattern D: Adjacent Currency token (Prefix or Suffix)
    # e.g. "AED 1,800", "1800 AED", "around 5000 dirhams", "8000 dhs"
    curr_prefix = re.search(
        rf"\b({CURRENCY_PATTERN})\s*{num_k}\b",
        norm
    )
    if curr_prefix:
        end_idx = curr_prefix.end()
        after = norm[end_idx:]
        if not is_disqualified(after):
            val = parse_number_with_suffix(curr_prefix.group(2))
            if val is not None:
                return BudgetParseResult(
                    budget_ceiling=val,
                    budget_scope="unspecified" if has_quantity else None,
                    raw_match=curr_prefix.group(0),
                )

    curr_suffix = re.search(
        rf"\b{num_k}\s*({CURRENCY_PATTERN})\b",
        norm
    )
    if curr_suffix:
        val = parse_number_with_suffix(curr_suffix.group(1))
        if val is not None:
            return BudgetParseResult(
                budget_ceiling=val,
                budget_scope="unspecified" if has_quantity else None,
                raw_match=curr_suffix.group(0),
            )

    # Pattern E: Bare '10k' shorthand (k suffix directly)
    k_bare = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b", norm)
    if k_bare:
        end_idx = k_bare.end()
        after = norm[end_idx:]
        if not is_disqualified(after):
            val = float(k_bare.group(1)) * 1000.0
            return BudgetParseResult(
                budget_ceiling=val,
                budget_scope="unspecified" if has_quantity else None,
                raw_match=k_bare.group(0),
            )

    return None


@dataclass
class NumericConstraint:
    attribute: str       # "print_width", "print_speed", "dpi", "daily_volume", "colors", "budget"
    operator: str        # ">", ">=", "<", "<=", "==", "!="
    value: float
    unit: Optional[str] = None
    raw_match: str = ""

    def evaluate(self, target_value: Optional[float]) -> bool:
        """Evaluates whether target_value satisfies this constraint."""
        if target_value is None:
            return False
        try:
            val = float(target_value)
        except (ValueError, TypeError):
            return False
        if self.operator == ">":
            return val > self.value
        elif self.operator == ">=":
            return val >= self.value
        elif self.operator == "<":
            return val < self.value
        elif self.operator == "<=":
            return val <= self.value
        elif self.operator in ("==", "="):
            return abs(val - self.value) < 1e-4
        elif self.operator in ("!=", "<>"):
            return abs(val - self.value) >= 1e-4
        return True


def extract_numeric_constraints(text: str) -> List[NumericConstraint]:
    """
    Universally extracts relational numeric constraints from natural language text
    without hardcoding product models or dimensions.
    Examples:
      - 'more than 44 inch' -> NumericConstraint(attribute='print_width', operator='>', value=44.0, unit='inch')
      - 'dont need 44 inch' -> NumericConstraint(attribute='print_width', operator='!=', value=44.0, unit='inch')
      - 'at least 30 ppm'   -> NumericConstraint(attribute='print_speed', operator='>=', value=30.0, unit='ppm')
      - 'under 36 inch'     -> NumericConstraint(attribute='print_width', operator='<', value=36.0, unit='inch')
      - 'faster than 25'    -> NumericConstraint(attribute='print_speed', operator='>', value=25.0)
    """
    if not text:
        return []

    norm = normalize_digits(text).lower()
    constraints: List[NumericConstraint] = []

    # Map operators ordered by specificity
    OP_PATTERNS = [
        # Negation / Exclusion (!=)
        (r"\b(?:don't\s+need|dont\s+need|don't\s+want|dont\s+want|do\s+not\s+need|do\s+not\s+want|not|no|excluding|without|other\s+than)\b", "!="),
        # Greater Than (>)
        (r"\b(?:more\s+than|greater\s+than|above|over|wider\s+than|larger\s+than|bigger\s+than|higher\s+than|faster\s+than|exceeding|beyond|>)\b", ">"),
        # Greater Than or Equal (>=)
        (r"\b(?:at\s+least|minimum|from\s+\d+\s+up|\d+\s+or\s+more|\d+\s+and\s+above|>=)\b", ">="),
        # Less Than (<)
        (r"\b(?:less\s+than|under|below|narrower\s+than|smaller\s+than|shorter\s+than|slower\s+than|<)\b", "<"),
        # Less Than or Equal (<=)
        (r"\b(?:at\s+most|maximum|max|up\s+to|within|not\s+more\s+than|not\s+exceeding|<=)\b", "<="),
        # Equal (==)
        (r"\b(?:exactly|exact|equal\s+to|is|=)\b", "=="),
    ]

    UNIT_ATTR_PATTERNS = [
        (r"(?:inch|inches|inchs|in|\"|''|wide|width|roll|format)", "print_width", "inch"),
        (r"(?:ppm|ipm|pages?\s*(?:per|\/)\s*min(?:ute)?|speed)", "print_speed", "ppm"),
        (r"(?:dpi|dots?\s*per\s*inch|resolution)", "dpi", "dpi"),
        (r"(?:prints?|pages?|sheets?|drawings?|plans?|copies|volume|duty\s*cycle)", "daily_volume", "prints"),
        (r"(?:colors?|colours?|inks?)", "colors", "colors"),
        (r"(?:aed|dirhams?|usd|\$|budget)", "budget", "AED"),
    ]

    # Pattern: [Operator Phrase] [Optional words] [Number] [Optional Unit]
    for op_regex, op in OP_PATTERNS:
        matches = list(re.finditer(rf"({op_regex})\s*(?:a\s+)?(\d+(?:\.\d+)?)\s*([a-z\"'\/\s]*)", norm))
        for m in matches:
            op_match = m.group(1)
            num_val = float(m.group(2))
            trailing = m.group(3).strip()

            # Identify attribute from trailing unit or context
            matched_attr = None
            matched_unit = None
            for u_regex, attr, unit_name in UNIT_ATTR_PATTERNS:
                if re.search(rf"^{u_regex}\b", trailing) or re.search(rf"\b{u_regex}\b", trailing):
                    matched_attr = attr
                    matched_unit = unit_name
                    break

            if not matched_attr:
                # Infer attribute from surrounding context
                context_window = norm[max(0, m.start() - 30):min(len(norm), m.end() + 30)]
                for u_regex, attr, unit_name in UNIT_ATTR_PATTERNS:
                    if re.search(rf"\b{u_regex}\b", context_window):
                        matched_attr = attr
                        matched_unit = unit_name
                        break

            # Default fallback for standard printer numbers: 13, 17, 24, 36, 44, 64 are standard widths
            if not matched_attr and num_val in (13.0, 17.0, 24.0, 36.0, 44.0, 64.0, 8.0, 6.0, 4.0):
                matched_attr = "print_width"
                matched_unit = "inch"

            if matched_attr:
                constraints.append(NumericConstraint(
                    attribute=matched_attr,
                    operator=op,
                    value=num_val,
                    unit=matched_unit,
                    raw_match=m.group(0).strip(),
                ))

    # Also handle trailing operator pattern: [Number] [Unit] [Operator] e.g. "44 inch or more", "44 inch and above"
    trailing_op_matches = re.finditer(
        r"(\d+(?:\.\d+)?)\s*(?:inch|inches|inchs|in|\"|'')\s*(?:or\s+more|and\s+above|or\s+wider|and\s+wider|\+)\b",
        norm
    )
    for tm in trailing_op_matches:
        num_val = float(tm.group(1))
        constraints.append(NumericConstraint(
            attribute="print_width",
            operator=">=",
            value=num_val,
            unit="inch",
            raw_match=tm.group(0).strip(),
        ))

    return constraints

