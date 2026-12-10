# tier: program
# world: seed
# stderr: exact
mv docs/ docs/a.md; echo "status=$?"
cp -r docs/ docs/b.md; echo "status=$?"
ls docs
