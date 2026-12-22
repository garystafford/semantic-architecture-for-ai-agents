import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.apache.jena.query.*;

/** Isolated policy/graph variants. No public ports, no production writes. */
public class BookProbe {
    public static void main(String[] args) throws Exception {
        Dataset ds=DatasetFactory.createTxnMem();
        Portfolio.load(ds,Path.of(args[0]));
        Dataset inferred=DatasetFactory.create(Harbor.infer(ds,true));
        var in = new BufferedReader(new InputStreamReader(System.in));
        String line;
        while ((line=in.readLine())!=null) {
            var fields=line.split(" ",2);
            var selected=fields[0].equals("membership") ? inferred : ds;
            String query = new String(Base64.getDecoder().decode(fields[1]));
            try(var q=QueryExecutionFactory.create(query,selected)){
                var out=new ByteArrayOutputStream();
                ResultSetFormatter.outputAsJSON(out,q.execSelect());
                System.out.println("RESULT "+Base64.getEncoder().encodeToString(out.toByteArray()));
            }
        }
        ds.close();
    }
}
