# tier: program
# world: seed
# stderr: exact
mv '' moved; echo "status=$?"
mv empty.txt ''; echo "status=$?"
mv docs ''; echo "status=$?"
mv . moved; echo "status=$?"
mv .. moved; echo "status=$?"
mv / moved; echo "status=$?"
mv docs/. moved; echo "status=$?"
mv empty.txt data ''; echo "status=$?"
ls
