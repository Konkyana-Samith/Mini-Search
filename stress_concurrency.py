import random
import sys
import threading
import time
from collections import Counter

from app.search_engine import SearchEngine

WORDS = "algorithm cache database graph hash index kernel network process query search server thread tree vector".split()


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 5
    engine = SearchEngine()
    for i in range(200):
        engine.add_document(i, f"Doc {i}", " ".join(random.choices(WORDS, k=60)))

    errors = Counter()
    counts = Counter()
    stop = time.perf_counter() + seconds

    def reader():
        while time.perf_counter() < stop:
            try:
                engine.search(" ".join(random.sample(WORDS, 2)))
                counts["search"] += 1
            except Exception as e:
                errors[type(e).__name__ + ": " + str(e)[:60]] += 1

    def writer(offset):
        n = 0
        while time.perf_counter() < stop:
            try:
                doc_id = 10_000 + offset * 100_000 + n
                engine.add_document(doc_id, "w", " ".join(random.choices(WORDS, k=60)))
                if n % 3 == 0:
                    engine.delete_document(doc_id)
                counts["write"] += 1
                n += 1
            except Exception as e:
                errors[type(e).__name__ + ": " + str(e)[:60]] += 1

    threads = [threading.Thread(target=reader) for _ in range(8)] + [threading.Thread(target=writer, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"searches={counts['search']} writes={counts['write']} errors={sum(errors.values())}")
    for message, n in errors.most_common(5):
        print(f"  {n} x {message}")


if __name__ == "__main__":
    main()
