# tier: program
# world: seed
# stderr: exact
touch a b c d
mv -nv a a2
mv --verb b b2
mv -t docs c && ls docs
mv --n c c2; echo "status=$?"
mv -j d d2; echo "status=$?"
mv --nosuch d d2; echo "status=$?"
mv -- d -d && ls -- -d
mv -t; echo "status=$?"
