# tier: language
# world: none
# stderr: exact
cd /
pushd -- /tmp; echo "pushd $?"
popd --; echo "popd $?"
dirs --; echo "dirs $?"
pushd -- -n; echo "dash $?"
