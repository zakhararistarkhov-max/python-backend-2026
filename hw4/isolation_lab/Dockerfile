ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim

ARG H2_VERSION=2.5.252
ARG H2_SHA256=90b11dc413da82070ef15fc943282c1408e6ffd34fa68998335fea8603b5ff20
ENV JAVA_HOME=/opt/java/openjdk \
    H2_JAR=/opt/h2/h2.jar \
    DERBY_JAR=/opt/derby/derby.jar \
    DERBY_SHARED_JAR=/opt/derby/derbyshared.jar \
    MPLBACKEND=Agg \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
ENV PATH="${JAVA_HOME}/bin:${PATH}"

COPY --from=eclipse-temurin:21-jre /opt/java/openjdk /opt/java/openjdk

RUN python - <<PY
import hashlib, pathlib, urllib.request
base = "https://repo1.maven.org/maven2/com/h2database/h2/${H2_VERSION}/h2-${H2_VERSION}.jar"
data = urllib.request.urlopen(base, timeout=60).read()
expected = urllib.request.urlopen(base + ".sha1", timeout=60).read().decode().split()[0].strip()
actual = hashlib.sha1(data).hexdigest()
assert actual == expected, (actual, expected)
path = pathlib.Path("${H2_JAR}")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_bytes(data)
print("h2", "${H2_VERSION}", "sha1 ok", actual)
PY
RUN echo "${H2_SHA256}  ${H2_JAR}" | sha256sum -c -

RUN python - <<'PY'
import hashlib, pathlib, urllib.request
checksums = {
    "derby": "764e4c133f860a8876e835ef2306efecad27a742d27f05bc4bce669432c6b397",
    "derbyshared": "fb68bab30785375c1f8cb5e9583b349750f8904d6f7ee15ce8e1c30b6be30ef4",
}
root = pathlib.Path("/opt/derby")
root.mkdir()
for name, checksum in checksums.items():
    url = f"https://repo.maven.apache.org/maven2/org/apache/derby/{name}/10.17.1.0/{name}-10.17.1.0.jar"
    data = urllib.request.urlopen(url, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise RuntimeError(f"Checksum mismatch: {name}")
    (root / f"{name}.jar").write_bytes(data)
PY

WORKDIR /lab
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY isolation_lab ./isolation_lab
COPY tests ./tests

CMD ["python", "-m", "isolation_lab", "--journal", "logs/run.jsonl"]
