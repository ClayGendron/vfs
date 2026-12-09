# tier: program
# world: seed
# stderr: exact
echo b > b
cp empty.txt b/; echo "status=$?"
mv empty.txt b/; echo "status=$?"
cp empty.txt nope/; echo "status=$?"
mv empty.txt nope/; echo "status=$?"
mv -t '' empty.txt; echo "status=$?"
cp -t '' empty.txt; echo "status=$?"
ls; cat b
