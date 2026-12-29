FROM ghcr.io/jqlang/jq:1.8.2@sha256:b9c68867e5766576263a222e91db3de422d802069c7af70440e667a95344e486 AS jq

# 6.6.0-26.8.1 is the newest build for the Keycloak 26.8 Admin API.
FROM docker.io/adorsys/keycloak-config-cli:6.6.0-26.8.1@sha256:1fafe0823820981c5d33d0e7682a27a817f4a178ab6933387a5c2fca366f92f2

COPY --from=jq /jq /usr/local/bin/jq
COPY --chmod=0555 entrypoint.sh /usr/local/bin/keycloak-config
COPY realms/ /config/realms/

USER 65534
ENTRYPOINT ["/usr/local/bin/keycloak-config"]
CMD ["apply"]
