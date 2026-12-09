# tier: language
# world: none
shopt -s nullglob
echo [zz]
echo "status=$?"
echo [zz] [yy]
echo "status=$?"
printf '%s|' [zz] && echo
