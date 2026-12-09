# tier: program
# world: seed
# stderr: exact
mkdir -pv a/b
mkdir --par c/d && ls c
mkdir --v e; echo "status=$?"
mkdir -j e; echo "status=$?"
mkdir --nosuch e; echo "status=$?"
mkdir -- -y && ls -d -- -y
mkdir -m; echo "status=$?"
