# How a Markdown reader draws a question: output

Run on 2026-12-25 at `0b0dbfda`, markdown-it-py 4.2.0.

```text
a plain message: 12 lines
   as it stands, as sent: 8 lines not drawn whole; ['- Payment is due in 30 days.', '+ [30 days]: http://x.example', '+ ![](http://x.example/a.png)']
   as it stands, stripped: 8 lines not drawn whole; ['- Payment is due in 30 days.', '+ [30 days]: http://x.example', '+ ![](http://x.example/a.png)']
   as it stands, dedented: 8 lines not drawn whole; ['- Payment is due in 30 days.', '+ [30 days]: http://x.example', '+ ![](http://x.example/a.png)']
   the preview alone indented, as sent: 0 lines not drawn whole
   the preview alone indented, stripped: 0 lines not drawn whole
   the preview alone indented, dedented: 0 lines not drawn whole
   the whole indented, no first line, as sent: 0 lines not drawn whole
   the whole indented, no first line, stripped: 0 lines not drawn whole
   the whole indented, no first line, dedented: 8 lines not drawn whole; ['- Payment is due in 30 days.', '+ [30 days]: http://x.example', '+ ![](http://x.example/a.png)']
   a fixed first line, the whole indented, as sent: 0 lines not drawn whole
   a fixed first line, the whole indented, stripped: 0 lines not drawn whole
   a fixed first line, the whole indented, dedented: 0 lines not drawn whole
a message whose second line opens a comment: 13 lines
   as it stands, as sent: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   as it stands, stripped: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   as it stands, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, as sent: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, stripped: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the whole indented, no first line, as sent: 0 lines not drawn whole
   the whole indented, no first line, stripped: 0 lines not drawn whole
   the whole indented, no first line, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   a fixed first line, the whole indented, as sent: 0 lines not drawn whole
   a fixed first line, the whole indented, stripped: 0 lines not drawn whole
   a fixed first line, the whole indented, dedented: 0 lines not drawn whole
a message that opens a comment: 12 lines
   as it stands, as sent: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   as it stands, stripped: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   as it stands, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, as sent: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, stripped: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the preview alone indented, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the whole indented, no first line, as sent: 0 lines not drawn whole
   the whole indented, no first line, stripped: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   the whole indented, no first line, dedented: 12 lines not drawn whole; ['<!-- hidden from here', 'Asked by contracts_need_a_person, for ann.', 'edit would change: 1 file']
   a fixed first line, the whole indented, as sent: 0 lines not drawn whole
   a fixed first line, the whole indented, stripped: 0 lines not drawn whole
   a fixed first line, the whole indented, dedented: 0 lines not drawn whole
a message that ends in a list: 14 lines
   as it stands, as sent: 10 lines not drawn whole; ['- one', '- two', '- Payment is due in 30 days.']
   as it stands, stripped: 10 lines not drawn whole; ['- one', '- two', '- Payment is due in 30 days.']
   as it stands, dedented: 10 lines not drawn whole; ['- one', '- two', '- Payment is due in 30 days.']
   the preview alone indented, as sent: 2 lines not drawn whole; ['- one', '- two']
   the preview alone indented, stripped: 2 lines not drawn whole; ['- one', '- two']
   the preview alone indented, dedented: 2 lines not drawn whole; ['- one', '- two']
   the whole indented, no first line, as sent: 0 lines not drawn whole
   the whole indented, no first line, stripped: 0 lines not drawn whole
   the whole indented, no first line, dedented: 10 lines not drawn whole; ['- one', '- two', '- Payment is due in 30 days.']
   a fixed first line, the whole indented, as sent: 0 lines not drawn whole
   a fixed first line, the whole indented, stripped: 0 lines not drawn whole
   a fixed first line, the whole indented, dedented: 0 lines not drawn whole
```
