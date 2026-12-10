# tier: language
# world: none
# stderr: exact
cd /
pushd /work >/dev/null; pushd /tmp >/dev/null; pushd /home >/dev/null
dirs; dirs -v; dirs -p; dirs -l
dirs +1; dirs -0; dirs +9; echo "range $?"
dirs -c; dirs; dirs -v
