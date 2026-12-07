"""Input validation error types and field normalization helpers (ALG-01)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from exam_engine.domain.entities import TimeInterval


@dataclass(frozen=True, slots=True)
class InputValidationError:
    """Single deterministic input validation error (sorted by file, row, code)."""

    file_name: str
    row_number: int
    error_code: str
    message: str


class InputValidationBundleError(ValueError):
    """Raised when ALG-01 input validation fails (maps to CLI exit code 2)."""

    def __init__(self, errors: tuple[InputValidationError, ...]) -> None:
        self.errors = tuple(
            sorted(errors, key=lambda e: (e.file_name, e.row_number, e.error_code))
        )
        msg = "; ".join(
            f"{e.file_name}:{e.row_number} [{e.error_code}] {e.message}"
            for e in self.errors[:5]
        )
        super().__init__(f"Input validation failed ({len(self.errors)} errors): {msg}")


def normalize_id(raw: str) -> str:
    """Trim and uppercase identifier strings deterministically."""
    return raw.strip().upper()


def parse_bool(raw: str | bool | None, default: bool = False) -> bool:
    """Parse flexible CSV/JSON boolean representations."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    cleaned = str(raw).strip().lower()
    if cleaned == "":
        return default
    if cleaned in {"true", "1", "yes", "y"}:
        return True
    if cleaned in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value: {raw!r}")


def parse_iso_date(raw: str) -> date:
    """Parse strict YYYY-MM-DD date string."""
    return date.fromisoformat(raw.strip())


def parse_hhmm(raw: str) -> int:
    """Parse HH:MM string into minutes from midnight."""
    dt = datetime.strptime(raw.strip(), "%H:%M")
    return dt.hour * 60 + dt.minute


def parse_external_duties(raw: str) -> tuple[tuple[date, TimeInterval], ...]:
    """Parse pipe-delimited YYYY-MM-DD@HH:MM-HH:MM intervals."""
    cleaned = raw.strip()
    if not cleaned:
        return ()
    duties: list[tuple[date, TimeInterval]] = []
    for part in cleaned.split("|"):
        token = part.strip()
        if not token:
            continue
        date_str, span = token.split("@", 1)
        start_s, end_s = span.split("-", 1)
        duties.append(
            (
                parse_iso_date(date_str),
                TimeInterval(parse_hhmm(start_s), parse_hhmm(end_s)),
            )
        )
    return tuple(sorted(duties, key=lambda item: (item[0], item[1].start_minutes, item[1].end_minutes)))
