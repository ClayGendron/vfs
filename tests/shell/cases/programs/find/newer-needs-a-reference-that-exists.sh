# tier: program
# world: seed
# stderr: exact
find . -newer nosuch; echo "missing=$?"
find . -newer; echo "argument=$?"
