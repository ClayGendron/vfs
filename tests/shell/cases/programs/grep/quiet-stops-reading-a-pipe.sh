# tier: program
# world: none
seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}
seq 1 10 | grep -q 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q -v 1; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q nope; echo ${PIPESTATUS[@]}
