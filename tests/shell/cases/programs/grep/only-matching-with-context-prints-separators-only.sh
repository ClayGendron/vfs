# tier: program
# world: none
seq 1 30 > g
grep -m2 -A2 -o 5 g
echo ===
grep -A1 -o 5 g
echo ===
grep -C1 -o 1 g
echo ===
grep -n -B2 -o 2 g
