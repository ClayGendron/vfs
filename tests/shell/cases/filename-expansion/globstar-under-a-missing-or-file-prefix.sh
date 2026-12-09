# tier: language
# world: none
cd /tmp && mkdir -p g && cd g
touch file
mkdir -p empty deep/a/b/c
touch deep/a/b/c/x deep/a/.hid deep/top
shopt -s globstar
printf '[%s]\n' nomatch/** file/**
printf '[%s]\n' nomatch/**/ file/**/ file/**/x nomatch/**/x
(cd empty && printf '[%s]\n' ** **/)
printf '[%s]\n' empty/**
shopt -s dotglob
printf '[%s]\n' deep/**
shopt -u dotglob
shopt -s nullglob
printf '[%s]\n' nomatch/** file/** nomatch/**/ end
shopt -u nullglob
shopt -s failglob
echo nomatch/**
echo "status=$?"
echo file/**
echo "status=$?"
