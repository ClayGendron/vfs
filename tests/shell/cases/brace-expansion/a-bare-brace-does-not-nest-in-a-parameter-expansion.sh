# tier: language
# world: none
unset x
echo ${x:-{a}} ${x:-a{b}c} "${x:-{a}}" ${x:-{a,b}} ${x:-${y:-q}} "${x:-a{b}c}"
