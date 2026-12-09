# tier: program
# world: none
seq 1 200000 | grep -m1 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m2 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m0 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m2 -n -v 1; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m2 -o 5; echo ${PIPESTATUS[@]}
