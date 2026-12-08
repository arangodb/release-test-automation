# check=skip=InvalidDefaultArgInFrom
# (BASE_IMAGE has no default on purpose: the caller passes the pinned base)
# The base is the build image of the arangodb version under test, pinned by
# digest (<image>@sha256:<digest>); the build scripts pass it.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
LABEL org.opencontainers.image.authors="Wilfried Goesgens <willi@arangodb.com>"

ENV TZ=Europe/Berlin
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
# snapd includes snap-confine (no package of its own on Ubuntu 26.04)
RUN apt-get update && \
    apt-get install -y wget unzip python3-yaml python3-requests python3-magic python3-click python3-distro python3-psutil python3-pexpect python3-statsd python3-pip  gdb git python3-selenium fuse snapd squashfuse sudo python3-markdown python3-setuptools && \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/*
# Set the locale
RUN sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && \
    locale-gen
ENV LANG=en_US.UTF-8
ENV LANGUAGE=en_US:en
ENV LC_ALL=en_US.UTF-8

COPY requirements.txt /tmp/
# Into /usr/local, next to the base's Debian Python packages: pip may not
# replace those (no RECORD files)
RUN pip3 install --ignore-installed -r /tmp/requirements.txt --break-system-packages

RUN mkdir -p /home/entrypoint /home/release-test-automation /home/package_cache /home/versions /home/test_dir
RUN sed -i /etc/nsswitch.conf -e "s;netgroup:.*nis;;"
