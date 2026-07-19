# M8.4 — derived Kafka Connect image.
#
# The pinned upstream image
#   tfawibe/data-lake-connect@sha256:37de0c857ae791804e13853632bf7b088b8214afaae6aaf5bb24ef7eacbd5ef0
# bundles Debezium 2.5 + the Iceberg 1.8.1 kafka-connect sink + postgres JDBC,
# but ships the iceberg-sink plugin WITHOUT the AWS FileIO jars. The sink task
# therefore failed at startup with:
#   ClassNotFoundException: org.apache.iceberg.aws.s3.S3FileIO
# because S3FileIO (in iceberg-aws) and the shaded AWS SDK v2 runtime (in
# iceberg-aws-bundle) were both absent.
#
# This thin layer adds the two matching 1.8.1 jars into the iceberg-sink plugin
# dir. plugin.path=/opt/kafka/plugins scans each plugin dir's jars recursively,
# so dropping them under iceberg-sink/aws/ joins that plugin's classloader
# (they MUST live in the same plugin dir as iceberg-core to avoid cross-
# classloader FileIO/NoSuchMethod errors).
#
# Build + load into the local kind cluster (no registry needed; Strimzi's
# default imagePullPolicy=IfNotPresent uses the kind-loaded image):
#   docker build --platform linux/amd64 -t data-lake-connect:m8.4-s3fileio \
#     gitops/datalake/kafka-connect
#   kind load docker-image data-lake-connect:m8.4-s3fileio --name minioracle

FROM curlimages/curl:8.11.1 AS jars
ARG ICEBERG_VERSION=1.8.1
ARG MAVEN=https://repo1.maven.org/maven2/org/apache/iceberg
RUN curl -sSL -o /tmp/iceberg-aws-${ICEBERG_VERSION}.jar \
      ${MAVEN}/iceberg-aws/${ICEBERG_VERSION}/iceberg-aws-${ICEBERG_VERSION}.jar && \
    curl -sSL -o /tmp/iceberg-aws-bundle-${ICEBERG_VERSION}.jar \
      ${MAVEN}/iceberg-aws-bundle/${ICEBERG_VERSION}/iceberg-aws-bundle-${ICEBERG_VERSION}.jar

FROM tfawibe/data-lake-connect@sha256:37de0c857ae791804e13853632bf7b088b8214afaae6aaf5bb24ef7eacbd5ef0
COPY --from=jars /tmp/iceberg-aws-1.8.1.jar /opt/kafka/plugins/iceberg-sink/aws/iceberg-aws-1.8.1.jar
COPY --from=jars /tmp/iceberg-aws-bundle-1.8.1.jar /opt/kafka/plugins/iceberg-sink/aws/iceberg-aws-bundle-1.8.1.jar
