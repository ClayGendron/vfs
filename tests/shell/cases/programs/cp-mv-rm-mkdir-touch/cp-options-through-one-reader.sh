# tier: program
# world: seed
# stderr: exact
cp -nv empty.txt e2
cp --verb empty.txt e3
cp -t docs empty.txt && ls docs
cp --re empty.txt e4; echo "status=$?"
cp -j empty.txt e4; echo "status=$?"
cp --nosuch empty.txt e4; echo "status=$?"
cp -- empty.txt -x && ls -- -x
cp -t; echo "status=$?"
cp --target-directory; echo "status=$?"
