# tier: language
# world: none
command -v nosuch echo; echo "v=$?"
command -v nosuch1 nosuch2; echo "v-none=$?"
command -V nosuch echo 2>/dev/null; echo "V=$?"
type -t nosuch echo; echo "t=$?"
cd -Lz 2>&1; echo "cd=$?"
