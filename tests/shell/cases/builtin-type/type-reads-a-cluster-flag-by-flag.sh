# tier: language
# world: none
# stderr: exact
f() { :; }
type -at cd f; echo "status=$?"
type -ap cd; echo "status=$?"
type -pt cd; echo "status=$?"
type -type f; echo "status=$?"
type cd -a; echo "status=$?"
type -- -a; echo "status=$?"
type -z cd; echo "status=$?"
