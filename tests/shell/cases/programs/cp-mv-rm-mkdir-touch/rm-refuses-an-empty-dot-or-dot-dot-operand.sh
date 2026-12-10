# tier: program
# world: seed
# stderr: exact
X=
rm -rf "$X"; echo "status=$?"
rm -rf . ./ ..; echo "status=$?"
rm -rf docs/.. docs/. empty.txt; echo "status=$?"
ls
