# tier: language
# world: none
declare -ac c=(hello WORLD)
c+=([5]=mIxEd)
declare -p c
declare -Al m=([K]=VALUE)
m[X]=UP
declare -p m
declare -ai n=([2]=1+1 [2]+=5 'n[2]*2')
declare -p n
n[2]+=1
echo "n2=${n[2]}"
