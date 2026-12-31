import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import org.apache.lucene.analysis.*;
import org.apache.lucene.analysis.core.WhitespaceAnalyzer;
import org.apache.lucene.analysis.en.EnglishAnalyzer;
import org.apache.lucene.analysis.tokenattributes.CharTermAttribute;
import org.apache.lucene.document.*;
import org.apache.lucene.index.*;
import org.apache.lucene.search.*;
import org.apache.lucene.search.similarities.BM25Similarity;
import org.apache.lucene.store.MMapDirectory;

/**
 * Lucene, the engine inside Elasticsearch and OpenSearch, over one collection: BM25 with k1 1.2 and b 0.75, one segment, one thread.
 *
 *   index DIR words|english     words: the words vfs cut. english: the text itself, through Lucene's own English analyzer.
 *   search DIR words|english K ROUNDS ASKS     ASKS: a line a search, its id, a tab, its words or text, and a tab and folders for a caller of part
 *
 * -Dk1= and -Db= give a search other settings: 0.9 and 0.4 are those of the published BEIR figures. -Drepeat=true counts a word of the search as often as it stands there, as those do.
 * A line a search comes out: id, middle time in ms, and the chunks best first with their scores.
 */
public class LuceneBench {
    static String plain(String s) {
        if (s.indexOf('\\') < 0) return s;
        StringBuilder o = new StringBuilder();
        for (int i = 0; i < s.length(); i++) { char c = s.charAt(i); if (c != '\\' || i + 1 == s.length()) { o.append(c); continue; } char d = s.charAt(++i); o.append(d == 't' ? '\t' : d == 'n' ? '\n' : d == 'r' ? '\r' : d); }
        return o.toString();
    }
    static Analyzer analyzer(String how) { return how.equals("words") ? new WhitespaceAnalyzer() : new EnglishAnalyzer(); }
    static MMapDirectory at(String dir, String how) throws IOException { return new MMapDirectory(Path.of(dir, "lucene_" + how)); }

    static void index(String dir, String how) throws IOException {
        long t = System.nanoTime(); IndexWriterConfig c = new IndexWriterConfig(analyzer(how)); c.setSimilarity(new BM25Similarity(1.2f, 0.75f)); c.setOpenMode(IndexWriterConfig.OpenMode.CREATE); c.setRAMBufferSizeMB(1024); c.setMergePolicy(new LogDocMergePolicy()); c.setMergeScheduler(new SerialMergeScheduler());
        FieldType body = new FieldType(); body.setTokenized(true); body.setIndexOptions(IndexOptions.DOCS_AND_FREQS); body.freeze(); int n = 0;
        try (IndexWriter w = new IndexWriter(at(dir, how), c); BufferedReader r = Files.newBufferedReader(Path.of(dir, how.equals("words") ? "words.txt" : "chunks.tsv"))) {
            for (String line; (line = r.readLine()) != null; n++) {
                String[] f = line.split("\t", -1); String path = f[f.length - 2], text = how.equals("words") ? f[1] : plain(f[2]); Document d = new Document(); d.add(new Field("body", text, body));
                for (int i = path.indexOf('/', 1); i > 0; i = path.indexOf('/', i + 1)) d.add(new StringField("under", path.substring(0, i), Field.Store.NO));
                w.addDocument(d);
            }
            w.forceMerge(1);
        }
        long size = 0; try (var s = Files.list(Path.of(dir, "lucene_" + how))) { for (Path p : (Iterable<Path>) s::iterator) size += Files.size(p); }
        System.out.printf("{\"engine\": \"lucene, %s\", \"chunks\": %d, \"build s\": %.1f, \"index mb\": %.1f}%n", how, n, (System.nanoTime() - t) / 1e9, size / 1e6);
    }
    static Query query(String how, String text, String folders) throws IOException {
        Collection<String> words = Boolean.getBoolean("repeat") ? new ArrayList<>() : new LinkedHashSet<>();
        try (TokenStream s = analyzer(how).tokenStream("body", text)) { CharTermAttribute a = s.addAttribute(CharTermAttribute.class); s.reset(); while (s.incrementToken()) words.add(a.toString()); s.end(); }
        Map<String, Integer> often = new LinkedHashMap<>(); for (String w : words) often.merge(w, 1, Integer::sum);
        BooleanQuery.Builder b = new BooleanQuery.Builder(); often.forEach((w, n) -> { Query q = new TermQuery(new Term("body", w)); b.add(n == 1 ? q : new BoostQuery(q, n), BooleanClause.Occur.SHOULD); });
        if (folders == null) return b.build();
        List<org.apache.lucene.util.BytesRef> under = new ArrayList<>(); for (String f : folders.split(" ")) under.add(new org.apache.lucene.util.BytesRef(f));
        return new BooleanQuery.Builder().add(b.build(), BooleanClause.Occur.MUST).add(new TermInSetQuery("under", under), BooleanClause.Occur.FILTER).build();
    }
    static void search(String dir, String how, int k, int rounds, String asks) throws IOException {
        try (DirectoryReader r = DirectoryReader.open(at(dir, how)); PrintStream o = new PrintStream(new BufferedOutputStream(System.out, 1 << 20), false, StandardCharsets.UTF_8)) {
            IndexSearcher s = new IndexSearcher(r); s.setSimilarity(new BM25Similarity(Float.parseFloat(System.getProperty("k1", "1.2")), Float.parseFloat(System.getProperty("b", "0.75")))); s.setQueryCache(null); List<String> lines = Files.readAllLines(Path.of(asks)); double[][] ms = new double[rounds][lines.size()]; TopDocs[] got = new TopDocs[lines.size()];
            // The first round warms the machine and is not counted.
            for (int round = -1; round < rounds; round++) for (int i = 0; i < lines.size(); i++) {
                String[] f = lines.get(i).split("\t", -1); long t = System.nanoTime(); got[i] = s.search(query(how, plain(f[1]), f.length > 2 ? plain(f[2]) : null), k); if (round >= 0) ms[round][i] = (System.nanoTime() - t) / 1e6;
            }
            for (int i = 0; i < lines.size(); i++) {
                double[] m = new double[rounds]; for (int j = 0; j < rounds; j++) m[j] = ms[j][i]; Arrays.sort(m); StringBuilder x = new StringBuilder(); x.append(lines.get(i).split("\t", -1)[0]).append('\t').append(String.format("%.3f", m[rounds / 2])).append('\t');
                for (ScoreDoc d : got[i].scoreDocs) x.append(d.doc + 1).append(':').append(d.score).append(' ');
                o.println(x.toString().trim());
            }
        }
    }
    public static void main(String[] a) throws IOException { if (a[0].equals("index")) index(a[1], a[2]); else search(a[1], a[2], Integer.parseInt(a[3]), Integer.parseInt(a[4]), a[5]); }
}
