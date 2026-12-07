# The peach-migrations image: Liquibase with liquibase/ copied in. Production runs it as the one-shot
# `liquibase` service before `api` starts. Compose supplies only the connection:
# LIQUIBASE_COMMAND_URL, LIQUIBASE_COMMAND_USERNAME and LIQUIBASE_COMMAND_PASSWORD.
#   docker build -f migrations.Dockerfile -t peach-migrations .
# The build context is backend/; migrations.Dockerfile.dockerignore lets only liquibase/ in.

# The same version as the liquibase service in docker-compose.yml
FROM liquibase/liquibase:4.31.1

# Liquibase records each changeset under its path relative to the search path (changelog/001-…xml).
# If that recorded path changes, every changeset runs again, so liquibase/ goes in whole as the search
# path, with the master changelog at its top, exactly as the local compose mounts it.
# scripts/check_migrations_image.sh checks that this image and the mount record the same paths.
COPY liquibase/ /liquibase/changelog/

ENV LIQUIBASE_SEARCH_PATH=/liquibase/changelog \
    LIQUIBASE_COMMAND_CHANGELOG_FILE=db.changelog-master.xml

CMD ["update"]
