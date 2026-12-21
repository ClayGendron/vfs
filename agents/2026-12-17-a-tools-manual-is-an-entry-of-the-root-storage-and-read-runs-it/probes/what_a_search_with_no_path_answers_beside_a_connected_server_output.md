# What a search with no path answers beside a connected server

Printed on 2026-12-21 at `411b7403` by [the probe](what_a_search_with_no_path_answers_beside_a_connected_server.py), run twice with the same output. Three files are written, one server of three tools is connected, no index pass is run, and nothing is written between two calls. `/bin` is left out of each search. No tool's manual holds the word `policy`, and neither a file nor a manual holds `zzzqqq`.

```
search('policy'), first call: [('/d/a.md', 1.0)]
search('policy'), later call: [('/d/a.md', 1.0), ('/mcp/maps/tools/fails', 0.0), ('/mcp/maps/tools/picture', 0.0), ('/mcp/maps/tools/geocode', 0.0)]
search('zzzqqq'), first call: [('/mcp/maps/tools/geocode', 1.0), ('/mcp/maps/tools/fails', 0.909), ('/mcp/maps/tools/picture', 0.0)]
search('zzzqqq'), later call: [('/mcp/maps/tools/geocode', 1.0), ('/mcp/maps/tools/fails', 0.909), ('/mcp/maps/tools/picture', 0.0)]
```
