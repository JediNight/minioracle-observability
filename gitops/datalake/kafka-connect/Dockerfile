# M8.4 — derived Kafka Connect image.
#
# The pinned upstream image
#   tfawibe/data-lake-connect@sha256:37de0c857ae791804e13853632bf7b088b8214afaae6aaf5bb24ef7eacbd5ef0
# bundles Debezium 2.5 + the Iceberg 1.8.1 kafka-connect sink + postgres JDBC,
# but its iceberg-sink plugin was assembled from individual jars and is missing
# several that the S3 + Parquet write path needs. The sink task failed in three
# successive stages, each fixed by adding the matching jar to the plugin dir:
#   1) ClassNotFoundException: org.apache.iceberg.aws.s3.S3FileIO
#        -> iceberg-aws (S3FileIO) + iceberg-aws-bundle (shaded AWS SDK v2)
#   2) NoClassDefFoundError: org/apache/iceberg/parquet/Parquet
#        -> iceberg-parquet (Iceberg's Parquet writer; image had only the
#           Apache parquet-* libs, not Iceberg's integration jar)
#   3) NoClassDefFoundError: org/apache/hadoop/conf/Configuration
#        -> hadoop-common + the deps Configuration loads at runtime
#           (hadoop-shaded-guava, woodstox-core + stax2-api for StAX XML config
#            parsing, commons-configuration2)
#
# All jars land under /opt/kafka/plugins/iceberg-sink/aws/. plugin.path=
# /opt/kafka/plugins scans each plugin dir's jars recursively, so they join the
# iceberg-sink plugin's classloader — they MUST live in the SAME plugin dir as
# iceberg-core to avoid cross-classloader FileIO / NoSuchMethod errors.
#
# Build + load into the local kind cluster (no registry needed; Strimzi's
# default imagePullPolicy=IfNotPresent uses the kind-loaded image):
#   docker build --platform linux/amd64 -t data-lake-connect:m8.4-s3fileio \
#     gitops/datalake/kafka-connect
#   kind load docker-image data-lake-connect:m8.4-s3fileio --name minioracle

FROM curlimages/curl:8.11.1 AS jars
ARG IV=1.8.1
ARG HV=3.3.6
ARG C=https://repo1.maven.org/maven2
RUN set -eux; d=/tmp/j; mkdir -p "$d"; \
    curl -sSL -o "$d/iceberg-aws-${IV}.jar"          "$C/org/apache/iceberg/iceberg-aws/${IV}/iceberg-aws-${IV}.jar"; \
    curl -sSL -o "$d/iceberg-aws-bundle-${IV}.jar"   "$C/org/apache/iceberg/iceberg-aws-bundle/${IV}/iceberg-aws-bundle-${IV}.jar"; \
    curl -sSL -o "$d/iceberg-parquet-${IV}.jar"      "$C/org/apache/iceberg/iceberg-parquet/${IV}/iceberg-parquet-${IV}.jar"; \
    curl -sSL -o "$d/hadoop-common-${HV}.jar"        "$C/org/apache/hadoop/hadoop-common/${HV}/hadoop-common-${HV}.jar"; \
    curl -sSL -o "$d/hadoop-shaded-guava-1.1.1.jar"  "$C/org/apache/hadoop/thirdparty/hadoop-shaded-guava/1.1.1/hadoop-shaded-guava-1.1.1.jar"; \
    curl -sSL -o "$d/woodstox-core-5.4.0.jar"        "$C/com/fasterxml/woodstox/woodstox-core/5.4.0/woodstox-core-5.4.0.jar"; \
    curl -sSL -o "$d/stax2-api-4.2.1.jar"            "$C/org/codehaus/woodstox/stax2-api/4.2.1/stax2-api-4.2.1.jar"; \
    curl -sSL -o "$d/commons-configuration2-2.8.0.jar" "$C/org/apache/commons/commons-configuration2/2.8.0/commons-configuration2-2.8.0.jar"

FROM tfawibe/data-lake-connect@sha256:37de0c857ae791804e13853632bf7b088b8214afaae6aaf5bb24ef7eacbd5ef0
COPY --from=jars /tmp/j/ /opt/kafka/plugins/iceberg-sink/aws/
