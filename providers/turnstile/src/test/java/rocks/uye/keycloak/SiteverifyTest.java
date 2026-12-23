package rocks.uye.keycloak;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class SiteverifyTest {

    private static final String GOOD = """
            {"success": true, "hostname": "auth.example.org", "action": "register", "error-codes": []}""";

    private final ExecutorService threads = Executors.newCachedThreadPool();
    private HttpServer server;
    private String received;
    private String receivedType;

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.setExecutor(threads);
        server.start();
    }

    @AfterEach
    void stop() {
        server.stop(0);
        threads.shutdownNow();
    }

    @Test
    void acceptsAGoodAnswer() {
        answer(200, GOOD);
        assertNull(refusal("a secret&", "a token="));
        assertEquals("secret=a+secret%26&response=a+token%3D", received);
        assertEquals("application/x-www-form-urlencoded", receivedType);
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", " "})
    void refusesWithoutSecretOrToken(String nothing) {
        answer(200, GOOD);
        assertEquals("no secret key", refusal(nothing, "token"));
        assertEquals("no token", refusal("secret", nothing));
        assertNull(received, "nothing to ask Cloudflare about");
    }

    @Test
    void refusesATokenThatIsTooLong() {
        answer(200, GOOD);
        assertNull(refusal("secret", "x".repeat(2048)));
        assertEquals("token too long", refusal("secret", "x".repeat(2049)));
    }

    @ParameterizedTest
    @ValueSource(ints = {201, 204, 400, 403, 429, 500, 503})
    void refusesAnotherStatus(int status) {
        answer(status, status == 204 ? "" : GOOD);
        assertEquals("status " + status, refusal("secret", "token"));
    }

    @Test
    void doesNotFollowARedirect() {
        server.createContext("/moved", exchange -> respond(exchange, 200, GOOD));
        server.createContext("/", exchange -> {
            exchange.getResponseHeaders().add("Location", "/moved");
            respond(exchange, 302, "");
        });
        assertEquals("status 302", refusal("secret", "token"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "<html>", "[]", "null", "true", "{}", "{\"success\": null}", "{\"success\": \"true\"}",
            "{\"success\": 1}", "{\"success\": true"})
    void refusesAMalformedAnswer(String body) {
        answer(200, body);
        assertEquals("malformed answer", refusal("secret", "token"));
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "[\"timeout-or-duplicate\"]                        | timeout-or-duplicate",
            "[\"invalid-input-secret\", \"bad-request\"]       | invalid-input-secret, bad-request",
            "[\"line\\nbreak\", \"a@example.org\", 7]          | no reason",
            "[]                                                | no reason",
            "null                                              | no reason"})
    void refusesWithTheReasonOfCloudflare(String codes, String reason) {
        answer(200, GOOD.replace("true", "false").replace("[]", codes));
        assertEquals("refused by Cloudflare: " + reason, refusal("secret", "token"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"\"example.org\"", "\"auth.example.org.evil.example\"", "\"\"", "null"})
    void refusesATokenOfAnotherSite(String hostname) {
        answer(200, GOOD.replace("\"auth.example.org\"", hostname));
        assertEquals("wrong hostname", refusal("secret", "token"));
    }

    @Test
    void refusesWhenOwnHostnameIsUnknown() {
        answer(200, GOOD.replace("\"auth.example.org\"", "null"));
        assertEquals("wrong hostname", verifier(Duration.ofSeconds(5)).refusal("secret", "token", null, "register"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"\"reset\"", "\"\"", "null"})
    void refusesATokenOfAnotherPage(String action) {
        answer(200, GOOD.replace("\"register\"", action));
        assertEquals("wrong action", refusal("secret", "token"));
    }

    @Test
    void refusesWhenNoAnswerComes() {
        server.createContext("/", exchange -> sleep());
        assertEquals("timeout", impatient());
    }

    @Test
    void refusesWhenTheAnswerDoesNotEnd() {
        server.createContext("/", exchange -> {
            exchange.sendResponseHeaders(200, 0);
            OutputStream body = exchange.getResponseBody();
            body.write(GOOD.getBytes(StandardCharsets.UTF_8));
            body.flush();
            sleep();
        });
        assertEquals("timeout", impatient());
    }

    @Test
    void refusesWithoutConnection() {
        server.stop(0);
        assertEquals("no connection: ConnectException", refusal("secret", "token"));
    }

    @Test
    void keycloakTreatsTheSecretKeyAsSecret() {
        assertTrue(Turnstile.CONFIG.stream().allMatch(
                property -> property.isSecret() == property.getName().equals(Turnstile.SECRET_KEY)));
    }

    private String refusal(String secret, String token) {
        return verifier(Duration.ofSeconds(5)).refusal(secret, token, "auth.example.org", "register");
    }

    private String impatient() {
        return assertTimeoutPreemptively(Duration.ofSeconds(3), () ->
                verifier(Duration.ofMillis(300)).refusal("secret", "token", "auth.example.org", "register"));
    }

    private Siteverify verifier(Duration limit) {
        return new Siteverify(URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/siteverify"), limit);
    }

    private void answer(int status, String body) {
        HttpHandler handler = exchange -> {
            received = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            receivedType = exchange.getRequestHeaders().getFirst("Content-Type");
            respond(exchange, status, body);
        };
        server.createContext("/", handler);
    }

    private static void respond(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.sendResponseHeaders(status, bytes.length == 0 ? -1 : bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }

    private static void sleep() {
        try {
            Thread.sleep(10_000);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
