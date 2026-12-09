# tier: program
# world: none
# stderr: exact
mkdir -p d/e
cd d/e
rmdir ..; echo "dotdot=$?"
rmdir ../..; echo "dotdot2=$?"
cd ../..
rmdir -p /nosuchroot-q/a; echo "absent=$?"
