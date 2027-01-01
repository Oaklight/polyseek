# syntax=docker/dockerfile:1
#
# polyseek server image, built on the toolregistry-server base image.
ARG SERVER_VERSION=0.13.0
FROM oaklight/toolregistry-server:${SERVER_VERSION}

# PyPI configuration
ARG PYPI_MIRROR
ARG EXTRA_INDEX_URL
# Install source: local wheel or PyPI
ARG LOCAL_WHEEL
ARG PACKAGE_VERSION

# The base image runs as appuser; switch to root to install packages.
USER root

RUN mkdir -p /tmp/dist/

# Copy only dist/ for local wheels (never COPY the full tree).
COPY dist/ /tmp/dist/

RUN PIP_FLAGS="--no-cache-dir --root-user-action=ignore"; \
    if [ -n "$PYPI_MIRROR" ]; then \
        PIP_FLAGS="$PIP_FLAGS -i $PYPI_MIRROR"; \
    fi; \
    if [ -n "$LOCAL_WHEEL" ] && [ -f "/tmp/dist/$LOCAL_WHEEL" ]; then \
        # Pre-install any extra local wheels (e.g. unreleased dependencies) \
        for whl in /tmp/dist/*.whl; do \
            [ -e "$whl" ] || continue; \
            case "$(basename "$whl")" in \
                "${LOCAL_WHEEL}") ;; \
                *) pip install $PIP_FLAGS "$whl" 2>/dev/null || true ;; \
            esac; \
        done; \
        echo "Installing from local wheel: $LOCAL_WHEEL"; \
        pip install $PIP_FLAGS "/tmp/dist/${LOCAL_WHEEL}[server-all]"; \
    elif [ -n "$EXTRA_INDEX_URL" ] && [ -n "$PACKAGE_VERSION" ]; then \
        echo "Installing polyseek==$PACKAGE_VERSION from $EXTRA_INDEX_URL (no-deps)"; \
        pip install $PIP_FLAGS --extra-index-url "$EXTRA_INDEX_URL" --no-deps \
            "polyseek[server-all]==$PACKAGE_VERSION"; \
        echo "Installing dependencies from PyPI"; \
        pip install $PIP_FLAGS "polyseek[server-all]==$PACKAGE_VERSION"; \
    elif [ -n "$PACKAGE_VERSION" ]; then \
        echo "Installing polyseek[server-all]==$PACKAGE_VERSION"; \
        pip install $PIP_FLAGS "polyseek[server-all]==$PACKAGE_VERSION"; \
    else \
        echo "Installing latest polyseek[server-all] from PyPI"; \
        pip install $PIP_FLAGS "polyseek[server-all]"; \
    fi && \
    rm -rf /tmp/dist/

USER appuser

EXPOSE 8000

CMD ["polyseek-server", "gateway", "--host=0.0.0.0", "--port=8000"]
