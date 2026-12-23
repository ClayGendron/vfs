import json, sys
a = json.load(open(sys.argv[1])); b = json.load(open(sys.argv[2]))
for k in a:
    ra, rb = a[k]["rows"], b[k]["rows"]
    same = ra == rb
    sa, sb = a[k]["stats"], b[k]["stats"]
    print(f"{k:32} rows_equal={same} n_docs {sa and sa.get('n_docs')} vs {sb and sb.get('n_docs')} df_equal={ (sa or {}).get('terms') == (sb or {}).get('terms')} legs_vec={a[k]['legs'].get('vector',{}) and a[k]['legs']['vector'].get('hits')}/{b[k]['legs'].get('vector',{}) and b[k]['legs']['vector'].get('hits')} lex={a[k]['legs'].get('lexical',{}).get('hits')}/{b[k]['legs'].get('lexical',{}).get('hits')}")
    if not same:
        for x, y in zip(ra, rb):
            print("     ", x, y, "" if x == y else "<<")
