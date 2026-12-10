# tier: language
# world: none
cd /tmp && mkdir -p cp/d cv2 && cd cv2
shopt -s cdable_vars
CDPATH=/tmp/cp
v=d
cd v
echo "status=$? PWD=$PWD"
unset CDPATH
cd /tmp
cd /tmp/cv2
v=-
cd v
echo "status=$? PWD=$PWD"
v=nope
cd v
echo "status=$? PWD=$PWD"
