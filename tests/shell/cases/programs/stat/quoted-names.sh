# tier: program
# world: none
# stderr: exact
: > plain.txt; : > 'a b'; : > "it's"; : > "a\$b'c"; : > a=b; : > x~; : > '~x'
stat -c %N plain.txt 'a b' "it's" "a\$b'c" a=b x~ '~x'
