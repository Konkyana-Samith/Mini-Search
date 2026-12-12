import re
from pathlib import Path

import nltk
from nltk.corpus import stopwords
from nltk.stem import PorterStemmer

_LOCAL_NLTK_DATA = Path(__file__).resolve().parent.parent / "nltk_data"
if str(_LOCAL_NLTK_DATA) not in nltk.data.path:
    nltk.data.path.append(str(_LOCAL_NLTK_DATA))


class TextProcessor:
    def __init__(self):
        self.stop_words = set(stopwords.words("english"))
        self.stemmer = PorterStemmer()

    def process(self, text: str) -> list[str]:
        text = text.lower()

        tokens = re.findall(r"[a-z]+", text)

        tokens = [
            token
            for token in tokens
            if token not in self.stop_words
        ]

        tokens = [
            self.stemmer.stem(token)
            for token in tokens
        ]

        return tokens
