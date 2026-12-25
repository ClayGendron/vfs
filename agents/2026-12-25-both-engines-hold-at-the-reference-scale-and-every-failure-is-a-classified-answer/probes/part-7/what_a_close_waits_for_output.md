# What a close waits for, on the trial

- a late call that ends during the close: ['cancelled', "answered with ['vfs.timeout']", 'unwound', 'closed'], close returned, faults told to the loop=["a call on a mount that had run over its timeout failed: RuntimeError('the driver broke')"]
- a late call that never ends: ['cancelled', "answered with ['vfs.timeout']", 'closed'], close returned, faults told to the loop=[]
- a caller cancelled before the timeout: ['cancelled', 'caller done=False', 'unwound', "caller raised ('why',)"], marks=0, kept=0
