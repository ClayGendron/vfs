# tier: program
# world: seed
# stderr: exact
mkdir dir; cp -r dir empty.txt; echo "status=$?"
cp -rn dir empty.txt; echo "status=$?"
mkdir -p full/notes.txt/inner; cp docs/notes.txt full; echo "status=$?"
touch full/src; cp -r src full; echo "status=$?"
ls -d dir empty.txt full/* full/*/*
