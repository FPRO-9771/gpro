# The slicer service. Build from the repo's root: docker build -f slicer/Dockerfile .
# OrcaSlicer 2.5.4. Pinned: another version can change how parts print, so run
# tests/slicer against a new one before changing it.
FROM linuxserver/orcaslicer@sha256:1a28a3a17f5ecf7dbf0d5c0ace4c0a032b2b1178cc62409104727a7b6fa28211
WORKDIR /app
COPY slicer /app/slicer
RUN /lsiopy/bin/python3 -m pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes \
    -r slicer/requirements.txt && /lsiopy/bin/python3 -c "import cascadio"
RUN useradd --create-home slicer
USER slicer
# Not the image's own start-up, which runs a desktop
ENTRYPOINT ["/lsiopy/bin/python3", "-u", "-m", "slicer.server"]
