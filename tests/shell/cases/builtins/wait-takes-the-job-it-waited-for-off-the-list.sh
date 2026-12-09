# tier: language
# world: none
# stderr: exact
(exit 3) & p=$!
wait $p; echo "first $?"
(exit 4) & wait -n; echo "next $?"
