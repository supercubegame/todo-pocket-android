import com.sun.source.util.JavacTask;
import java.nio.file.*;
import java.util.*;
import javax.tools.*;

// Parse only: catches invalid Java syntax before SDK setup; Gradle remains the type/Android gate.
class Task6466SyntaxGate {
    public static void main(String[] args) throws Exception {
        Path source = Path.of(args[0]);
        List<Path> files;
        try (var walk = Files.walk(source)) {
            files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).sorted().toList();
        }
        if (files.isEmpty()) throw new IllegalStateException("No test Java sources under " + source);
        var compiler = ToolProvider.getSystemJavaCompiler();
        var diagnostics = new DiagnosticCollector<JavaFileObject>();
        try (var fm = compiler.getStandardFileManager(diagnostics, Locale.ROOT, java.nio.charset.StandardCharsets.UTF_8)) {
            var task = (JavacTask) compiler.getTask(null, fm, diagnostics, List.of("-source", "17", "-proc:none"), null, fm.getJavaFileObjectsFromPaths(files));
            task.parse();
        }
        boolean failed = false;
        for (var d : diagnostics.getDiagnostics()) if (d.getKind() == Diagnostic.Kind.ERROR) {
            failed = true;
            System.err.printf("%s:%d:%d: %s%n", d.getSource().getName(), d.getLineNumber(), d.getColumnNumber(), d.getMessage(Locale.ROOT));
        }
        if (failed) System.exit(1);
        System.out.println("JAVA17_SYNTAX_ONLY PASS files=" + files.size());
    }
}
