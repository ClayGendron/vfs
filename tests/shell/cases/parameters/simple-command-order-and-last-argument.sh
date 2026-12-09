# tier: language
# world: none
x=1
x=2 read v <<< "$x"
echo "v=$v"
y=out1
y=out2 echo hi > $y
read -r got < out1
echo "got=$got"
f() { :; }
f one two
echo "after function: $_"
set -o posix
n=5 true
m=6 shift 0
echo "n=${n-unset} m=${m-unset}"
