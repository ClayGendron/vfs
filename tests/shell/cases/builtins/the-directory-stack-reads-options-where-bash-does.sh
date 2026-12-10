# tier: language
# world: none
# stderr: exact
cd /
pushd /tmp -n; echo "late $?"
pushd -n /work >/dev/null
dirs +1 -v
dirs -v +1
popd +1 -n
dirs
