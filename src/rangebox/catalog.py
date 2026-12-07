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

    def metadata(self) -> int | None:
        """Вернуть текущий размер доступного обычного файла."""
        try:
            info = self.path.lstat()
        except OSError:
            return None
        return info.st_size if stat.S_ISREG(info.st_mode) else None


class Catalog:
    """Индекс видимых обычных файлов верхнего уровня."""

    def __init__(self, root: Path) -> None:
        self._files: dict[str, PublishedFile] = {}
        if root.is_dir():
            for path in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
                if path.name.startswith("."):
                    continue
                identifier = hashlib.sha256(path.name.encode("utf-8")).hexdigest()
                entry = PublishedFile(identifier, path)
                if entry.metadata() is not None:
                    self._files[identifier] = entry

    def entries(self) -> tuple[PublishedFile, ...]:
        """Вернуть опубликованные записи в порядке отображения."""
        return tuple(self._files.values())

    def get(self, identifier: str) -> PublishedFile | None:
        """Найти публикацию по точному совпадению идентификатора."""
        return self._files.get(identifier)
