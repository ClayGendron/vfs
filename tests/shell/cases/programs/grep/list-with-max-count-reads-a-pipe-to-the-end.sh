# tier: program
# world: none
seq 1 200000 | grep -l -m1 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -l -m5 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -L -m1 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m1 -l -c 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m1 -L -c 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q -m1 -l 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q -l 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q -L 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -q -c 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m1 -c 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m1 -o 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -m1 -v 5; echo ${PIPESTATUS[@]}
seq 1 200000 | grep -c 5; echo ${PIPESTATUS[@]}
