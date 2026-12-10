# tier: language
# world: none
# stderr: exact
for value in 0 1 -1.5 0.1 1e300 1e-300 inf nan; do
  printf '%a\n' "$value"; echo "status=$?"
done
printf '%A\n' 1; echo "status=$?"
