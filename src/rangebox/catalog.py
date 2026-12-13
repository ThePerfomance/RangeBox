"""Индекс локального каталога файлов, публикуемых оператором."""

import hashlib
import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class PublishedFile:
    """Запись индекса с идентификатором и локальным путём."""

    id: str
    path: Path

    @classmethod
    def from_path(cls, path: Path) -> "PublishedFile":
        """Сформировать запись со стабильным ключом по имени файла.

        Args:
            path: Локальный путь к файлу.

        Returns:
            Запись с SHA-256 имени и исходным путём.
        """
        return cls(hashlib.sha256(path.name.encode("utf-8")).hexdigest(), path)

    def metadata(self) -> int | None:
        """Проверить тип объекта через lstat без перехода по ссылкам.

        Returns:
            Размер обычного файла в байтах или None при недоступности либо другом типе.
        """
        try:
            info = self.path.lstat()
        except OSError:
            return None
        return info.st_size if stat.S_ISREG(info.st_mode) else None


class Catalog:
    """Индекс видимых обычных файлов верхнего уровня."""

    def __init__(self, root: Path) -> None:
        """Построить снимок видимых файлов верхнего уровня.

        Args:
            root: Папка публикаций. Отсутствующая папка даёт пустой каталог.

        Raises:
            OSError: Содержимое существующей папки невозможно перечислить.
        """
        self._files: dict[str, PublishedFile] = {}
        if root.is_dir():
            for path in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
                if path.name.startswith("."):
                    continue
                entry = PublishedFile.from_path(path)
                if entry.metadata() is not None:
                    self._files[entry.id] = entry

    def entries(self) -> tuple[PublishedFile, ...]:
        """Получить снимок публикаций.

        Returns:
            Кортеж записей по имени без учёта регистра.
        """
        return tuple(self._files.values())

    def get(self, identifier: str) -> PublishedFile | None:
        """Найти публикацию по ключу каталога.

        Args:
            identifier: SHA-256 имени в шестнадцатеричном представлении.

        Returns:
            Запись файла или None для неизвестного ключа.
        """
        return self._files.get(identifier)
