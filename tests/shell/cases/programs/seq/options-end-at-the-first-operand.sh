# tier: program
# world: none
# stderr: exact
seq -s, 1 3
seq 1 -s, 3; echo "status=$?"
seq -s, -- -1 1
seq 1 -nan; echo "status=$?"
seq -w -1 1
