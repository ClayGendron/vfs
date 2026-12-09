# tier: program
# world: none
# stderr: exact
echo x > a
cat ''; echo "cat=$?"
ls ''; echo "ls=$?"
stat ''; echo "stat=$?"
find ''; echo "find=$?"
grep x ''; echo "grep=$?"
head ''; echo "head=$?"
wc ''; echo "wc=$?"
test -e ''; echo "e=$?"
test -d ''; echo "d=$?"
[ -f '' ]; echo "f=$?"
