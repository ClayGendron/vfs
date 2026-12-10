# tier: language
# world: none
# stderr: exact
cd /
dirs +99999999999999999999999; echo "huge $?"
dirs -1; echo "empty $?"
pushd -1; echo "pushd empty $?"
pushd -n /work >/dev/null
dirs -5; echo "dirs -5 $?"
popd -9; echo "popd -9 $?"
popd +99999999999999999999999; echo "popd huge $?"
pushd +99999999999999999999999; echo "pushd huge $?"
