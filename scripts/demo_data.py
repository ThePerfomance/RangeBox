"""Создать демонстрационные файлы в локальном каталоге."""

import argparse
from pathlib import Path
from shutil import copyfileobj


def main() -> None:
    """Создать демонстрационные данные, пропуская существующие файлы.

    Raises:
        SystemExit: Некорректные параметры командной строки.
        OSError: Не удалось подготовить каталог, записать CSV или скопировать видео.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path("data"))
    parser.add_argument("--rows", type=int, default=250_000)
    args = parser.parse_args()
    if args.rows < 1:
        parser.error("--rows должен быть положительным")
    destination: Path = args.dir
    destination.mkdir(parents=True, exist_ok=True)
    dataset = destination / "measurements.csv"
    if not dataset.exists():
        with dataset.open("x", encoding="utf-8", newline="") as output:
            output.write("sample_id,station,measurement\n")
            for index in range(args.rows):
                output.write(f"{index},{index % 12},{(index * 37 % 10000) / 100:.2f}\n")
    clip = destination / "sample.mp4"
    if not clip.exists():
        with (
            (Path(__file__).resolve().parents[1] / "demo" / clip.name).open("rb") as source,
            clip.open("xb") as output,
        ):
            copyfileobj(source, output)


if __name__ == "__main__":
    main()
