# tier: program
# world: none
# stderr: exact
mkdir a b c
touch c/f
rmdir a b; echo "empty=$?"
ls
rmdir c; echo "full=$?"
rmdir --ignore-fail-on-non-empty c; echo "ignored=$?"
ls c
rmdir -v c/f; echo "file=$?"
rmdir nosuch; echo "missing=$?"
rmdir; echo "operand=$?"
