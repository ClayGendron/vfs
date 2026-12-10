# tier: language
# world: none
# stderr: exact
umask 077; umask; umask -S; umask -p
umask u=rwx,g=rx,o=; umask
umask 0022; umask -S
umask -pS; umask -S 027; umask
