"""What a posting of a common word weighs at 100,000,000 chunks, in today's blocks and in ranges, over the same made corpus.

    bytes_a_posting_at_100m.py VERSION TODAY_SCHEMA RANGES_SCHEMA
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import connect
version, today, ranges = int(sys.argv[1]), sys.argv[2], sys.argv[3]; conn = connect(version)
for shape, table, count in (("today", f"{today}.blocks", "doc_count"), ("ranges", f"{ranges}.heavy", "df")):
    whole, postings = conn.execute(f"select pg_total_relation_size('{table}'), sum({count}) from {table}").fetchone()
    print(json.dumps({"pg": version, "shape": shape, "table": table, "postings": int(postings), "bytes": whole, "bytes_a_posting": round(whole / int(postings), 2)}))
