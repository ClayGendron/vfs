# tier: program
# world: seed
# stderr: exact
cp -r docs docs; echo "status=$?"
cp -r src src/lib; echo "status=$?"
cat docs/a.md src/lib/helpers.py > /dev/null && echo kept
