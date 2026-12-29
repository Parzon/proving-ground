"""Put recordings of real people who say one word into this program's own folder, once.

    uv run --no-project --with pyarrow python tools/take_real_words.py FILE.parquet FOLDER

FILE is the test part of Speech Commands v0.02 (Google, CC BY 4.0), which cpu-voice fetches for its own bench. That
bench takes the first recordings of each word; this takes the last 60, so the two judge with different people.
"""

import sys
from collections import deque
from pathlib import Path

import pyarrow.parquet as parquet

LABELS = {0: "yes", 1: "no", 2: "up", 3: "down", 4: "left", 6: "on", 7: "off", 8: "stop", 9: "go"}
MOST = 60


def main(source: Path, goal: Path) -> None:
    kept: dict[str, deque[bytes]] = {word: deque(maxlen=MOST) for word in LABELS.values()}
    number = dict.fromkeys(kept, 0)
    for batch in parquet.ParquetFile(source).iter_batches(100):
        for row in batch.to_pylist():
            if word := LABELS.get(row["label"]):
                kept[word].append(row["audio"]["bytes"])
                number[word] += 1
    for word, clips in kept.items():
        (goal / word).mkdir(parents=True, exist_ok=True)
        for place, clip in enumerate(clips):
            (goal / word / f"{place:02}.wav").write_bytes(clip)
        print(f"{word}: the last {len(clips)} of {number[word]}")  # noqa: T201


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
