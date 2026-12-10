# tier: program
# world: none
mkdir -p x/y/z
touch x/y/z/f
find x -depth
echo "status=$?"
find x -depth -name y -prune
find x -maxdepth 1 -d
