# tier: language
# world: none
# stderr: exact
a=(x y)
echo "${a[-5]:-def}" "${a[-5]-u}"
echo "s=$?"
b=()
echo "[${b[-1]}]"
c=s
echo "[${c[-2]}] [${c[-1]}]"
echo "[${a[-2]}]"
