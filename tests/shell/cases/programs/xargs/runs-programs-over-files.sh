# tier: program
# world: none
printf 'TODO one\n' > a.txt; printf 'none\n' > b.txt; printf 'TODO two\n' > c.txt
printf 'a.txt\nb.txt\nc.txt\n' | xargs grep -l TODO
printf 'a.txt b.txt\n' | xargs -n 1 wc -l
printf 'a.txt\0c.txt\0' | xargs -0 cat
