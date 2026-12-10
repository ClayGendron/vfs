# tier: program
# world: seed
# stderr: exact
find nosuch; echo "start=$?"
find . -bogus; echo "predicate=$?"
find . -name; echo "argument=$?"
find . -maxdepth x; echo "depth=$?"
find . -type q; echo "type=$?"
find . -name a.md docs; echo "order=$?"
find . '(' -name a.md; echo "paren=$?"
