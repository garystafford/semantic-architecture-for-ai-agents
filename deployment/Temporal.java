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
        if(!version.matches("[a-f0-9]{64}") || token.length()<40) throw new IOException("configuration");
        Path base=Path.of("/graphs",version);
        Path ready=Path.of("/graphs",version+".ready");
        if(!Files.exists(ready)){
            Path tmp=Files.createTempDirectory(Path.of("/graphs"),"loading-");
            Dataset load=TDB2Factory.connectDataset(tmp.toString());
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            try(var input=new GZIPInputStream(new DigestInputStream(Files.newInputStream(Path.of("/release/graph.nq.gz")),hash))){
                Txn.executeWrite(load,()->RDFDataMgr.read(load,input,Lang.NQUADS));
            }
            if(!HexFormat.of().formatHex(hash.digest()).equals(version)) throw new IOException("digest");
            load.close();
            Files.writeString(ready,tmp.getFileName().toString(),StandardOpenOption.CREATE_NEW);
            System.out.println("Published graph "+version);
        }
        Dataset db=TDB2Factory.connectDataset(Path.of("/graphs",Files.readString(ready)).toString());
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
