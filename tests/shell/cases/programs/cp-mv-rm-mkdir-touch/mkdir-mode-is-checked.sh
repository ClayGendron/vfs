# tier: program
# world: none
# stderr: exact
mkdir -m abc m9; echo "status=$?"; ls -d m9
mkdir -m 700 m8 && ls -d m8
mkdir -m u+x m7 && ls -d m7
