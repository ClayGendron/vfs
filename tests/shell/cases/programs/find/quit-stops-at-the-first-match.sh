# tier: program
# world: seed
find docs/a.md docs/b.md -print -quit
echo "status=$?"
find . -quit
echo "quiet=$?"
find docs/b.md docs/a.md -name a.md -quit -o -print
