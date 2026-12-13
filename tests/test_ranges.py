import pytest

from rangebox.ranges import ByteRange, UnsatisfiableRange, select_range


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("bytes=0-1", ByteRange(0, 1)),
        ("bytes=4-", ByteRange(4, 9)),
        ("bytes=-3", ByteRange(7, 9)),
        ("BYTES=-500", ByteRange(0, 9)),
        ("bytes=0008-999", ByteRange(8, 9)),
        ("bytes=0-" + "9" * 5000, ByteRange(0, 9)),
        ("bytes=1-0", None),
        ("items=0-1", None),
        ("bytes=0-1,4-5", None),
        ("bytes=foo", None),
        ("bytes=0-1 and more", None),
        (None, None),
    ],
)
def test_range_selection(header: str | None, expected: ByteRange | None) -> None:
    """Сопоставить поддерживаемые и игнорируемые заголовки с ожидаемым результатом.

    Args:
        header: Значение заголовка Range.
        expected: Ожидаемые границы или None для полного ответа.
    """
    assert select_range(header, 10) == expected


@pytest.mark.parametrize(
    ("header", "size"),
    [
        ("bytes=-0", 10),
        ("bytes=10-", 10),
        ("bytes=0-0", 0),
        ("bytes=-1", 0),
        ("bytes=" + "9" * 5000 + "-", 10),
        ("bytes=99-10", 10),
    ],
)
def test_outside_file(header: str, size: int) -> None:
    """Различить обратные границы и недостижимый диапазон.

    Args:
        header: Значение заголовка Range.
        size: Размер файла в байтах.
    """
    if header == "bytes=99-10":
        assert select_range(header, size) is None
    else:
        with pytest.raises(UnsatisfiableRange):
            select_range(header, size)
