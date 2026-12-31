import csv
import sys


def count(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return len(rows), max((len(r) for r in rows), default=0)


if __name__ == "__main__":
    print("%d 行 %d 列" % count(sys.argv[1]))
