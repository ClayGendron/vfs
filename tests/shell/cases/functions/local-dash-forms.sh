# tier: language
# world: none
on() { [[ -o $1 ]] && echo on || echo off; }
show() { echo "f=$(on noglob) u=$(on nounset) pipefail=$(on pipefail) extglob=$(shopt -q extglob && echo on || echo off)"; }
inner() { local -; set -u; show; }
outer() { local - x=1; set -f; set -o pipefail; shopt -s extglob; inner; show; echo "x=$x"; }
show
outer
show
twice() { local -; local -; set -f; }
twice
show
set -f
noop() { local -; set +f; }
noop
show
