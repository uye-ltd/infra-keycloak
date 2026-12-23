package rocks.uye.keycloak;

import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.Authenticator;
import org.keycloak.authentication.authenticators.broker.IdpCreateUserIfUniqueAuthenticator;
import org.keycloak.authentication.authenticators.broker.IdpCreateUserIfUniqueAuthenticatorFactory;
import org.keycloak.authentication.authenticators.broker.util.ExistingUserInfo;
import org.keycloak.authentication.authenticators.broker.util.SerializedBrokeredIdentityContext;
import org.keycloak.broker.provider.BrokeredIdentityContext;
import org.keycloak.events.Errors;
import org.keycloak.models.AuthenticationExecutionModel.Requirement;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.UserModel;
import org.keycloak.models.credential.PasswordCredentialModel;
import org.keycloak.models.utils.FormMessage;

/**
 * First step after the first login with another provider. Keycloak itself creates an account for everybody who
 * comes that way, also while registration is off. It has to be a step of its own: only a required step can send
 * the visitor back to the login page.
 */
public final class BrokerRegistration extends IdpCreateUserIfUniqueAuthenticatorFactory {

    private static final Authenticator STEP = new Step();

    @Override
    public String getId() {
        return "uye-idp-registration";
    }

    @Override
    public String getDisplayType() {
        return "Known Account Or Open Registration";
    }

    @Override
    public String getHelpText() {
        return "Stops a visitor whose address has no account while the realm does not allow registration.";
    }

    @Override
    public Requirement[] getRequirementChoices() {
        return new Requirement[] {Requirement.REQUIRED, Requirement.DISABLED};
    }

    @Override
    public Authenticator create(KeycloakSession session) {
        return STEP;
    }

    // Extends the step that creates accounts, so both find an existing one in the same way.
    private static final class Step extends IdpCreateUserIfUniqueAuthenticator {

        @Override
        protected void authenticateImpl(AuthenticationFlowContext context, SerializedBrokeredIdentityContext serialized,
                BrokeredIdentityContext broker) {
            ExistingUserInfo known = broker.getEmail() == null ? null
                    : checkExistingUser(context, broker.getEmail(), serialized, broker);
            if (known != null) {
                distrustUnverified(context, known);
                context.success();
            } else if (broker.getEmail() != null && context.getRealm().isRegistrationAllowed()) {
                context.success();
            } else {
                context.getEvent().error(Errors.REGISTRATION_DISABLED);
                context.forkWithErrorMessage(new FormMessage(null, "brokerNoAccount", broker.getIdpConfig().getDisplayName()));
            }
        }

        /**
         * Anybody can register an address that is not theirs, and nobody can log in before it is verified. So the
         * password of such an account may be a stranger's, and must not survive when the owner of the address comes.
         */
        private static void distrustUnverified(AuthenticationFlowContext context, ExistingUserInfo known) {
            UserModel user = context.getSession().users().getUserById(context.getRealm(), known.getExistingUserId());
            if (!user.isEmailVerified()) {
                user.credentialManager().getStoredCredentialsByTypeStream(PasswordCredentialModel.TYPE).toList()
                        .forEach(password -> user.credentialManager().removeStoredCredentialById(password.getId()));
            }
        }
    }
}
