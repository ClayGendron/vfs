# tier: language
# world: none
echo a b
x=5
echo "[$_]"
echo c d
y=1 z=2
echo "[$_]"
echo e f
x=$(echo g h)
echo "[$_]"
echo i j
>/dev/null
echo "[$_]"
echo k l
y=1 >/dev/null
echo "[$_]"
echo m n
$empty
echo "[$_]"
echo o p
$empty >/dev/null
echo "[$_]"
