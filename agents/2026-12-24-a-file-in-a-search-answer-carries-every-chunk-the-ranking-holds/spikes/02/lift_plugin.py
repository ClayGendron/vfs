"""A pytest plugin that lifts the cap before any test runs: which tests hold the number three."""
from vfs.storage import ranking
from vfs.storage.backends.database import search

ranking.MaxP.__init__.__defaults__ = (10**9,)
search.TOP_CHUNKS = 10**9
