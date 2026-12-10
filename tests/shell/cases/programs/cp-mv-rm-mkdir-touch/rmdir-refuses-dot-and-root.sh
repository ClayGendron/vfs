# tier: program
# world: none
# stderr: exact
mkdir d
rmdir .; echo "dot=$?"
rmdir d/.; echo "inner=$?"
rmdir /; echo "root=$?"
rmdir --bogus; echo "option=$?"
ls
