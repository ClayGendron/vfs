# tier: program
# world: none
seq 1 200000 | grep -c -m3 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m2 -A1 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m2 -B1 5; echo ${PIPESTATUS[@]}
