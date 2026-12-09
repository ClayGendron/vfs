# tier: language
# world: none
# stderr: exact
cd /
pushd -n /usr >/dev/null; pushd -n /tmp >/dev/null; pushd -n /home >/dev/null; dirs
popd -n; echo "pwd $PWD"
popd +1; echo "pwd $PWD"
popd -0; echo "pwd $PWD"
popd +0; echo "pwd $PWD"
popd +3; echo "range $?"
