# tier: program
# world: seed
# stderr: exact
mkdir -p empty.txt/x/y; echo "status=$?"
mkdir -p docs/a.md/x; echo "status=$?"
ls -d empty.txt docs/a.md
