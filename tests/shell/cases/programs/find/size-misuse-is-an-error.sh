# tier: program
# world: seed
# stderr: exact
find . -size 3q; echo "type=$?"
find . -size 1kk; echo "number=$?"
find . -size ''; echo "null=$?"
find . -size; echo "missing=$?"
find . -size +-1; echo "signs=$?"
