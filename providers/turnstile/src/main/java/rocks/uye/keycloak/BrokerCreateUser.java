package rocks.uye.keycloak;

import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.Authenticator;
import org.keycloak.authentication.authenticators.broker.IdpCreateUserIfUniqueAuthenticator;
import org.keycloak.authentication.authenticators.broker.IdpCreateUserIfUniqueAuthenticatorFactory;
import org.keycloak.authentication.authenticators.broker.util.SerializedBrokeredIdentityContext;
import org.keycloak.broker.provider.BrokeredIdentityContext;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.UserModel;
import org.keycloak.models.UserModel.RequiredAction;

/** Keycloak's "Create User If Unique" for accounts that have an email and nothing else, and need consent. */
public final class BrokerCreateUser extends IdpCreateUserIfUniqueAuthenticatorFactory {

    private static final Authenticator STEP = new Step();

    @Override
    public String getId() {
        return "uye-idp-create-user";
    }

    @Override
    public String getDisplayType() {
        return "Create User If Unique, With Consent";
    }

    @Override
    public String getHelpText() {
        return "Like \"Create User If Unique\", but stores no name and asks the new user to accept the terms.";
    }

    @Override
    public Authenticator create(KeycloakSession session) {
        return STEP;
    }

    private static final class Step extends IdpCreateUserIfUniqueAuthenticator {

        @Override
        protected void userRegisteredSuccess(AuthenticationFlowContext context, UserModel user,
                SerializedBrokeredIdentityContext serialized, BrokeredIdentityContext broker) {
            // Accepting it stores the time, as the checkbox on the registration page does.
            user.addRequiredAction(RequiredAction.TERMS_AND_CONDITIONS);
            user.setFirstName(null);
            user.setLastName(null);
        }
    }
}
