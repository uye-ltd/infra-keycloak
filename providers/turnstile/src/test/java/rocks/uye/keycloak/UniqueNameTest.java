package rocks.uye.keycloak;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.ServiceLoader;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.keycloak.models.KeycloakContext;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;
import org.keycloak.models.UserProvider;
import org.keycloak.userprofile.AttributeContext;
import org.keycloak.userprofile.UserProfileAttributeValidationContext;
import org.keycloak.userprofile.UserProfileContext;
import org.keycloak.validate.ValidationContext;
import org.keycloak.validate.ValidationError;
import org.keycloak.validate.ValidatorConfig;
import org.keycloak.validate.ValidatorFactory;

class UniqueNameTest {

    private static final String ATTRIBUTE = "radio_name";

    /** ID and name of every account; a search ignores case, as the one of Keycloak does. */
    private Map<String, String> accounts = Map.of("1", "Listener");
    private int searches;

    @Test
    void acceptsAFreeName() {
        assertEquals(List.of(), errors(UserProfileContext.REGISTRATION, null, "newcomer"));
        accounts = Map.of("1", "Listener", "2", "");
        assertEquals(List.of(), errors(UserProfileContext.UPDATE_PROFILE, "2", "newcomer"));
        assertEquals(2, searches);
    }

    @ParameterizedTest
    @ValueSource(strings = {"Listener", "listener", "LISTENER"})
    void refusesATakenNameInAnyCase(String name) {
        accounts = Map.of("1", "Listener", "2", "");
        assertEquals(List.of(UniqueName.TAKEN), errors(UserProfileContext.REGISTRATION, null, name));
        assertEquals(List.of(UniqueName.TAKEN), errors(UserProfileContext.UPDATE_PROFILE, "2", name));
        assertEquals(List.of(UniqueName.TAKEN), errors(UserProfileContext.USER_API, "2", name));
    }

    @ParameterizedTest
    @EnumSource(UserProfileContext.class)
    void acceptsTheOwnNameAgain(UserProfileContext context) {
        assertEquals(List.of(), errors(context, "1", "Listener"));
    }

    @Test
    void doesNotLockOutTwoAccountsWithOneName() {
        accounts = Map.of("1", "Listener", "2", "listener");
        assertEquals(List.of(), errors(UserProfileContext.UPDATE_PROFILE, "1", "Listener"));
        assertEquals(List.of(), errors(UserProfileContext.UPDATE_PROFILE, "2", "listener"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"listener", "newcomer"})
    void onlyAnAdministratorChangesAName(String name) {
        assertEquals(List.of(UniqueName.PERMANENT), errors(UserProfileContext.UPDATE_PROFILE, "1", name));
        assertEquals(List.of(UniqueName.PERMANENT), errors(UserProfileContext.ACCOUNT, "1", name));
        assertEquals(List.of(), errors(UserProfileContext.USER_API, "1", name));
    }

    @Test
    void leavesAMissingNameToOthers() {
        assertEquals(List.of(), errors(UserProfileContext.REGISTRATION, null));
        assertEquals(List.of(), errors(UserProfileContext.REGISTRATION, null, " "));
        assertEquals(List.of(), errors(UserProfileContext.UPDATE_PROFILE, "1", ""));
        assertEquals(0, searches);
    }

    @Test
    void keycloakFindsIt() {
        assertTrue(ServiceLoader.load(ValidatorFactory.class).stream().anyMatch(found -> found.type() == UniqueName.class));
    }

    private List<String> errors(UserProfileContext context, String userId, String... name) {
        List<String> values = Arrays.asList(name);
        AttributeContext attribute = new AttributeContext(context, session(), Map.entry(ATTRIBUTE, values),
                userId == null ? null : user(userId), null, null);
        ValidationContext result = new UniqueName().validate(
                values, ATTRIBUTE, new UserProfileAttributeValidationContext(attribute), ValidatorConfig.EMPTY);
        return result.getErrors().stream().map(ValidationError::getMessage).collect(Collectors.toList());
    }

    private KeycloakSession session() {
        RealmModel realm = fake(RealmModel.class, Map.of());
        KeycloakContext context = fake(KeycloakContext.class, Map.of("getRealm", args -> realm));
        UserProvider users = fake(UserProvider.class, Map.of("searchForUserStream", args -> {
            assertEquals(realm, args[0]);
            searches++;
            return search((Map<?, ?>) args[1]);
        }));
        return fake(KeycloakSession.class, Map.of("getContext", args -> context, "users", args -> users));
    }

    private Stream<UserModel> search(Map<?, ?> wanted) {
        String name = (String) wanted.get(ATTRIBUTE);
        return accounts.entrySet().stream().filter(entry -> entry.getValue().equalsIgnoreCase(name))
                .map(entry -> user(entry.getKey()));
    }

    private UserModel user(String id) {
        return fake(UserModel.class, Map.of("getId", args -> id, "getFirstAttribute", args -> accounts.get(id)));
    }

    private interface Answer {
        Object to(Object[] args);
    }

    /** An object that knows the given methods and fails for every other. */
    private static <T> T fake(Class<T> type, Map<String, Answer> answers) {
        InvocationHandler handler = (proxy, method, args) -> switch (method.getName()) {
            case "equals" -> proxy == args[0];
            case "hashCode" -> System.identityHashCode(proxy);
            case "toString" -> type.getSimpleName();
            default -> {
                Answer answer = answers.get(method.getName());
                if (answer == null) {
                    throw new UnsupportedOperationException(method.toString());
                }
                yield answer.to(args);
            }
        };
        return type.cast(Proxy.newProxyInstance(type.getClassLoader(), new Class<?>[] {type}, handler));
    }
}
