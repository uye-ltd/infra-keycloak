# One digest for all Keycloak stages.
FROM quay.io/keycloak/keycloak:26.8.4@sha256:d6fa62cdbf02f731d58ecc23d26dc90d3696a7bd839d6452189ad19b454bb165 AS keycloak

# The jars are the same on every platform, so they are built on the platform of the machine.
FROM --platform=$BUILDPLATFORM docker.io/library/maven:3-eclipse-temurin-21@sha256:f730a52ec8fe6a7d1de467e7e06f5dc002691ef6c631ef6b7fb166f56b6e1ba2 AS maven
# Maven Central often answers 429 to the shared addresses of CI runners. This is Google's mirror of it. The
# file is outside /root/.m2, which one build below replaces with a cache.
RUN printf '%s' '<settings><mirrors><mirror><id>google</id><mirrorOf>central</mirrorOf>' \
    '<url>https://maven-central.storage-download.googleapis.com/maven2/</url></mirror></mirrors></settings>' \
    > "$MAVEN_HOME/conf/settings.xml"

# The login, account and mail themes. Keycloakify packs them with Maven; Node comes from its own image.
FROM --platform=$BUILDPLATFORM docker.io/library/node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS node
FROM maven AS theme
COPY --from=node /usr/local/ /usr/local/
RUN corepack enable pnpm
WORKDIR /build
# `themes` is the directory theme/ of this repository, a second build context.
COPY --from=themes package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY --from=themes index.html vite.config.ts tsconfig*.json ./
COPY --from=themes public/ public/
COPY --from=themes static/ static/
COPY --from=themes src/ src/
RUN pnpm build

# The steps of the login flows, compiled and tested against the Keycloak of this image.
FROM maven AS turnstile
WORKDIR /build
COPY --from=keycloak /opt/keycloak/version.txt /tmp/
# `turnstile-src` is the directory providers/turnstile/ of this repository.
COPY --from=turnstile-src pom.xml ./
COPY --from=turnstile-src src/ src/
RUN --mount=type=cache,target=/root/.m2 mvn --batch-mode --no-transfer-progress package \
    -Dkeycloak.version="$(sed -n 's/^Keycloak - Version //p' /tmp/version.txt)"

FROM keycloak AS builder

# Build-time options, persisted by `kc.sh build`.
ENV KC_DB=postgres \
    KC_HEALTH_ENABLED=true \
    KC_METRICS_ENABLED=true \
    KC_EVENT_METRICS_USER_ENABLED=true \
    KC_FEATURES=passkeys,recovery-codes \
    KC_FEATURES_DISABLED=scim-api

# Providers must be here before the build.
COPY --from=turnstile /build/target/uye-turnstile.jar /opt/keycloak/providers/
COPY --from=theme /build/dist_keycloak/uye-theme.jar /opt/keycloak/providers/

RUN /opt/keycloak/bin/kc.sh build

FROM keycloak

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
