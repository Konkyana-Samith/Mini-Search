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

        if self.database is not None:
            self.load_documents()

    def load_documents(self) -> None:
        """Load all documents from the database into the in-memory index."""
        if self.database is None:
            return

        documents = self.database.get_all_documents()

        for document in documents:
            self.add_document(
                document_id=document["id"],
                title=document["title"],
                content=document["content"],
            )

    def add_document(self, document_id: int, title: str, content: str) -> None:
        if self.database is not None:
            self.database.add_document(document_id, title, content)
        if document_id in self.documents:
            self.inverted_index.remove_document(document_id)
            self.tf_idf.document_vectors.pop(document_id, None)

        tokens = self.text_processor.process(content)
        term_frequencies = Counter(tokens)

        self.documents[document_id] = {
            "title": title,
            "content": content,
        }

        self.document_terms[document_id] = dict(term_frequencies)

        self.inverted_index.add_document(document_id, tokens)

        self._rebuild_tfidf()

    def _rebuild_tfidf(self) -> None:
        document_frequencies = {
            term: self.inverted_index.get_document_frequency(term)
            for term in self.inverted_index.index
        }

        total_documents = len(self.documents)
        self.tf_idf.document_vectors.clear()

        for document_id, term_frequencies in self.document_terms.items():
            self.tf_idf.build_document_vector(
                document_id,
                term_frequencies,
                document_frequencies,
                total_documents,
            )

    def search(self, query: str, k: int = 10) -> list[tuple[int, float]]:
        query_terms = self.text_processor.process(query)

        if not query_terms:
            return []

        query_term_frequencies = Counter(query_terms)
        total_documents = len(self.documents)
        query_vector = {}

        for term, frequency in query_term_frequencies.items():
            tf = self.tf_idf.calculate_tf(frequency)

            for matched_term, weight in self.expand_term(term).items():
                idf = self.tf_idf.calculate_idf(
                    total_documents,
                    self.inverted_index.get_document_frequency(matched_term),
                )
                query_vector[matched_term] = max(
                    query_vector.get(matched_term, 0.0),
                    weight * tf * idf,
                )

        if not query_vector:
            return []

        candidates = self.inverted_index.get_candidates(list(query_vector))

        candidate_vectors = {
            document_id: self.tf_idf.document_vectors[document_id]
            for document_id in candidates
        }

        return self.ranker.top_k(query_vector, candidate_vectors, k)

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

    def delete_document(self, document_id: int) -> bool:
        if document_id not in self.documents:
            return False

        if self.database is not None:
            self.database.delete_document(document_id)

        self.inverted_index.remove_document(document_id)
        self.tf_idf.document_vectors.pop(document_id, None)

        self.documents.pop(document_id, None)
        self.document_terms.pop(document_id, None)

        self._rebuild_tfidf()

        return True
