# tier: program
# world: seed
# stderr: exact
cp empty.txt data docs/a.md; echo "status=$?"
mv empty.txt data docs/a.md; echo "status=$?"
ls -d empty.txt data docs/a.md
