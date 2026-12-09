# tier: program
# world: none
# stderr: exact
date -u -d @1700000000 +%-d/%_m/%03d/%^a/%10A/%-10A/%_5H/%^B/%_3s/%-y/%0e/%-j/%^p/%10Y/%^Z/%3N/%:z/%J
date -ud @0
date -u -d @0 -- +%F
date -u -d @0 --rfc-e
date --ut -d @0 +%s
date -u -d @0 --rfc; echo "ambiguous: $?"
