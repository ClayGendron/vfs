# tier: program
# world: seed
# stderr: exact
touch -- -f
ls -1Ap docs
ls --rev docs
ls --color=never --almost docs
ls --a docs; echo "status=$?"
ls -j docs; echo "status=$?"
ls --nosuch docs; echo "status=$?"
ls -- -f
