# tier: program
# world: none
basename -s .c -- -x.c
basename -az a b | tr '\0' Z
echo
basename -z a/b | tr '\0' Z
