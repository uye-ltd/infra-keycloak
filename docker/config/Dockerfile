FROM ghcr.io/jqlang/jq:1.8.1@sha256:4f34c6d23f4b1372ac789752cc955dc67c2ae177eb1b5860b75cdc5091ce6f91 AS jq

# 6.6.0-26.8.1 is the newest build for the Keycloak 26.8 Admin API.
FROM docker.io/adorsys/keycloak-config-cli:6.6.0-26.8.1@sha256:1fafe0823820981c5d33d0e7682a27a817f4a178ab6933387a5c2fca366f92f2

COPY --from=jq /jq /usr/local/bin/jq
COPY --chmod=0555 entrypoint.sh /usr/local/bin/keycloak-config
COPY realms/ /config/realms/

USER 65534
ENTRYPOINT ["/usr/local/bin/keycloak-config"]
CMD ["apply"]
