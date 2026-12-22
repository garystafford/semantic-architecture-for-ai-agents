import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import com.google.gson.JsonParser;
import org.apache.jena.rdf.model.Model;
import org.apache.jena.rdf.model.ModelFactory;
import org.apache.jena.shacl.Shapes;
import org.apache.jena.fuseki.main.FusekiServer;
import org.apache.jena.query.*;
import org.apache.jena.rdf.model.ResourceFactory;
import org.apache.jena.riot.*;
import org.apache.jena.system.Txn;
import org.apache.jena.tdb2.TDB2Factory;

/** An independent corporate book in the same read-only Fuseki service. */
public class Portfolio extends Harbor {
    static final String BOOK = System.getenv("BOOK_ID");

    static void load(Dataset ds, Path file) throws Exception {
        String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(Files.readAllBytes(file)));
        if (!hash.equals(BOOK)) throw new IllegalArgumentException("Wrong book graph");
        Txn.executeWrite(ds, () -> {
            RDFDataMgr.read(ds,file.toUri().toString(),Lang.NQUADS);
            graph(ds,"version").createResource(H+"release")
                .addProperty(ResourceFactory.createProperty(H+"id"),BOOK);
        });
    }

    /** Full releases use bounded batches of the same named graphs as the worked case. */
    static void full(Dataset db) throws Exception {
        var validation = ModelFactory.createDefaultModel();
        for (var file : List.of("publish", "portfolio"))
            validation.read(INPUT.resolve(file+".ttl").toUri().toString(), "TTL");
        var shapes = Shapes.parse(validation.getGraph());
        Txn.executeWrite(db, () -> {
            for (String name : List.of("finance", "fibo"))
                graph(db, "ontology").read(INPUT.resolve(name+".ttl").toUri().toString(), "TTL");
        });
        try (var input = Files.newBufferedReader(INPUT.resolve("rows.jsonl"))) {
            String line;
            int count = 0;
            Map<String, Model> batch = new HashMap<>();
            while ((line = input.readLine()) != null) {
                var row = JsonParser.parseString(line).getAsJsonArray();
                var kind = row.get(0).getAsString();
                var fields = row.get(1).getAsJsonObject();
                var key = fields.get("_id").getAsString();
                String uri = switch (kind) {
                    case "Party" -> PARTY + key;
                    case "Identity" -> H + fields.get("directory").getAsString() + ":" + key;
                    case "Edge", "Registration", "Activity", "Disclosure", "Code" ->
                        H + kind + ":" + java.net.URLEncoder.encode(key, java.nio.charset.StandardCharsets.UTF_8);
                    default -> throw new IllegalArgumentException(kind);
                };
                var facts = batch.computeIfAbsent(kind, k -> ModelFactory.createDefaultModel());
                var subject = facts.createResource(uri, facts.createResource(H + kind));
                for (var pair : fields.entrySet()) {
                    var name = pair.getKey();
                    var val = pair.getValue();
                    var property = facts.createProperty(H + name);
                    if (Set.of("holder", "investee", "party").contains(name))
                        subject.addProperty(property, facts.createResource(PARTY + val.getAsString()));
                    else if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isBoolean())
                        subject.addLiteral(property, val.getAsBoolean());
                    else if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isNumber())
                        subject.addLiteral(property, val.getAsLong());
                    else subject.addProperty(property, val.isJsonArray() ? val.toString() : val.getAsString());
                }
                var active = batch.computeIfAbsent("active", k -> ModelFactory.createDefaultModel());
                if (kind.equals("Party"))
                    active.createResource(uri, active.createResource(E +
                        (fields.get("is_parent").getAsBoolean() ? "GroupParent" : "LegalEntity")));
                if (kind.equals("Edge") && fields.get("disposition").getAsString().equals("active")
                        && !(fields.has("disputed") && fields.get("disputed").getAsBoolean()))
                    active.add(subject.getPropertyResourceValue(facts.createProperty(H+"holder")),
                               active.createProperty(E+"controlsDirectly"),
                               subject.getPropertyResourceValue(facts.createProperty(H+"investee")));
                if (++count % 5000 == 0) flush(db, batch, shapes);
                if (count % 100000 == 0) System.out.println("Validated " + count);
            }
            flush(db, batch, shapes);
            System.out.println("Validated source objects: " + count);
        }
        Txn.executeWrite(db, () -> graph(db,"version").createResource(H+"release")
            .addProperty(ResourceFactory.createProperty(H+"id"), BOOK));
    }

    static boolean version(Dataset ds,String id) {
        return Txn.calculateRead(ds, () -> graph(ds,"version").contains(
            ResourceFactory.createResource(H+"release"),ResourceFactory.createProperty(H+"id"),id));
    }

    public static void main(String[] args) throws Exception {
        if (BOOK==null || !BOOK.matches("[0-9a-f]{64}") || ID==null || !ID.matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("Unpinned release");
        Path book = Path.of("/books",BOOK);
        if (args[0].equals("publish") || args[0].equals("full")) {
            Files.createDirectory(book);
            Dataset staged = TDB2Factory.connectDataset(book.toString());
            if (args[0].equals("full")) full(staged);
            else load(staged,Path.of("/stage/book.nq"));
            var key=System.getenv("DIAGNOSTIC_ROOT");
            var full=probe(staged,key,true);
            var direct=probe(staged,key,false);
            if (!full.containsAll(direct) || full.equals(direct) || !full.equals(probe(staged,key,true)))
                throw new IllegalStateException("Control diagnostic failed");
            staged.close();
            Files.writeString(book.resolveSibling(BOOK+".ready"),BOOK,StandardOpenOption.CREATE_NEW);
            return;
        }
        Path base = Path.of("/tdb",ID);
        if (!Files.isDirectory(base) || !Files.isDirectory(book)
                || !Files.readString(book.resolveSibling(BOOK+".ready")).equals(BOOK))
            throw new IllegalStateException("Release not ready");
        Dataset db=TDB2Factory.connectDataset(base.toString());
        Dataset bookDb=TDB2Factory.connectDataset(book.toString());
        String token=Files.readString(Path.of("/run/secrets/graph")).strip();
        if (token.length()<32 || !version(db,ID) || !version(bookDb,BOOK))
            throw new IllegalStateException("Invalid graph version or credential");
        FusekiServer.create().port(3030)
            .addFilter("/*",(request,response,chain)->{
                var r=(HttpServletRequest)request;
                var out=(HttpServletResponse)response;
                String path=r.getRequestURI();
                String graphId=(path.startsWith("/book/") || path.startsWith("/membership/")) ? BOOK : ID;
                if (!token.equals(r.getHeader("X-Graph-Key")) || !graphId.equals(r.getHeader("X-Graph-Release"))) {
                    out.sendError(403);
                    return;
                }
                out.setHeader("X-Graph-Release",graphId);
                chain.doFilter(request,response);
            })
            .add("/facts",db,false)
            .add("/control",DatasetFactory.create(infer(db,true)),false)
            .add("/book",bookDb,false)
            .add("/membership",DatasetFactory.create(infer(bookDb,true)),false)
            .build().start().join();
    }
}
