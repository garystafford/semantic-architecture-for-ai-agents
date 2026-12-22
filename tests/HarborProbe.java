import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import org.apache.jena.query.*;
import org.apache.jena.tdb2.TDB2Factory;

/** Offline test only. Run the service's exact SELECTs against a closed TDB2 copy. */
public class HarborProbe {
    public static void main(String[] args) throws Exception {
        var facts = TDB2Factory.connectDataset(args[0]);
        var inferred = DatasetFactory.create(Harbor.infer(facts, true));
        var in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        while ((line = in.readLine()) != null) {
            String[] parts = line.split(" ",2);
            String query = new String(Base64.getDecoder().decode(parts[1]), StandardCharsets.UTF_8);
            var data = parts[0].equals("control") ? inferred : facts;
            var out = new ByteArrayOutputStream();
            facts.begin(ReadWrite.READ);
            try (var q = QueryExecutionFactory.create(query, data)) {
                ResultSetFormatter.outputAsJSON(out, q.execSelect());
            } finally {
                facts.end();
            }
            System.out.println("RESULT " + Base64.getEncoder().encodeToString(out.toByteArray()));
        }
        facts.close();
    }
}
