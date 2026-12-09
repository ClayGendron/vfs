# tier: program
# world: none
# stderr: exact
sleep -1; echo "negative: $?"
sleep 0 -x; echo "after: $?"
sleep -- 0; echo "ended: $?"
