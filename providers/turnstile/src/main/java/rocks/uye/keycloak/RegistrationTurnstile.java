package rocks.uye.keycloak;

import java.util.List;

import org.keycloak.Config;
import org.keycloak.authentication.FormAction;
import org.keycloak.authentication.FormActionFactory;
import org.keycloak.authentication.FormContext;
import org.keycloak.authentication.ValidationContext;
import org.keycloak.forms.login.LoginFormsProvider;
import org.keycloak.models.AuthenticationExecutionModel.Requirement;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;
import org.keycloak.provider.ProviderConfigProperty;

/** Turnstile on the registration page. */
public final class RegistrationTurnstile implements FormAction, FormActionFactory {

    private static final String ACTION = "register";

    @Override
    public void buildPage(FormContext context, LoginFormsProvider form) {
        Turnstile.show(context.getSession(), form, context.getAuthenticatorConfig(), ACTION);
    }

    @Override
    public void validate(ValidationContext context) {
        if (Turnstile.passed(context.getSession(), context.getHttpRequest(), context.getAuthenticatorConfig(), ACTION)) {
            context.success();
            return;
        }
        context.error(Turnstile.ERROR);
        context.validationError(context.getHttpRequest().getDecodedFormParameters(), List.of(Turnstile.message()));
        // Otherwise a robot would still learn which addresses have an account.
        context.excludeOtherErrors();
    }

    @Override
    public void success(FormContext context) {
    }

    @Override
    public boolean requiresUser() {
        return false;
    }

    @Override
    public boolean configuredFor(KeycloakSession session, RealmModel realm, UserModel user) {
        return true;
    }

    @Override
    public void setRequiredActions(KeycloakSession session, RealmModel realm, UserModel user) {
    }

    @Override
    public String getId() {
        return "uye-registration-turnstile";
    }

    @Override
    public String getDisplayType() {
        return "Turnstile";
    }

    @Override
    public String getHelpText() {
        return "Refuses a registration that Cloudflare Turnstile does not confirm.";
    }

    @Override
    public String getReferenceCategory() {
        return "turnstile";
    }

    @Override
    public boolean isConfigurable() {
        return true;
    }

    @Override
    public List<ProviderConfigProperty> getConfigProperties() {
        return Turnstile.CONFIG;
    }

    @Override
    public Requirement[] getRequirementChoices() {
        return new Requirement[] {Requirement.REQUIRED, Requirement.DISABLED};
    }

    @Override
    public boolean isUserSetupAllowed() {
        return false;
    }

    @Override
    public FormAction create(KeycloakSession session) {
        return this;
    }

    @Override
    public void init(Config.Scope config) {
    }

    @Override
    public void postInit(KeycloakSessionFactory factory) {
    }

    @Override
    public void close() {
    }
}
