import math
import threading
from collections import Counter

from app.text_processor import TextProcessor
from app.inv_idx import InvertedIndex
from app.tf_idf import TFIDF
from app.ranker import Ranker
from app.database import Database

PREFIX_WEIGHT = 0.7
FUZZY_WEIGHT = 0.6
MIN_EXPAND_LENGTH = 4
MAX_SUFFIX_GAP = 3


def _within_one_edit(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a

    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) == len(b):
            i += 1
        j += 1

    return edits + (len(b) - j) + (len(a) - i) <= 1


class SearchEngine:
    def __init__(self, database: Database | None = None):
        self.database = database

        self.text_processor = TextProcessor()
        self.inverted_index = InvertedIndex()
        self.tf_idf = TFIDF()
        self.ranker = Ranker()
        self.documents = {}
        self.document_terms = {}

        self._lock = threading.RLock()
        self._version = 0
        self._norms = {}

        if self.database is not None:
            self.load_documents()

    def load_documents(self) -> None:
        if self.database is None:
            return

        with self._lock:
            for document in self.database.get_all_documents():
                self._index_document(document["id"], document["title"], document["content"])

    def add_document(self, document_id: int, title: str, content: str) -> None:
        with self._lock:
            if self.database is not None:
                self.database.add_document(document_id, title, content)
            self._index_document(document_id, title, content)

    def delete_document(self, document_id: int) -> bool:
        with self._lock:
            if document_id not in self.documents:
                return False

            if self.database is not None:
                self.database.delete_document(document_id)

            self._unindex_document(document_id)
            return True

    def search(self, query: str, k: int = 10) -> list[tuple[float, int]]:
        with self._lock:
            return self._search(query, k)

    def search_with_documents(self, query: str, k: int = 10) -> list[tuple[float, int, dict]]:
        with self._lock:
            return [
                (score, document_id, dict(self.documents[document_id]))
                for score, document_id in self._search(query, k)
            ]

    def _index_document(self, document_id: int, title: str, content: str) -> None:
        if document_id in self.documents:
            self._unindex_document(document_id)

        tokens = self.text_processor.process(content)

        self.documents[document_id] = {"title": title, "content": content}
        self.document_terms[document_id] = dict(Counter(tokens))
        self.inverted_index.add_document(document_id, tokens)
        self._version += 1

    def _unindex_document(self, document_id: int) -> None:
        terms = self.document_terms.pop(document_id, {})
        self.inverted_index.remove_document(document_id, terms)
        self.documents.pop(document_id, None)
        self._norms.pop(document_id, None)
        self.tf_idf.document_vectors.pop(document_id, None)
        self._version += 1

    def _idf(self, term: str) -> float:
        return self.tf_idf.calculate_idf(
            len(self.documents),
            self.inverted_index.get_document_frequency(term),
        )

    def _document_norm(self, document_id: int) -> float:
        cached = self._norms.get(document_id)
        if cached is not None and cached[0] == self._version:
            return cached[1]

        norm = math.sqrt(sum(
            (self.tf_idf.calculate_tf(frequency) * self._idf(term)) ** 2
            for term, frequency in self.document_terms[document_id].items()
        ))
        self._norms[document_id] = (self._version, norm)
        return norm

    def _search(self, query: str, k: int) -> list[tuple[float, int]]:
        query_terms = self.text_processor.process(query)

        if not query_terms:
            return []

        query_vector = {}
        for term, frequency in Counter(query_terms).items():
            tf = self.tf_idf.calculate_tf(frequency)

            for matched_term, weight in self.expand_term(term).items():
                query_vector[matched_term] = max(
                    query_vector.get(matched_term, 0.0),
                    weight * tf * self._idf(matched_term),
                )

        query_norm = math.sqrt(sum(w * w for w in query_vector.values()))
        if query_norm == 0:
            return []

        idf = {term: self._idf(term) for term in query_vector}
        scored = []

        for document_id in self.inverted_index.get_candidates(list(query_vector)):
            terms = self.document_terms[document_id]
            dot = sum(
                weight * self.tf_idf.calculate_tf(terms[term]) * idf[term]
                for term, weight in query_vector.items()
                if term in terms
            )
            document_norm = self._document_norm(document_id)
            score = dot / (query_norm * document_norm) if document_norm else 0.0
            scored.append((score, document_id))

        return self.ranker.top_k_scores(scored, k)

    def expand_term(self, term: str) -> dict[str, float]:
        vocabulary = self.inverted_index.index
        matches = {term: 1.0} if term in vocabulary else {}

        if len(term) >= MIN_EXPAND_LENGTH:
            for candidate in self.inverted_index.terms_with_prefix(term):
                if candidate != term and len(candidate) - len(term) <= MAX_SUFFIX_GAP:
                    matches[candidate] = PREFIX_WEIGHT * len(term) / len(candidate)

            shortest = max(MIN_EXPAND_LENGTH, len(term) - MAX_SUFFIX_GAP)
            for length in range(len(term) - 1, shortest - 1, -1):
                prefix = term[:length]
                if prefix in vocabulary:
                    matches.setdefault(prefix, PREFIX_WEIGHT * length / len(term))
                    break

        if term not in vocabulary and len(term) >= MIN_EXPAND_LENGTH + 1:
            for candidate in vocabulary:
                if candidate not in matches and _within_one_edit(term, candidate):
                    matches[candidate] = FUZZY_WEIGHT

        return matches
