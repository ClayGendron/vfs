# tier: program
# world: seed
# stderr: exact
mkdir -p e/empty.txt
cp -n empty.txt e; echo "status=$?"
mv -n empty.txt ''; echo "status=$?"
mkdir d; cp -rn d empty.txt; echo "status=$?"
ls -d e/empty.txt empty.txt d
