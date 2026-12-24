# tier: program
# world: none
printf 'echo detail >> log.txt\n' > step.sh
printf 'grep -c . "$1"\n' > count.sh
chmod +x step.sh count.sh
{ echo start; ./step.sh; echo end; } >> log.txt
cat log.txt
{ echo a; echo b; ./count.sh out.txt >&2; } 2>&1 > out.txt
cat out.txt
{ echo 'echo made'; bash made.sh >&2; } 2>&1 > made.sh
