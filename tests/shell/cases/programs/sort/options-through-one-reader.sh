# tier: program
# world: seed
# stderr: exact
printf "2\n10\n1\n" > -f
sort -rn -- -f
sort --rev --num -- -f
sort --r -- -f; echo "status=$?"
sort -j -- -f; echo "status=$?"
sort --nosuch -- -f; echo "status=$?"
sort -k; echo "status=$?"
