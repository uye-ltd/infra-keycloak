package rocks.uye.keycloak;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.StringJoiner;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.BooleanNode;
import org.keycloak.util.JsonSerialization;

/** Asks Cloudflare whether a Turnstile answer is good. Everything but a clear yes is a refusal. */
final class Siteverify {

    /** Not a setting on purpose: whoever could change it could switch the check off. */
    static final Siteverify CLOUDFLARE = new Siteverify(
            URI.create(Turnstile.CLOUDFLARE + "/turnstile/v0/siteverify"), Duration.ofSeconds(5));

    private static final int LONGEST_TOKEN = 2048;

    // Follows no redirects.
    private static final HttpClient CLIENT = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();

    private final URI endpoint;
    private final Duration limit;

    Siteverify(URI endpoint, Duration limit) {
        this.endpoint = endpoint;
        this.limit = limit;
    }

    /**
     * Returns why the answer is refused, or null if it is good. The text goes to the log, so it never
     * contains the token, the secret or anything about the visitor.
     */
    String refusal(String secret, String token, String hostname, String action) {
        if (secret == null || secret.isBlank()) {
            return "no secret key";
        }
        if (token == null || token.isBlank()) {
            return "no token";
        }
        if (token.length() > LONGEST_TOKEN) {
            return "token too long";
        }
        // Without the address of the visitor: on LAN and VPN Cloudflare sees another one than Keycloak.
        HttpRequest request = HttpRequest.newBuilder(endpoint)
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString("secret=" + encode(secret) + "&response=" + encode(token)))
                .build();
        HttpResponse<String> response;
        CompletableFuture<HttpResponse<String>> call = CLIENT.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        try {
            // One limit for everything, also for an answer that arrives byte by byte.
            response = call.get(limit.toMillis(), TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            call.cancel(true);
            return "timeout";
        } catch (ExecutionException e) {
            return "no connection: " + e.getCause().getClass().getSimpleName();
        } catch (InterruptedException e) {
            call.cancel(true);
            Thread.currentThread().interrupt();
            return "interrupted";
        }
        if (response.statusCode() != 200) {
            return "status " + response.statusCode();
        }
        return refusal(response.body(), hostname, action);
    }

    private static String refusal(String body, String hostname, String action) {
        JsonNode answer;
        try {
            answer = JsonSerialization.readValue(body, JsonNode.class);
        } catch (IOException e) {
            return "malformed answer";
        }
        if (answer == null || !(answer.get("success") instanceof BooleanNode success)) {
            return "malformed answer";
        }
        if (!success.booleanValue()) {
            return "refused by Cloudflare: " + codes(answer.path("error-codes"));
        }
        // A token from another site or from another page of this one.
        if (hostname == null || !hostname.equalsIgnoreCase(answer.path("hostname").textValue())) {
            return "wrong hostname";
        }
        if (!action.equals(answer.path("action").textValue())) {
            return "wrong action";
        }
        return null;
    }

    private static String codes(JsonNode codes) {
        StringJoiner known = new StringJoiner(", ").setEmptyValue("no reason");
        for (JsonNode code : codes) {
            if (code.asText().matches("[a-z-]{1,40}")) {
                known.add(code.asText());
            }
        }
        return known.toString();
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }
}
