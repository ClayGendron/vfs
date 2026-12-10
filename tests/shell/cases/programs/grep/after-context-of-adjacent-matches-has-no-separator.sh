# tier: program
# world: none
printf '5\n15\n25\n35\n' > f
grep -m 2 -A 3 5 f
echo --- 
grep -A1 5 f
echo ---
printf '5\n6\n15\n7\n8\n25\n' > g
grep -A1 5 g
