# tier: language
# world: none
cd /tmp && mkdir -p cv/sub && cd cv
shopt -s cdable_vars
d=sub
cd d
echo "status=$? PWD=$PWD"
cd /tmp/cv
e=/tmp/cv/sub
cd e
echo "status=$? PWD=$PWD"
