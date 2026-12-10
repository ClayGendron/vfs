# tier: program
# world: none
# stderr: exact
mkdir -p x/y/z
rmdir -pv x/y/z; echo "chain=$?"
ls
mkdir -p p/q/r
touch p/keep
rmdir -p p/q/r; echo "stops=$?"
ls p
mkdir -p m/n
touch m/keep
rmdir -p --ignore-fail-on-non-empty m/n; echo "quiet=$?"
ls m
