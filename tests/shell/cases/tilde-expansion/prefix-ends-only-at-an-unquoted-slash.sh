# tier: language
# world: none
x=/a
echo ~$x ~"" ~{,/y} ~/"x" "pre"~
d=~$x
echo "$d"
b=~:~/q:x=~
echo "$b"
c=x:b=~
echo "$c"
echo x=~ x=b=~
