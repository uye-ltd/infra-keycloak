# Both stages must use the same digest; Dependabot updates them together.
FROM quay.io/keycloak/keycloak:26.8.4@sha256:787cf57bff6f1b363a17e15bb87e08b9807159c67c22dc643cf794b740157504 AS builder

# Build-time options, persisted by `kc.sh build`.
ENV KC_DB=postgres \
    KC_HEALTH_ENABLED=true \
    KC_METRICS_ENABLED=true \
    KC_EVENT_METRICS_USER_ENABLED=true \
    KC_FEATURES=passkeys,recovery-codes \
    KC_FEATURES_DISABLED=scim-api

# Stage 4 adds the theme and provider jars here, before the build:
# COPY --from=theme /build/uye-theme.jar /opt/keycloak/providers/
# COPY --from=turnstile /build/uye-turnstile.jar /opt/keycloak/providers/

RUN /opt/keycloak/bin/kc.sh build

FROM quay.io/keycloak/keycloak:26.8.4@sha256:787cf57bff6f1b363a17e15bb87e08b9807159c67c22dc643cf794b740157504

COPY --from=builder /opt/keycloak/lib/quarkus/ /opt/keycloak/lib/quarkus/
COPY --from=builder /opt/keycloak/providers/ /opt/keycloak/providers/
COPY --chmod=0555 healthcheck.sh /usr/local/bin/keycloak-healthcheck

# Runtime defaults. One node, so no JGroups cluster: user sessions are stored in Postgres and
# survive a restart. Successful logins are logged at INFO, not only stored in the database.
ENV KC_CACHE=local \
    KC_DB_POOL_MAX_SIZE=15 \
    KC_SPI_EVENTS_LISTENER__JBOSS_LOGGING__SUCCESS_LEVEL=info

HEALTHCHECK --interval=15s --timeout=5s --start-period=120s --retries=5 \
    CMD ["/usr/local/bin/keycloak-healthcheck"]

CMD ["start", "--optimized"]
