package rocks.uye.keycloak;

import org.keycloak.models.ClientModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.theme.DefaultThemeSelectorProvider;
import org.keycloak.theme.DefaultThemeSelectorProviderFactory;
import org.keycloak.theme.Theme;
import org.keycloak.theme.ThemeSelectorProvider;

/**
 * Lets a client have its own mail theme, with the attribute {@code email_theme}. Keycloak itself knows only
 * {@code login_theme}; every other choice stays with it.
 */
public final class ClientMailTheme extends DefaultThemeSelectorProviderFactory {

    @Override
    public String getId() {
        return "uye-client-mail-theme";
    }

    /** Above zero, so that Keycloak takes this selector instead of its own. */
    @Override
    public int order() {
        return 1;
    }

    @Override
    public ThemeSelectorProvider create(KeycloakSession session) {
        return new Selector(session);
    }

    private static final class Selector extends DefaultThemeSelectorProvider {

        private final KeycloakSession session;

        Selector(KeycloakSession session) {
            super(session);
            this.session = session;
        }

        @Override
        public String getThemeName(Theme.Type type) {
            ClientModel client = type == Theme.Type.EMAIL ? client() : null;
            String name = client == null ? null : client.getAttribute("email_theme");
            return name == null || name.isEmpty() ? super.getThemeName(type) : name;
        }

        /**
         * The client that the user logs in to. In a request of an administrator the client of the session is the
         * administrator's own, from another realm; the one that the mail is about is then in the address.
         */
        private ClientModel client() {
            RealmModel realm = session.getContext().getRealm();
            ClientModel client = session.getContext().getClient();
            if (realm == null || client != null && client.getRealm().equals(realm)) {
                return client;
            }
            String id = session.getContext().getUri().getQueryParameters().getFirst("client_id");
            return id == null ? null : realm.getClientByClientId(id);
        }
    }
}
