# tier: program
# world: none
# stderr: exact
seq nan; echo "s=$?"
seq 1 NaN; echo "s=$?"
seq -nan; echo "s=$?"
