# tier: program
# world: seed
# stderr: exact
find . -name foo bar; echo "absent=$?"
find . -name foo 'd*'; echo "glob=$?"
find . -name foo docs; echo "present=$?"
find . -type f docs; echo "type=$?"
