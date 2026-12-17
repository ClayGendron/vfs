## no posture set
`echo hi`: status 0, stdout 'hi\n', stderr ''
`cat /a.md`: status 0, stdout 'hello\n', stderr ''
`grep -c h /a.md`: status 0, stdout '1\n', stderr ''
`ls /bin`: status 0, stdout 'shout\n', stderr ''
`echo x > /b.md`: status 0, stdout '', stderr ''
`shout`: status 0, stdout 'HI', stderr ''

## a posture of none at /bin
`echo hi`: status 0, stdout 'hi\n', stderr ''
`cat /a.md`: status 0, stdout 'hello\n', stderr ''
`grep -c h /a.md`: status 0, stdout '1\n', stderr ''
`ls /bin`: status 2, stdout '', stderr "ls: cannot access '/bin': No such file or directory"
`echo x > /b.md`: status 0, stdout '', stderr ''
`shout`: status 127, stdout '', stderr 'bash: line 1: shout: command not found'

## a posture of read at /
`echo hi`: status 0, stdout 'hi\n', stderr ''
`cat /a.md`: status 0, stdout 'hello\n', stderr ''
`grep -c h /a.md`: status 0, stdout '1\n', stderr ''
`ls /bin`: status 0, stdout 'shout\n', stderr ''
`echo x > /b.md`: status 1, stdout '', stderr 'bash: line 1: /b.md: Permission denied'
`shout`: status 126, stdout '', stderr 'bash: line 1: shout: Permission denied'

## a posture of list at /
`echo hi`: status 0, stdout 'hi\n', stderr ''
`cat /a.md`: status 1, stdout '', stderr 'cat: /a.md: Permission denied'
`grep -c h /a.md`: status 2, stdout '', stderr 'grep: /a.md: Permission denied'
`ls /bin`: status 0, stdout 'shout\n', stderr ''
`echo x > /b.md`: status 1, stdout '', stderr 'bash: line 1: /b.md: Permission denied'
`shout`: status 126, stdout '', stderr 'bash: line 1: shout: Permission denied'

## a posture of none at /
`echo hi`: status 0, stdout 'hi\n', stderr ''
`cat /a.md`: status 1, stdout '', stderr 'cat: /a.md: Permission denied'
`grep -c h /a.md`: status 2, stdout '', stderr 'grep: /a.md: No such file or directory'
`ls /bin`: status 2, stdout '', stderr "ls: cannot access '/bin': No such file or directory"
`echo x > /b.md`: status 1, stdout '', stderr 'bash: line 1: /b.md: Permission denied'
`shout`: status 127, stdout '', stderr 'bash: line 1: shout: command not found'

