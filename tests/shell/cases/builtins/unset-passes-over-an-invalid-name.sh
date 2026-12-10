# tier: language
# world: none
# stderr: exact
unset 1x; echo "status $?"
v=1; unset 1x v; echo "status $? ${v-gone}"
