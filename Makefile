.PHONY: env build up apply admin down clean logs status themes lint theme-check test

COMPOSE = docker compose -f docker/docker-compose.yml

# Create docker/.env once, with random secrets.
env: docker/.env
docker/.env:
	@umask 077; while IFS= read -r line; do \
	  case "$$line" in \
	    *_SECRET=|KC_DB_PASSWORD=) printf '%s%s\n' "$$line" "$$(openssl rand -hex 32)" ;; \
	    *) printf '%s\n' "$$line" ;; \
	  esac; done < docker/.env.example > $@

# Local images only. Production pulls signed images from GHCR.
build:
	$(COMPOSE) --profile job build

up: env build
	$(COMPOSE) up -d --wait
	$(COMPOSE) run --rm config bootstrap

apply: build
	$(COMPOSE) run --rm config apply

admin:
	$(COMPOSE) run --rm config create-admin

down:
	$(COMPOSE) --profile job down

# Also deletes the local database.
clean:
	$(COMPOSE) --profile job down -v

logs:
	$(COMPOSE) logs -f keycloak

status:
	$(COMPOSE) ps

# The login pages with made-up data, without a Keycloak. Needs mise; see AGENTS.md, "Themes".
themes: theme/node_modules
	cd theme && pnpm dev

theme/node_modules: theme/pnpm-lock.yaml
	cd theme && pnpm install --frozen-lockfile && touch node_modules

lint:
	tests/lint.sh
	tests/promote-images.sh

theme-check: theme/node_modules
	cd theme && pnpm check

# Uses its own Compose project, ports and volume; the local stack is not touched.
test: lint theme-check
	tests/stack.sh
	tests/upgrade.sh
	tests/browser.sh
