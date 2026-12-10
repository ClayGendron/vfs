# tier: program
# world: none
echo hi > ''; echo "out=$?"
cat < ''; echo "in=$?"
cd ''; echo "cd=$?"
mkdir e; cd e; cd ''; echo "cd-again=$?"; pwd
