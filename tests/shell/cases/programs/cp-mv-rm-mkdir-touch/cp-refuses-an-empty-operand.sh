# tier: program
# world: seed
# stderr: exact
cp '' copied; echo "status=$?"
cp empty.txt ''; echo "status=$?"
cp empty.txt data ''; echo "status=$?"
ls
