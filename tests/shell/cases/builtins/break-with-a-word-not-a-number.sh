# tier: language
# world: none
# stderr: exact
continue -Z; echo "continue $?"
for i in 1; do break -Z; done; echo "after $?"
