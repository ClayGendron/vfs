# tier: program
# world: none
# stderr: exact
mkdir -p d/sub; touch d/a
ls --classify=never d
ls --classify=auto d
ls --classify=always d
ls --classify=bogus d; echo "status=$?"
ls --color=auto d
ls --color=bogus d; echo "status=$?"
