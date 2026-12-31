import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.apache.lucene.analysis.TokenStream;
import org.apache.lucene.analysis.core.WhitespaceAnalyzer;
import org.apache.lucene.analysis.tokenattributes.*;
import org.apache.lucene.document.*;
import org.apache.lucene.index.*;
import org.apache.lucene.search.*;
import org.apache.lucene.search.similarities.BM25Similarity;
import org.apache.lucene.store.MMapDirectory;

/**
 * Lucene over the made corpus: every chunk as docs.bin tells it, its words with their counts, and one more word that fills it up to its length.
 *
 *   index DIR WORDS
 *   search DIR K ROUNDS SEARCHES     SEARCHES: a line a search, its name, a tab, its words. One thread. A line a search comes out: name, middle and longest time in ms, the best chunks.
 */
public class LuceneMade {
    static class Held extends TokenStream {
        final CharTermAttribute term = addAttribute(CharTermAttribute.class); final TermFrequencyAttribute often = addAttribute(TermFrequencyAttribute.class); String[] words; byte[] b = new byte[512]; int n, at, rest;
        @Override public boolean incrementToken() {
            clearAttributes(); if (at < n) { term.append(words[b[2 * at]]); often.setTermFrequency(b[2 * at + 1] & 255); rest -= b[2 * at + 1] & 255; at++; return true; }
            if (rest > 0) { term.append("rest"); often.setTermFrequency(rest); rest = 0; return true; } return false;
        }
    }
    static void index(String dir, String wordsFile) throws IOException {
        long t = System.nanoTime(); IndexWriterConfig c = new IndexWriterConfig(new WhitespaceAnalyzer()); c.setSimilarity(new BM25Similarity(1.2f, 0.75f)); c.setOpenMode(IndexWriterConfig.OpenMode.CREATE); c.setRAMBufferSizeMB(1500); c.setMergePolicy(new LogDocMergePolicy()); c.setUseCompoundFile(false);
        FieldType body = new FieldType(); body.setTokenized(true); body.setIndexOptions(IndexOptions.DOCS_AND_FREQS); body.freeze(); Held h = new Held(); h.words = Files.readAllLines(Path.of(wordsFile)).stream().map(l -> l.split(" ")[0]).toArray(String[]::new); int n = 0;
        try (IndexWriter w = new IndexWriter(new MMapDirectory(Path.of(dir, "lucene_made")), c); DataInputStream in = new DataInputStream(new BufferedInputStream(new FileInputStream(dir + "/docs.bin"), 1 << 22))) {
            Document d = new Document(); d.add(new Field("body", h, body));
            for (int lo; (lo = in.read()) >= 0; n++) { h.rest = lo | in.read() << 8; h.n = in.read(); h.at = 0; in.readFully(h.b, 0, 2 * h.n); w.addDocument(d); }
            System.err.printf("%d added %.0f s%n", n, (System.nanoTime() - t) / 1e9); w.forceMerge(1);
        }
        long size = 0; try (var s = Files.list(Path.of(dir, "lucene_made"))) { for (Path p : (Iterable<Path>) s::iterator) size += Files.size(p); }
        System.out.printf("{\"engine\": \"lucene\", \"chunks\": %d, \"build s\": %.0f, \"index mb\": %.0f}%n", n, (System.nanoTime() - t) / 1e9, size / 1e6);
    }
    static void search(String dir, int k, int rounds, String asks) throws IOException {
        try (DirectoryReader r = DirectoryReader.open(new MMapDirectory(Path.of(dir, "lucene_made")))) {
            IndexSearcher s = new IndexSearcher(r); s.setSimilarity(new BM25Similarity(1.2f, 0.75f)); s.setQueryCache(null); List<String> lines = Files.readAllLines(Path.of(asks)); double[][] ms = new double[lines.size()][rounds]; TopDocs[] got = new TopDocs[lines.size()];
            for (int round = -2; round < rounds; round++) for (int i = 0; i < lines.size(); i++) {
                BooleanQuery.Builder b = new BooleanQuery.Builder(); for (String w : lines.get(i).split("\t")[1].split(" ")) b.add(new TermQuery(new Term("body", w)), BooleanClause.Occur.SHOULD);
                long t = System.nanoTime(); got[i] = s.search(b.build(), k); if (round >= 0) ms[i][round] = (System.nanoTime() - t) / 1e6;
            }
            for (int i = 0; i < lines.size(); i++) { Arrays.sort(ms[i]); StringBuilder x = new StringBuilder(); for (ScoreDoc d : got[i].scoreDocs) x.append(d.doc + 1).append(' '); System.out.printf("%s\t%.2f\t%.2f\t%s%n", lines.get(i).split("\t")[0], ms[i][rounds / 2], ms[i][rounds - 1], x.toString().trim()); }
        }
    }
    public static void main(String[] a) throws IOException { if (a[0].equals("index")) index(a[1], a[2]); else search(a[1], Integer.parseInt(a[2]), Integer.parseInt(a[3]), a[4]); }
}
