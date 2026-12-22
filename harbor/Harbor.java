import com.google.gson.JsonParser;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.file.*;
import java.util.*;
import org.apache.jena.fuseki.main.FusekiServer;
import org.apache.jena.query.*;
import org.apache.jena.rdf.model.*;
import org.apache.jena.reasoner.ReasonerRegistry;
import org.apache.jena.shacl.*;
import org.apache.jena.system.Txn;
import org.apache.jena.tdb2.TDB2Factory;
import org.apache.jena.vocabulary.*;

/** Offline TDB2 writer and read-only Fuseki Main process, never concurrent writers. */
public class Harbor {
    static final String H = "urn:harbor:";
    static final String E = "https://example.org/esi/finance#";
    static final String PARTY = "https://example.org/esi/instance/entity/";
    static final Path INPUT = Path.of(System.getenv().getOrDefault("INPUT", "/stage"));
    static final String ID = System.getenv("GRAPH_ID");

    static Model graph(Dataset db, String name) {
        return db.getNamedModel(H + name);
    }

    static void publish(Dataset db) throws Exception {
        if (Txn.calculateRead(db, () -> db.listNames().hasNext()))
            throw new IllegalStateException("Use a new staging database");
        var shapes = Shapes.parse(ModelFactory.createDefaultModel()
                .read(INPUT.resolve("publish.ttl").toUri().toString(), "TTL").getGraph());
        Txn.executeWrite(db, () -> {
            for (String name : List.of("finance", "fibo"))
                graph(db, "ontology").read(INPUT.resolve(name + ".ttl").toUri().toString(), "TTL");
        });
        try (var input = Files.newBufferedReader(INPUT.resolve("rows.jsonl"))) {
            String line;
            int n = 0;
            Map<String,Model> batch = new HashMap<>();
            while ((line = input.readLine()) != null) {
                var item = JsonParser.parseString(line).getAsJsonArray();
                String kind = item.get(0).getAsString();
                var fields = item.get(1).getAsJsonObject();
                String key = fields.get("_id").getAsString();
                String uri = switch (kind) {
                    case "Party" -> PARTY + key;
                    case "Identity" -> H + fields.get("directory").getAsString() + ":" + key;
                    case "Edge" -> H + "edge:" + key;
                    case "Code" -> H + fields.get("scheme").getAsString() + ":" +
                            java.net.URLEncoder.encode(key, java.nio.charset.StandardCharsets.UTF_8);
                    default -> throw new IllegalArgumentException(kind);
                };
                var facts = batch.computeIfAbsent(kind, k -> ModelFactory.createDefaultModel());
                var subject = facts.createResource(uri, facts.createResource(H + kind));
                for (var pair : fields.entrySet()) {
                    String name = pair.getKey(), value = pair.getValue().getAsString();
                    var p = facts.createProperty(H + name);
                    if (Set.of("holder", "investee", "party").contains(name))
                        subject.addProperty(p, facts.createResource(PARTY + value));
                    else subject.addProperty(p, value);
                }
                var base = batch.computeIfAbsent("active", k -> ModelFactory.createDefaultModel());
                if (kind.equals("Party"))
                    base.createResource(uri, base.createResource(E +
                            (fields.get("is_parent").getAsBoolean() ? "GroupParent" : "LegalEntity")));
                if (kind.equals("Edge") && fields.get("disposition").getAsString().equals("active"))
                    base.add(subject.getPropertyResourceValue(facts.createProperty(H+"holder")),
                             base.createProperty(E+"controlsDirectly"),
                             subject.getPropertyResourceValue(facts.createProperty(H+"investee")));
                if (++n % 5000 == 0) flush(db, batch, shapes);
            }
            flush(db, batch, shapes);
            System.out.println("Validated source objects: " + n);
        }
        Txn.executeWrite(db, () -> graph(db,"version").createResource(H+"release")
                .addProperty(ResourceFactory.createProperty(H+"id"),ID));
    }

    static void flush(Dataset db, Map<String, Model> batch, Shapes shapes) {
        batch.forEach((name, data) -> {
            if (!name.equals("active") && !ShaclValidator.get().conforms(shapes, data.getGraph()))
                throw new IllegalArgumentException("Publication SHACL: " + name);
        });
        Txn.executeWrite(db, () -> batch.forEach((name, data) -> {
            var target = graph(db,name);
            long before = target.size();
            target.add(data);
            if (target.size() != before + data.size() || !target.containsAll(data))
                throw new IllegalStateException("TDB projection mismatch: " + name);
        }));
        batch.clear();
    }

    static Model infer(Dataset db, boolean transitive) {
        Model base = Txn.calculateRead(db, () -> ModelFactory.createDefaultModel()
                .add(graph(db,"ontology")).add(graph(db,"active")));
        if (!transitive)
            base.removeAll(base.createResource(E+"controls"), RDF.type, OWL.TransitiveProperty);
        var model = ModelFactory.createInfModel(ReasonerRegistry.getOWLMicroReasoner(), base);
        model.prepare();
        return model;
    }

    static Set<String> probe(Dataset db, String key, boolean transitive) {
        if (!key.matches("K[A-F0-9]{16}")) throw new IllegalArgumentException();
        Model model = infer(db, transitive);
        var result = new TreeSet<String>();
        String query = "SELECT DISTINCT ?member WHERE { <"+PARTY+key+"> <"+E+"controls> ?member }";
        try (var q = QueryExecutionFactory.create(query, model)) {
            q.execSelect().forEachRemaining(row -> result.add(row.getResource("member").getURI()));
        } finally {
            model.close();
        }
        System.out.println("Diagnostic transitive=" + transitive + " " + result);
        return result;
    }

    public static void main(String[] args) throws Exception {
        if (ID == null || !ID.matches("[0-9a-f]{64}")) throw new IllegalArgumentException("graph");
        Path path = Path.of(System.getenv().getOrDefault("TDB", "/tdb"),ID);
        boolean writer = args[0].equals("publish");
        if (writer) Files.createDirectory(path);
        else if (!Files.isDirectory(path)) throw new IllegalStateException("Missing graph");
        var db = TDB2Factory.connectDataset(path.toString());
        if (writer) {
            publish(db);
            String key = System.getenv("DIAGNOSTIC_ROOT");
            if (key != null) {
                var before = probe(db,key,true);
                var direct = probe(db,key,false);
                if (!before.containsAll(direct) || before.equals(direct) || !before.equals(probe(db,key,true)))
                    throw new IllegalStateException("Transitivity diagnostic failed");
            }
            db.close();
            Files.writeString(INPUT.resolve("validated"), ID, StandardOpenOption.CREATE_NEW);
            return;
        }
        String token = Files.readString(Path.of("/run/secrets/graph")).strip();
        if (token.length()<32 || !Txn.calculateRead(db, () -> graph(db,"version")
                .contains(ResourceFactory.createResource(H+"release"),ResourceFactory.createProperty(H+"id"),ID)))
            throw new IllegalStateException("Graph version or credentials");
        FusekiServer.create().port(3030)
            .addFilter("/*", (request,response,chain) -> {
                var r = (HttpServletRequest)request;
                var out = (HttpServletResponse)response;
                if (!token.equals(r.getHeader("X-Graph-Key")) || !ID.equals(r.getHeader("X-Graph-Release"))) {
                    out.sendError(403);
                    return;
                }
                out.setHeader("X-Graph-Release", ID);
                chain.doFilter(request,response);
            })
            .add("/facts",db,false)
            .add("/control",DatasetFactory.create(infer(db,true)),false)
            .build().start().join();
    }
}
