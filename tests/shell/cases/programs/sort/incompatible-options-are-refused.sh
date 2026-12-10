# tier: program
# world: none
# stderr: exact
printf 'b\na\n' > f
sort -cC f; echo "status=$?"
sort --check=diagnose-first -C f; echo "status=$?"
sort -C f f; echo "status=$?"
sort -c - f < f; echo "status=$?"
sort -Mn f; echo "status=$?"
sort -Vn f; echo "status=$?"
sort -hM f; echo "status=$?"
sort -dg f; echo "status=$?"
sort -k1,1Mn f; echo "status=$?"
sort -fbnM f; echo "status=$?"
sort -dV f; echo "status=$?"
sort -n -k1,1M f; echo "status=$?"
