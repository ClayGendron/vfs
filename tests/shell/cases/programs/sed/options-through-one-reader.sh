# tier: program
# world: seed
# stderr: exact
printf "a\nb\n" > -f
sed -ne 1p -- -f
sed --quie --expr=2p -- -f
sed --s p -- -f; echo "status=$?"
sed -j p -- -f; echo "status=$?"
sed --nosuch p -- -f; echo "status=$?"
sed -e; echo "status=$?"
