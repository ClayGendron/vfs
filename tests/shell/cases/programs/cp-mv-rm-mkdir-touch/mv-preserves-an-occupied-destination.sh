# tier: program
# world: seed
# stderr: exact
mkdir dir; mv dir empty.txt; echo "status=$?"
mkdir -p full/notes.txt/inner; mv docs/notes.txt full; echo "status=$?"
mkdir -p full/docs/inner; mv docs full; echo "status=$?"
touch full/src; mv src full; echo "status=$?"
mv -n dir empty.txt; echo "status=$?"
ls -d dir empty.txt docs docs/notes.txt src full/* full/*/*
