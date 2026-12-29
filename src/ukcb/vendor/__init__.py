"""Other people's code, kept word for word so our word error rates match everyone else's.

`english_normalizer.py` comes from Hugging Face Transformers 5.27.1 (Apache 2.0). It is a port of
the text clean-up OpenAI released with Whisper, and `english_spellings.json` is the British to
American spelling list that goes with it (MIT, OpenAI). Both licences are in this folder. Keeping a
copy here means a run can be scored again without downloading a speech model.
"""

import json
from functools import cache
from pathlib import Path

from .english_normalizer import EnglishTextNormalizer


@cache
def standard_english() -> EnglishTextNormalizer:
    spellings = Path(__file__).with_name("english_spellings.json").read_text("utf-8")
    return EnglishTextNormalizer(json.loads(spellings))
