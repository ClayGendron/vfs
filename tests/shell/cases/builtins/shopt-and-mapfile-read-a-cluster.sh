# tier: language
# world: none
# stderr: exact
shopt -so pipefail; echo "set $?"
shopt -o pipefail; echo "query $?"
shopt -uo pipefail
shopt -qo pipefail; echo "quiet $?"
mapfile -td, parts <<< "a,b"; echo "${#parts[@]} ${parts[0]}"
