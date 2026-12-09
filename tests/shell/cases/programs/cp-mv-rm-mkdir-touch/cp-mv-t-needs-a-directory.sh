# tier: program
# world: seed
# stderr: exact
cp --target-directory=nowhere empty.txt; echo "status=$?"
cp -t empty.txt docs/a.md; echo "status=$?"
mv -t nowhere empty.txt; echo "status=$?"
mv -t data empty.txt; echo "status=$?"
ls; ls data
