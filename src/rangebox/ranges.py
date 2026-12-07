"""Выбор одного диапазона байтов по правилам RFC 9110."""

import re
from dataclasses import dataclass

_PATTERN = re.compile(r"bytes=([0-9]*)-([0-9]*)", re.IGNORECASE | re.ASCII)


class UnsatisfiableRange(ValueError):
    """Корректный диапазон не пересекается с представлением."""


@dataclass(frozen=True, slots=True)
class ByteRange:
    """Включительные позиции первого и последнего байтов."""

    start: int
    end: int

    @property
    def length(self) -> int:
        """Вернуть количество байтов."""
        return self.end - self.start + 1


def _decimal_key(digits: str) -> tuple[int, str]:
    value = digits.lstrip("0")
    return len(value), value


def _bounded_integer(digits: str, limit: int) -> int:
    length, value = _decimal_key(digits)
    if (length, value) > _decimal_key(str(limit)):
        return limit
    return int(value or "0")


def select_range(header: str | None, size: int) -> ByteRange | None:
    """Выбрать диапазон или вернуть None для передачи целого файла.

    Args:
        header: Значение Range из GET-запроса.
        size: Размер текущего представления в байтах.

    Raises:
        UnsatisfiableRange: Диапазон корректен, но недостижим.
    """
    match = _PATTERN.fullmatch(header.strip()) if header is not None else None
    if match is None:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if first and last and _decimal_key(first) > _decimal_key(last):
        return None

    if not first:
        suffix = _bounded_integer(last, size)
        if suffix == 0:
            raise UnsatisfiableRange
        return ByteRange(size - suffix, size - 1)

    start = _bounded_integer(first, size)
    if start >= size:
        raise UnsatisfiableRange
    end = _bounded_integer(last, size - 1) if last else size - 1
    return ByteRange(start, end)
