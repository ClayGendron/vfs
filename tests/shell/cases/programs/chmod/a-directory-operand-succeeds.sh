# tier: program
# world: none
mkdir d
chmod +x d
echo "status=$?"
test -x d && echo enterable
