# tier: language
# world: none
shopt -s nocasematch
x=ABC
echo ${x#a} ${x%c} ${x/b/-} ${x//[b]/-} ${x/#a/-} ${x/%c/-} ${x##a*} ${x%%b*}
shopt -u nocasematch
echo ${x/b/-} ${x//[b]/-}
