import re
from datetime import datetime, date, timedelta

import pandas as pd

from modules import constants_, entity_rules


# ======================================================================
# Small helpers
# ======================================================================
def is_blank(val):
    """True for NaN / None / '' / 'NA' / 'N/A' / 'nan' etc."""
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    return str(val).strip().upper() in constants_.BLANK_VALUES


def clean_text(val):
    """Strip text; return '' for blank values; keep everything else as is."""
    return "" if is_blank(val) else str(val).strip()


# ======================================================================
# DATE HANDLING   ->  output always YYYY/MM/DD, null -> blank
#
# Why dates used to get swapped (1969/05/08 -> 1969/08/05):
#   the old code let pandas "guess" day/month order for every text date.
# New logic:
#   * year-first dates (1969/05/08, 1969-05-08, 19690508, Excel dates)
#     are read exactly as written - order is NEVER guessed
#   * only dd/mm/yyyy style dates need an order, and that order is
#     worked out from the whole column (see infer_dayfirst)
# ======================================================================
_YEAR_FIRST = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?$")
_DAY_FIRST_STYLE = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T].*)?$")
_ONLY_DIGITS = re.compile(r"^\d+$")
_MONTH_NAME_FORMATS = ("%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%d-%B-%Y",
                       "%b %d, %Y", "%B %d, %Y", "%d/%b/%Y")


def _make_date(y, m, d):
    """Return datetime if valid and inside allowed year range, else None."""
    if not (constants_.DATE_MIN_YEAR <= y <= constants_.DATE_MAX_YEAR):
        return None
    try:
        return datetime(y, m, d)
    except ValueError:
        return None


def _two_digit_year(yy):
    """YYMMDD century: 00..current year -> 20xx, otherwise 19xx."""
    return 2000 + yy if yy <= datetime.now().year % 100 else 1900 + yy


def _text_of(val):
    text = str(val).strip()
    if re.fullmatch(r"\d+\.0+", text):          # 19690508.0 -> 19690508
        text = text.split(".")[0]
    return text


def infer_dayfirst(values):
    """
    Look at every dd/mm/yyyy-style value in a column.
      first number > 12  -> column is DAY first
      second number > 12 -> column is MONTH first
    No proof anywhere     -> constants_.DATE_DAYFIRST_FALLBACK
    Returns (dayfirst: bool, proven: bool)
    """
    saw_day_first = saw_month_first = False
    for v in values:
        if is_blank(v):
            continue
        m = _DAY_FIRST_STYLE.match(_text_of(v))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            saw_day_first = True
        elif b > 12 >= a:
            saw_month_first = True
    if saw_day_first and not saw_month_first:
        return True, True
    if saw_month_first and not saw_day_first:
        return False, True
    return constants_.DATE_DAYFIRST_FALLBACK, False


def parse_date(val, dayfirst):
    """Return a datetime or None. Never raises."""
    if is_blank(val):
        return None

    # real Excel / Python date objects: already unambiguous
    if isinstance(val, (datetime, date)) or hasattr(val, "to_pydatetime"):
        try:
            return _make_date(val.year, val.month, val.day)
        except AttributeError:
            return None

    text = _text_of(val)

    # 1) year-first  -> read exactly as written (no guessing)
    m = _YEAR_FIRST.match(text)
    if m:
        return _make_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # 2) all digits
    if _ONLY_DIGITS.match(text):
        n = len(text)
        if n == 8:
            y = int(text[:4])
            if constants_.DATE_MIN_YEAR <= y <= constants_.DATE_MAX_YEAR:
                return _make_date(y, int(text[4:6]), int(text[6:8]))   # YYYYMMDD
            a, b, y = int(text[:2]), int(text[2:4]), int(text[4:])      # DDMMYYYY / MMDDYYYY
            return _make_date(y, b, a) if dayfirst else _make_date(y, a, b)
        if n == 6:                                                      # YYMMDD
            return _make_date(_two_digit_year(int(text[:2])),
                              int(text[2:4]), int(text[4:6]))
        if n == 5:                                                      # Excel serial
            try:
                d = datetime(1899, 12, 30) + timedelta(days=int(text))
                return _make_date(d.year, d.month, d.day)
            except (ValueError, OverflowError):
                return None
        return None

    # 3) dd/mm/yyyy or mm/dd/yyyy
    m = _DAY_FIRST_STYLE.match(text)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12:
            return _make_date(y, b, a)        # must be day first
        if b > 12:
            return _make_date(y, a, b)        # must be month first
        return _make_date(y, b, a) if dayfirst else _make_date(y, a, b)

    # 4) month names (08-May-1969, 8 May 1969 ...) - no ambiguity
    for fmt in _MONTH_NAME_FORMATS:
        try:
            d = datetime.strptime(text.split(" 00:00")[0], fmt)
            return _make_date(d.year, d.month, d.day)
        except ValueError:
            continue
    return None


def format_date(val, dayfirst=None):
    """Single value -> 'YYYY/MM/DD' or ''. (dayfirst only used for dd/mm/yyyy)"""
    if dayfirst is None:
        dayfirst = constants_.DATE_DAYFIRST_FALLBACK
    d = parse_date(val, dayfirst)
    return "" if d is None else d.strftime(constants_.DATE_OUTPUT_FORMAT)


def convert_date_column(series, label="", entity=""):
    """Convert one column; print a warning for anything unreadable/ambiguous."""
    dayfirst, proven = infer_dayfirst(series)

    out, unreadable, ambiguous = [], 0, 0
    for v in series:
        d = parse_date(v, dayfirst)
        if d is None and not is_blank(v):
            unreadable += 1
        if not proven and not is_blank(v):
            m = _DAY_FIRST_STYLE.match(_text_of(v))
            if m and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 \
                    and m.group(1) != m.group(2):
                ambiguous += 1
        out.append("" if d is None else d.strftime(constants_.DATE_OUTPUT_FORMAT))

    if unreadable:
        print(f"   ⚠ {unreadable} unreadable value(s) in {label} set to blank {entity}")
    if ambiguous:
        order = "DD/MM/YYYY" if dayfirst else "MM/DD/YYYY"
        print(f"   ⚠ {ambiguous} ambiguous date(s) in {label} read as {order} "
              f"(no proof in column - please verify) {entity}")
    return pd.Series(out, index=series.index)


# ======================================================================
# Individual column rules (each works on the whole DataFrame)
# ======================================================================
def drop_age(df):
    """AGE: delete this column if present."""
    return df.drop(columns=["AGE"], errors="ignore")


def drop_blank_rows(df, column, strip=False):
    """CUSTOMER_ID / WHOLE_NAME: skip rows where value is blank or NA.
    strip=True also trims spaces around the value (used for CUSTOMER_ID only,
    WHOLE_NAME is left exactly as it is)."""
    if column not in df.columns:
        raise KeyError(f"Required column missing: {column}")
    mask = df[column].apply(is_blank)
    df = df.loc[~mask].copy()
    if strip:
        df[column] = df[column].astype(str).str.strip()
    return df


def apply_customer_type(df):
    """CUSTOMER_TYPE: only C and P allowed, anything else -> blank."""
    df["CUSTOMER_TYPE"] = df["CUSTOMER_TYPE"].apply(
        lambda x: clean_text(x).upper()
        if clean_text(x).upper() in constants_.ALLOWED_CUSTOMER_TYPES else ""
    )
    return df


def apply_gender(df):
    """GENDER: only M and F allowed, anything else -> blank."""
    df["GENDER"] = df["GENDER"].apply(
        lambda x: clean_text(x).upper()
        if clean_text(x).upper() in constants_.ALLOWED_GENDERS else ""
    )
    return df


def check_gender_vs_type(df, label=""):
    """
    GENDER blank -> CUSTOMER_TYPE must be C.
    Data is NOT changed; rows that break the rule are reported.
    Returns the offending rows.
    """
    bad = df[(df["GENDER"] == "") & (df["CUSTOMER_TYPE"] != "C")]
    if not bad.empty:
        print(f"   ⚠ {len(bad)} row(s) have blank GENDER but CUSTOMER_TYPE is "
              f"not 'C' {label}")
    return bad


def apply_dates(df, entity=""):
    """DATE_OF_BIRTH and DELETED_DATE -> YYYY/MM/DD, null -> blank."""
    for col in ("DATE_OF_BIRTH", "DELETED_DATE"):
        df[col] = convert_date_column(df[col], label=col, entity=f"({entity})")
    return df


def apply_deleted_rules(df):
    """
    DELETED / DELETED_DATE consistency
      - DELETED = Y and date present  -> keep both
      - DELETED = Y and date blank    -> DELETED blank (date blank)
      - DELETED blank / anything else -> DELETED blank AND DELETED_DATE blank
    """
    deleted = df["DELETED"].apply(lambda x: clean_text(x).upper())
    has_date = df["DELETED_DATE"] != ""
    keep = (deleted == "Y") & has_date

    df["DELETED"] = deleted.where(keep, "")
    df["DELETED_DATE"] = df["DELETED_DATE"].where(keep, "")
    return df


def ensure_columns(df, label=""):
    """Make sure every column used by the rules exists (blank if missing)."""
    missing = [c for c in constants_.REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        print(f"   ⚠ {label} column(s) not found in the file, left blank: {missing}")
    for col in missing:
        df[col] = ""
    return df


# ======================================================================
# MAIN RULE RUNNER
# ======================================================================
def apply_all_rules(df, entity_name, file_path):
    """
    Order matters:
      1. Entity-specific rules       (entity_rules.py)
      2. Common rules from Rules.xlsx (this file)
    """

    # ---- 1. Entity specific rules (Rules.xlsx -> entity section) ------
    df = entity_rules.apply_entity_rules(df, entity_name, file_path)

    # ---- 2. Common rules ----------------------------------------------
    df = drop_age(df)

    # CUSTOMER_ID and WHOLE_NAME are needed to keep any row. If the header in
    # a real file is named differently, STOP with a clear message instead of
    # silently dropping every row.
    key_missing = [c for c in ("CUSTOMER_ID", "WHOLE_NAME") if c not in df.columns]
    if key_missing:
        raise ValueError(f"Required column(s) {key_missing} not found in "
                         f"{entity_name}. Columns in the file: {list(df.columns)}")

    df = ensure_columns(df, label=f"({entity_name})")

    df = drop_blank_rows(df, "CUSTOMER_ID", strip=True)
    df = drop_blank_rows(df, "WHOLE_NAME")

    df = apply_customer_type(df)
    df = apply_gender(df)
    check_gender_vs_type(df, label=f"({entity_name})")

    df = apply_dates(df, entity=entity_name)
    df = apply_deleted_rules(df)

    # CROSS_ENTITY_CUSTOMER_IDS, REGISTERED_NUMBER, ADDRESS,
    # COUNTRY_OF_RESIDENCE, COUNTRY_OF_ORIGIN, NATIONALITY_CODE
    # -> "No change, keep as it is"

    return df
