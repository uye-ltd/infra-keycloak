package rocks.uye.keycloak;

import java.util.List;
import java.util.Map;

import org.jboss.logging.Logger;
import org.keycloak.forms.login.LoginFormsProvider;
import org.keycloak.headers.SecurityHeadersProvider;
import org.keycloak.http.HttpRequest;
import org.keycloak.models.AuthenticatorConfigModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.utils.FormMessage;
import org.keycloak.provider.ProviderConfigProperty;
import org.keycloak.provider.ProviderConfigurationBuilder;

/** What the registration and the reset page have in common: the box on the page and the check of its answer. */
final class Turnstile {

    static final String CLOUDFLARE = "https://challenges.cloudflare.com";

    static final String SITE_KEY = "turnstile.site.key";
    static final String SECRET_KEY = "turnstile.secret.key";

    /** In the events of Keycloak and in theme-resources/messages. */
    static final String ERROR = "turnstile_failed";
    private static final String MESSAGE = "turnstileFailed";

    /** Keycloak shows the secret property as asterisks in the console, in exports and in admin events. */
    static final List<ProviderConfigProperty> CONFIG = ProviderConfigurationBuilder.create()
            .property().name(SITE_KEY).label("Site key").type(ProviderConfigProperty.STRING_TYPE)
            .helpText("Public key of the Turnstile widget.").add()
            .property().name(SECRET_KEY).label("Secret key").type(ProviderConfigProperty.PASSWORD).secret(true)
            .helpText("Secret key of the Turnstile widget. Without it every request is refused.").add()
            .build();

    private static final Logger LOG = Logger.getLogger(Turnstile.class);

    private Turnstile() {
    }

    /** Puts the box on the page and allows its frame there. Only pages with the box reach Cloudflare. */
    static void show(KeycloakSession session, LoginFormsProvider form, AuthenticatorConfigModel config, String action) {
        if (value(config, SITE_KEY) == null || value(config, SECRET_KEY) == null) {
            LOG.warnf("Turnstile has no keys, so it refuses: %s", action);
            form.addError(message());
            return;
        }
        form.setAttribute("turnstileSiteKey", value(config, SITE_KEY));
        form.setAttribute("turnstileAction", action);
        form.addScript(CLOUDFLARE + "/turnstile/v0/api.js");
        session.getProvider(SecurityHeadersProvider.class).options().allowFrameSrc(CLOUDFLARE);
    }

    static boolean passed(KeycloakSession session, HttpRequest request, AuthenticatorConfigModel config, String action) {
        String refusal = Siteverify.CLOUDFLARE.refusal(
                value(config, SECRET_KEY),
                request.getDecodedFormParameters().getFirst("cf-turnstile-response"),
                session.getContext().getUri().getBaseUri().getHost(), // from KC_HOSTNAME, not from the request
                action);
        if (refusal != null) {
            LOG.warnf("Turnstile refused: %s: %s", action, refusal);
        }
        return refusal == null;
    }

    static FormMessage message() {
        return new FormMessage(null, MESSAGE);
    }

    private static String value(AuthenticatorConfigModel config, String name) {
        Map<String, String> values = config == null ? null : config.getConfig();
        String value = values == null ? null : values.get(name);
        return value == null || value.isBlank() ? null : value;
    }
}
