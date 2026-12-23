package rocks.uye.keycloak;

import java.util.List;

import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.FlowStatus;
import org.keycloak.authentication.authenticators.resetcred.ResetCredentialChooseUser;
import org.keycloak.forms.login.LoginFormsProvider;
import org.keycloak.provider.ProviderConfigProperty;

/** Keycloak's first step of a password reset, "Choose User", with Turnstile on its page. */
public final class ResetTurnstile extends ResetCredentialChooseUser {

    private static final String ACTION = "reset";

    @Override
    public void authenticate(AuthenticationFlowContext context) {
        super.authenticate(context);
        // No page after the link from the mail or with an open session: then there is nothing to check.
        if (context.getStatus() == FlowStatus.CHALLENGE) {
            showPage(context, context.form());
        }
    }

    @Override
    public void action(AuthenticationFlowContext context) {
        // Before the user is looked up, so the answer is the same for every address.
        if (!Turnstile.passed(context.getSession(), context.getHttpRequest(), context.getAuthenticatorConfig(), ACTION)) {
            context.getEvent().error(Turnstile.ERROR);
            showPage(context, context.form().addError(Turnstile.message()));
            return;
        }
        super.action(context);
        if (context.getStatus() == FlowStatus.FAILURE_CHALLENGE) { // for example without a username
            showPage(context, context.form());
        }
    }

    private static void showPage(AuthenticationFlowContext context, LoginFormsProvider form) {
        Turnstile.show(context.getSession(), form, context.getAuthenticatorConfig(), ACTION);
        context.challenge(form.createPasswordReset());
    }

    @Override
    public String getId() {
        return "uye-reset-turnstile";
    }

    @Override
    public String getDisplayType() {
        return "Choose User with Turnstile";
    }

    @Override
    public String getHelpText() {
        return "Choose a user to reset credentials for. Refuses a request that Cloudflare Turnstile does not confirm.";
    }

    @Override
    public boolean isConfigurable() {
        return true;
    }

    @Override
    public List<ProviderConfigProperty> getConfigProperties() {
        return Turnstile.CONFIG;
    }
}
