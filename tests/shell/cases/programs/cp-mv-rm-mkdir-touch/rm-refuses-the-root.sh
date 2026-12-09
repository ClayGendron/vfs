# tier: program
# world: seed
# stderr: exact
rm -rf /; echo "status=$?"
rm -rf //; echo "status=$?"
rm -r ///; echo "status=$?"
rm /; echo "status=$?"
ls
