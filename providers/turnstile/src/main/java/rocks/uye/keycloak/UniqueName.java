package rocks.uye.keycloak;

import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

import jakarta.ws.rs.core.Response.Status;

import org.keycloak.models.KeycloakSession;
import org.keycloak.models.UserModel;
import org.keycloak.userprofile.AttributeContext;
import org.keycloak.userprofile.UserProfileAttributeValidationContext;
import org.keycloak.validate.SimpleValidator;
import org.keycloak.validate.ValidationContext;
import org.keycloak.validate.ValidationError;
import org.keycloak.validate.ValidatorConfig;

/**
 * A name that one account of the realm has, ignoring case, and that only an administrator can change. For any
 * attribute of the user profile.
 *
 * <p>Two requests at the same moment can still take one name: Keycloak has no unique index for attributes.
 */
public final class UniqueName implements SimpleValidator {

    static final String ID = "uye-unique-name";

    /** In theme-resources/messages. */
    static final String TAKEN = "nameTaken";
    static final String PERMANENT = "namePermanent";

    @Override
    public String getId() {
        return ID;
    }

    @Override
    public ValidationContext validate(Object input, String attribute, ValidationContext context, ValidatorConfig config) {
        String name = input instanceof List<?> values && !values.isEmpty() ? (String) values.get(0) : null;
        if (name == null || name.isBlank()) {
            return context; // whether it is required is not decided here
        }

        AttributeContext profile = UserProfileAttributeValidationContext.from(context).getAttributeContext();
        UserModel user = profile.getUser();
        String current = user == null ? null : user.getFirstAttribute(attribute);
        // Every login of an account checks its profile. Its own name is no news, also when a race made two of them.
        if (name.equals(current)) {
            return context;
        }
        if (current != null && !current.isBlank() && !profile.getContext().isAdminContext()) {
            context.addError(new ValidationError(ID, attribute, PERMANENT));
        } else if (isTaken(context.getSession(), attribute, name, user)) {
            context.addError(new ValidationError(ID, attribute, TAKEN).setStatusCode(Status.CONFLICT));
        }
        return context;
    }

    private static boolean isTaken(KeycloakSession session, String attribute, String name, UserModel user) {
        // Unlike searchForUserByUserAttributeStream, this search ignores case.
        try (Stream<UserModel> found = session.users().searchForUserStream(
                session.getContext().getRealm(), Map.of(attribute, name))) {
            return found.anyMatch(other -> user == null || !other.getId().equals(user.getId()));
        }
    }
}
