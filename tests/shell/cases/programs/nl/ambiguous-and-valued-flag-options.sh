# tier: program
# world: none
# stderr: exact
nl --number=3 /dev/null; echo "status=$?"
nl --no-renumber=x /dev/null; echo "status=$?"
