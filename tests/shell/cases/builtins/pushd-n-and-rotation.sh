# tier: language
# world: none
# stderr: exact
cd /
pushd -n /usr; pushd -n /tmp; echo "pwd $PWD"
pushd +1; echo "pwd $PWD"
pushd -0; echo "pwd $PWD"
pushd; echo "pwd $PWD"
pushd +7; echo "range $?"
