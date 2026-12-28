import java.nio.file.*;
import java.util.HexFormat;
import java.io.*;
import java.security.*;
import java.util.zip.GZIPInputStream;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.apache.jena.query.*;
import org.apache.jena.fuseki.main.FusekiServer;
import org.apache.jena.riot.*;
import org.apache.jena.tdb2.TDB2Factory;
import org.apache.jena.system.Txn;

public class Temporal {
    public static void main(String[] args) throws Exception {
        String version=System.getenv("GRAPH_VERSION");
        String token=Files.readString(Path.of("/run/secrets/graph")).strip();
        boolean live = "1".equals(System.getenv("HARBOR_OPERATIONAL"));
        if(!version.matches("[a-f0-9]{64}") || token.length()<40) throw new IOException("configuration");
        Path base=Path.of("/graphs",version);
        Path ready=Path.of("/graphs",version+".ready");
        if(!Files.exists(ready)){
            Path tmp=Files.createTempDirectory(Path.of("/graphs"),"loading-");
            Dataset load=TDB2Factory.connectDataset(tmp.toString());
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            try(var input=new GZIPInputStream(live ? Files.newInputStream(Path.of("/release/graph.nq.gz")) : new DigestInputStream(Files.newInputStream(Path.of("/release/graph.nq.gz")),hash))){
                Txn.executeWrite(load,()->RDFDataMgr.read(load,input,Lang.NQUADS));
            }
            if(!live && !HexFormat.of().formatHex(hash.digest()).equals(version)) throw new IOException("digest");
            load.close();
            Files.writeString(ready,tmp.getFileName().toString(),StandardOpenOption.CREATE_NEW);
            System.out.println("Published graph "+version);
        }
        Dataset db=TDB2Factory.connectDataset(Path.of("/graphs",Files.readString(ready)).toString());
        if (live) {
            String publisher=Files.readString(Path.of("/run/secrets/publisher")).strip();
            if(publisher.length()<40) throw new IOException("publisher");
            var port=com.sun.net.httpserver.HttpServer.create(new java.net.InetSocketAddress(3032), 8);
            port.createContext("/assert", exchange -> {
                try(exchange) {
                    var headers=exchange.getRequestHeaders();
                    if(!exchange.getRequestMethod().equals("POST")
                        || !publisher.equals(headers.getFirst("X-Publisher"))
                        || !version.equals(headers.getFirst("X-Graph-Release"))) {
                        exchange.sendResponseHeaders(403,-1); return;
                    }
                    // Single immutable, replayable assertion. Never accept raw update queries.
                    String graph=headers.getFirst("X-Context"), subject=headers.getFirst("X-From"),
                        object=headers.getFirst("X-To"), predicate=headers.getFirst("X-Relation");
                    boolean link=predicate!=null && predicate.matches("urn:harbor:credit:[A-Za-z0-9_.]+");
                    String key=link ? "urn:harbor:credit:[A-Za-z0-9%_./:~-]{1,480}" : "[A-Za-z0-9_.:-]{1,256}";
                    if(graph==null || !graph.matches("urn:hc16:[a-z][a-z0-9_]{0,19}:assertion:[A-Za-z0-9%_.~-]{1,224}")
                         || subject==null || !subject.matches(key)
                         || object==null || !object.matches(key)
                         || predicate==null || (!link && !java.util.Set.of("controlsDirectly","resolvedTo").contains(predicate))) {
                        exchange.sendResponseHeaders(400,-1); return;
                    }
                    String prefix=link ? "" : "urn:hc16:";
                    String uri = link ? predicate : predicate.equals("controlsDirectly") ?
                        "https://example.org/esi/finance#controlsDirectly" : "urn:hc16:resolvedTo";
                    try {
                        Txn.executeWrite(db,()->{
                            var model=db.getNamedModel(graph);
                            var claim=model.createStatement(model.createResource(prefix+subject),
                                model.createProperty(uri),model.createResource(prefix+object));
                            if(!model.isEmpty() && !(model.size()==1 && model.contains(claim)))
                                throw new IllegalStateException("conflicting assertion");
                            model.add(claim);
                        });
                        exchange.sendResponseHeaders(204,-1);
                    } catch(IllegalStateException e) {exchange.sendResponseHeaders(409,-1);}
                }
            });
            port.start();
        }
        // The viewer has no business credential. Serve an immutable snapshot
        // of exactly one publication-controlled vocabulary in its own dataset.
        Dataset terms = DatasetFactory.createTxnMem();
        Txn.executeRead(db, () -> Txn.executeWrite(terms, () ->
            terms.getDefaultModel().add(db.getNamedModel("urn:hc16:ontology"))));
        FusekiServer.create().port(3031).addFilter("/*",(req,resp,chain)->{
            var r=(HttpServletRequest)req;var out=(HttpServletResponse)resp;
            if(!r.getRequestURI().equals("/definitions/query")
                || !version.equals(r.getHeader("X-Graph-Release"))){out.sendError(403);return;}
            out.setHeader("X-Graph-Release",version);chain.doFilter(req,resp);
        }).add("/definitions",terms,false).build().start();
        FusekiServer.create().port(3030).addFilter("/*",(req,resp,chain)->{
            var r=(HttpServletRequest)req;var out=(HttpServletResponse)resp;
            if(!r.getRequestURI().equals("/ontology/query") || !token.equals(r.getHeader("X-Graph-Key"))
               ||!version.equals(r.getHeader("X-Graph-Release"))){out.sendError(403);return;}
            out.setHeader("X-Graph-Release",version);chain.doFilter(req,resp);
        }).add("/ontology",db,false).build().start().join();
    }
}
