# tier: program
# world: none
printf 'echo hi\n' > s.sh
test -x s.sh && echo before || echo not-before
chmod +x s.sh
test -x s.sh && echo set
[ -x s.sh ] && [[ -x s.sh ]] && echo both-forms
chmod -x s.sh
test -x s.sh || echo cleared
chmod u+x s.sh; test -x s.sh && echo user-set
chmod a-x s.sh; test -x s.sh || echo all-cleared
