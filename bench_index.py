import random
import statistics
import sys
import time

from app.search_engine import SearchEngine

WORDS = (
    "algorithm array binary cache compiler database deadlock graph hash heap index kernel "
    "latency memory network packet pointer process protocol query queue recursion router "
    "schema search server socket stack storage thread throughput token transaction tree vector"
).split()


def make_document(rng):
    return " ".join(rng.choice(WORDS) + rng.choice(["", "s", "ing", "ed"]) for _ in range(rng.randint(40, 120)))


def main():
    sizes = [int(x) for x in sys.argv[1:]] or [250, 500, 1000, 2000]
    print(f"{'docs':>6} {'insert total s':>15} {'per doc ms':>11} {'search p50 ms':>14} {'search p95 ms':>14}")

    for size in sizes:
        rng = random.Random(42)
        documents = [make_document(rng) for _ in range(size)]
        engine = SearchEngine()

        start = time.perf_counter()
        for doc_id, content in enumerate(documents, start=1):
            engine.add_document(doc_id, f"Doc {doc_id}", content)
        insert_seconds = time.perf_counter() - start

        timings = []
        for _ in range(300):
            query = " ".join(rng.sample(WORDS, 2))
            t0 = time.perf_counter()
            engine.search(query, k=10)
            timings.append((time.perf_counter() - t0) * 1000)

        p95 = statistics.quantiles(timings, n=20)[18]
        print(f"{size:>6} {insert_seconds:>15.2f} {1000 * insert_seconds / size:>11.2f} "
              f"{statistics.median(timings):>14.2f} {p95:>14.2f}")


if __name__ == "__main__":
    main()
