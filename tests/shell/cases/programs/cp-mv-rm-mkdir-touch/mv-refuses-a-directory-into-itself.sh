# tier: program
# world: seed
# stderr: exact
mv docs docs/sub; echo "status=$?"
mv docs docs; echo "status=$?"
mv src src/lib; echo "status=$?"
ls docs src src/lib
