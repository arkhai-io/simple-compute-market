# A stand-in for the deployer's packing image, built by test_pack_chart.py to run
# the packing's real `docker run` path where the deployer's image cannot be pulled.
# It is the public Helm release HELM_VERSION names (.helm-version's), checked
# against the checksum Helm publishes beside it, and has what the packing contract
# requires of a packing image: `helm` as its entrypoint, no shell, and nothing
# writable but /tmp, so it runs as any user and writes only /tmp and the /out the
# packing mounts. It is no packing build: it packs the umbrella chart no more
# reproducibly than that Helm does.
ARG HELM_VERSION

FROM alpine@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc AS fetch
ARG HELM_VERSION
ARG TARGETARCH
WORKDIR /fetch
RUN test -n "${HELM_VERSION}" && \
    wget -q "https://get.helm.sh/helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz" \
            "https://get.helm.sh/helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz.sha256sum" && \
    sha256sum -c "helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz.sha256sum" && \
    tar -xzf "helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz" && \
    mkdir -p /rootfs/usr/local/bin /rootfs/out && \
    mkdir -m 1777 /rootfs/tmp && \
    install -m 0755 "linux-${TARGETARCH}/helm" /rootfs/usr/local/bin/helm

FROM scratch
COPY --from=fetch /rootfs/ /
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/helm"]
